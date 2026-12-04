from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from app.auth import AuthUser, get_current_user
from app.config import settings
from app.db.base import Base
from app.db.session import reset_db_engine
from app.main import RPG_STATIC_DIR, app, validate_runtime_security_posture
from app.modules.rpg.domain.rules import apply_turn_state_update
from app.modules.rpg.domain.seed_stories import load_seed_stories
from app.modules.rpg.infrastructure import gemini_engine
from app.modules.rpg.infrastructure.repository import RpgRepository, TurnConflictError
from app.modules.rpg.schemas import (
    CustomOpeningOutput,
    NpcRelation,
    StatItem,
    StateDiff,
    StoryOutline,
    TurnOutput,
    to_public_session,
)
from pydantic import ValidationError

PROJECT_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def _no_real_outline_calls(monkeypatch: pytest.MonkeyPatch):
    """Mở truyện mẫu giờ gọi AI sinh dàn ý; trong test mặc định không gọi mạng thật.

    Test nào cần hành vi khác thì tự monkeypatch lại `service.generate_story_outline`.
    """

    async def _no_outline(template, target_turns):
        return None

    monkeypatch.setattr("app.modules.rpg.application.service.generate_story_outline", _no_outline, raising=False)

    async def _no_case_file(**kwargs):
        return None

    monkeypatch.setattr("app.modules.rpg.application.service.generate_case_file", _no_case_file, raising=False)


@pytest.fixture()
def isolated_rpg_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """
    Create a completely isolated SQLite DB under tmp_path, run Alembic upgrade head,
    rebind SessionLocal via reset_db_engine, and restore afterwards (AGENTS.md compliant).
    """
    db_file = tmp_path / "rpg_isolated.sqlite3"
    db_url = f"sqlite:///{db_file.as_posix()}"
    ai_settings_file = tmp_path / "rpg-ai-settings.json"

    orig_db_url = settings.database_url
    monkeypatch.setenv("DATABASE_URL", db_url)
    monkeypatch.setenv("RPG_AI_SETTINGS_PATH", str(ai_settings_file))
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("AUTH_REQUIRED", "false")
    monkeypatch.delenv("RPG_ALLOW_WEB_API_KEY_CONFIG", raising=False)
    monkeypatch.delenv("RPG_SETTINGS_ADMIN_TOKEN", raising=False)
    monkeypatch.delenv("RPG_DAILY_TURN_LIMIT", raising=False)
    monkeypatch.delenv("RPG_DAILY_SESSION_LIMIT", raising=False)
    settings.database_url = db_url

    alembic_cfg = Config(str(PROJECT_ROOT / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(PROJECT_ROOT / "alembic"))
    command.upgrade(alembic_cfg, "head")

    reset_db_engine(db_url)
    repo = RpgRepository()
    repo.upsert_seed_templates()

    try:
        yield {"db_url": db_url, "alembic_cfg": alembic_cfg, "repo": repo, "tmp_path": tmp_path}
    finally:
        app.dependency_overrides.clear()
        settings.database_url = orig_db_url
        reset_db_engine(orig_db_url)


def test_alembic_upgrade_and_downgrade_rpg_migration(isolated_rpg_db):
    cfg = isolated_rpg_db["alembic_cfg"]
    # Downgrade 1 revision removes rpg_* tables cleanly; upgrade restores them
    command.downgrade(cfg, "g5b6c7d8e9f0")
    command.upgrade(cfg, "head")
    repo: RpgRepository = isolated_rpg_db["repo"]
    assert repo.upsert_seed_templates() == 22


def test_seed_upsert_idempotent_preserves_read_count_and_unique_choices(isolated_rpg_db):
    repo: RpgRepository = isolated_rpg_db["repo"]
    stories = repo.list_templates()
    assert len(stories) == 22

    all_choices = {c for s in stories for c in s.openingChoices}
    assert len(all_choices) == 66

    # Starting a session increments read_count on tpl_kinh_di_tang_13
    target = repo.get_template_by_id("tpl_kinh_di_tang_13")
    assert target is not None
    orig_reads = target.readCount
    repo.create_session(
        owner_id="test-user-seed",
        template_id=target.id,
        title=target.title,
        genre=target.genre,
        reading_style="medium",
        protagonist=target.protagonist,
        world_prompt=target.worldPrompt,
        stats=target.initialStats,
        inventory=target.initialInventory,
        npcs=target.initialNpcs,
        memory_summary="init",
        opening_chapter_title="Chương 1",
        opening_scene=target.openingScene,
        opening_choices=target.openingChoices,
    )
    after_start = repo.get_template_by_id(target.id)
    assert after_start is not None
    assert after_start.readCount == orig_reads + 1

    # Re-running upsert with modified tagline updates tagline WITHOUT resetting read_count
    modified = [s.model_copy(deep=True) for s in load_seed_stories()]
    for s in modified:
        if s.id == target.id:
            s.tagline = "Tagline mới sau khi cập nhật seed"
    repo.upsert_seed_templates(modified)
    after_upsert = repo.get_template_by_id(target.id)
    assert after_upsert is not None
    assert after_upsert.tagline == "Tagline mới sau khi cập nhật seed"
    assert after_upsert.readCount == orig_reads + 1

    # Vietnamese accent-insensitive search
    found = repo.list_templates(q="tang 13")
    assert len(found) == 1
    assert found[0].slug == "ca-truc-dem-tang-13"


def test_rpg_rules_clamping_bad_ending_and_early_victory_block():
    stats = [
        StatItem(key="sinh_luc", label="Sinh Lực", value=20, max=100, isKey=True),
        StatItem(key="tinh_than", label="Tinh Thần", value=95, max=100, isKey=False),
        StatItem(key="may_man", label="May Mắn", value=50, max=100, isKey=False),
    ]
    out = TurnOutput(
        narrative="Bạn liều mình mở cánh cửa cấm.\n\n“Quá muộn rồi…”",
        choices=["A", "B", "C", "D", "E", "F"],  # 6 choices -> must slice to 3
        statDeltas=[
            {"key": "sinh_luc", "delta": -99, "reason": "Tổn thương nặng"},
            {"key": "tinh_than", "delta": 50, "reason": "Vượt trần max"},
        ],
        inventoryAdd=["Đồ 1", "Đồ 2", "Đồ 3", "Đồ 4 bị chặn"],
        inventoryRemove=["Đèn pin cũ"],
        npcUpdates=[{"name": "Bà Hoa", "role": "Quản lý", "affinityDelta": -50, "statusNote": "Nghi ngờ"}],
        updatedMemorySummary="Tóm tắt ngắn",
        gameStatus="ongoing",
    )
    applied = apply_turn_state_update(
        stats,
        ["Đèn pin cũ"],
        [NpcRelation(name="Bà Hoa", role="Quản lý", affinity=10, statusNote="Cũ")],
        out,
        next_turn_number=2,
        target_turns=30,
    )
    assert applied.next_stats[0].value == 0
    # Chỉ số phụ: +50 bị chặn còn +20, rồi trần cộng/lượt và giảm dần gần max (95/100 -> chỉ +1).
    assert applied.next_stats[1].value == 96
    assert applied.next_status == "bad_ending"
    assert applied.normalized_choices == []
    assert len(applied.next_inventory) == 3  # capped at MAX_INVENTORY_ADD_PER_TURN=3
    assert "Đèn pin cũ" not in applied.next_inventory
    assert applied.next_npcs[0].affinity == -15  # clamped delta -25 from +10

    # Early victory at turn 3 must be downgraded to ongoing with 3 choices
    early_win = TurnOutput(
        narrative="Bạn tuyên bố chiến thắng ngay từ lượt 3.\n\n“Chưa xong đâu!”",
        choices=["A", "B", "C", "D", "E", "F"],
        gameStatus="victory",
    )
    healthy = [StatItem(key="sinh_luc", label="Sinh Lực", value=80, max=100, isKey=True)]
    applied_win = apply_turn_state_update(healthy, [], [], early_win, next_turn_number=3, target_turns=30)
    assert applied_win.next_status == "ongoing"
    assert len(applied_win.normalized_choices) == 3


def test_forgiving_gemini_schemas():
    # Opening choices with 2 items -> padded to 3; out-of-range affinity -> clamped
    opening = CustomOpeningOutput(
        openingScene="Bạn tỉnh dậy giữa rừng sương mù lạnh buốt.\n\n“Ai đó?”",
        openingChoices=["Chạy về phía ánh đèn", "Ẩn nấp sau gốc cây"],
        starterNpcs=[{"name": "Lão già", "role": "Ẩn sĩ", "affinity": 999, "statusNote": "Lạ"}],
    )
    assert len(opening.openingChoices) == 3
    assert opening.starterNpcs[0].affinity == 100

    # TurnOutput rejects missing narrative only
    with pytest.raises(Exception):
        TurnOutput(narrative="")


def test_conditional_turn_update_and_unique_constraint(isolated_rpg_db):
    repo: RpgRepository = isolated_rpg_db["repo"]
    tpl = repo.get_template_by_id("tpl_kinh_di_tang_13")
    assert tpl is not None
    session, _ = repo.create_session(
        owner_id="test-race-user",
        template_id=tpl.id,
        title=tpl.title,
        genre=tpl.genre,
        reading_style="medium",
        protagonist=tpl.protagonist,
        world_prompt=tpl.worldPrompt,
        stats=tpl.initialStats,
        inventory=tpl.initialInventory,
        npcs=tpl.initialNpcs,
        memory_summary="init",
        opening_chapter_title="Chương 1",
        opening_scene=tpl.openingScene,
        opening_choices=tpl.openingChoices,
    )

    out = TurnOutput(narrative="Lượt 2 diễn ra bình thường.\n\n“Chạy mau!”", choices=["1", "2", "3"])
    applied = apply_turn_state_update(session.stats, session.inventory, session.npcs, out, next_turn_number=2, target_turns=30)

    updated, turn2 = repo.append_turn_and_update_session(
        session_id=session.id,
        owner_id="test-race-user",
        expected_turn_count=1,
        chapter_title=None,
        user_action="Hành động 1",
        narrative=out.narrative,
        choices=applied.normalized_choices,
        state_diff=applied.state_diff,
        next_stats=applied.next_stats,
        next_inventory=applied.next_inventory,
        next_npcs=applied.next_npcs,
        updated_memory_summary="mem 2",
        next_status="ongoing",
        target_turns=30,
    )
    assert updated.turnCount == 2
    assert turn2.turnNumber == 2

    # Stale expected_turn_count=1 must fail with TurnConflictError & leave DB intact
    with pytest.raises(TurnConflictError):
        repo.append_turn_and_update_session(
            session_id=session.id,
            owner_id="test-race-user",
            expected_turn_count=1,
            chapter_title=None,
            user_action="Trùng lượt",
            narrative="Không được ghi đè.",
            choices=["1", "2", "3"],
            state_diff=applied.state_diff,
            next_stats=applied.next_stats,
            next_inventory=applied.next_inventory,
            next_npcs=applied.next_npcs,
            updated_memory_summary="bad",
            next_status="ongoing",
            target_turns=30,
        )
    after = repo.get_session_by_id(session.id, "test-race-user")
    assert after is not None
    assert after.turnCount == 2
    assert after.memorySummary == "mem 2"


def test_api_dto_strips_secrets_owner_isolation_quota_and_turn_flow(isolated_rpg_db, monkeypatch):
    async def fake_generate_turn(session, recent_turns, user_action):
        return TurnOutput(
            chapterTitle="Chương 2: Bước Ngoặt",
            narrative="Bạn hành động dứt khoát giữa hành lang tối.\n\n“Đừng quay đầu lại!”",
            choices=["Tiến về thang máy", "Rẽ vào cầu thang bộ", "Đọc lại mảnh giấy"],
            statDeltas=[{"key": "tinh_than", "delta": -5, "reason": "Áp lực tâm lý"}],
            inventoryAdd=["Chìa khóa gỉ"],
            inventoryRemove=["Đèn pin quân đội"],
            npcUpdates=[{"name": "Bà Hoa", "role": "Quản lý", "affinityDelta": -5, "statusNote": "Cảnh giác"}],
            updatedMemorySummary="Lượt 2: đã mất đèn pin và nhặt chìa khóa gỉ.",
            gameStatus="ongoing",
        )

    monkeypatch.setattr(
        "app.modules.rpg.application.service.generate_next_story_turn",
        fake_generate_turn,
    )

    current_user_id = {"id": "test-owner-1"}
    app.dependency_overrides[get_current_user] = lambda: AuthUser(
        user_id=current_user_id["id"], claims={"sub": current_user_id["id"]}
    )

    client = TestClient(app)

    # 1. GET /stories does NOT leak worldPrompt
    r_stories = client.get("/api/v1/rpg/stories")
    assert r_stories.status_code == 200
    stories_data = r_stories.json()["stories"]
    assert len(stories_data) == 22
    assert "worldPrompt" not in stories_data[0]
    assert "world_prompt" not in stories_data[0]

    # 2. Start session -> DTO does NOT leak worldPrompt or ownerId
    r_start = client.post(
        "/api/v1/rpg/sessions",
        json={"mode": "template", "templateId": "tpl_kinh_di_tang_13", "readingStyle": "medium"},
    )
    assert r_start.status_code == 201
    ses = r_start.json()["session"]
    assert "worldPrompt" not in ses
    assert "ownerId" not in ses
    session_id = ses["id"]

    # 3. Another user cannot read, style-patch, play, or delete this session -> 404
    current_user_id["id"] = "test-owner-2"
    assert client.get(f"/api/v1/rpg/sessions/{session_id}").status_code == 404
    assert client.patch(f"/api/v1/rpg/sessions/{session_id}/style", json={"readingStyle": "brief"}).status_code == 404
    assert client.post(f"/api/v1/rpg/sessions/{session_id}/turn", json={"choiceIndex": 0}).status_code == 404
    assert client.delete(f"/api/v1/rpg/sessions/{session_id}").status_code == 404

    # 4. Original owner plays Turn 2 -> succeeds and updates inventory/stats
    current_user_id["id"] = "test-owner-1"
    r_turn = client.post(f"/api/v1/rpg/sessions/{session_id}/turn", json={"choiceIndex": 0})
    assert r_turn.status_code == 200
    body = r_turn.json()
    assert body["session"]["turnCount"] == 2
    assert "Chìa khóa gỉ" in body["session"]["inventory"]
    assert "Đèn pin quân đội" not in body["session"]["inventory"]
    assert body["stateDiff"]["inventoryRemove"] == ["Đèn pin quân đội"]

    # 5. Soft turn quota=1 does not block an ongoing story; hard quota (2× soft) blocks Turn 4 with 429
    monkeypatch.setenv("RPG_DAILY_TURN_LIMIT", "1")
    r_soft = client.post(f"/api/v1/rpg/sessions/{session_id}/turn", json={"choiceIndex": 0})
    assert r_soft.status_code == 200
    r_quota = client.post(f"/api/v1/rpg/sessions/{session_id}/turn", json={"choiceIndex": 0})
    assert r_quota.status_code == 429

    # 6. Daily session quota=1 blocks 2nd session with 429
    monkeypatch.setenv("RPG_DAILY_SESSION_LIMIT", "1")
    r_ses_quota = client.post(
        "/api/v1/rpg/sessions",
        json={"mode": "template", "templateId": "tpl_tu_tien_kiem_cot", "readingStyle": "medium"},
    )
    assert r_ses_quota.status_code == 429


def test_settings_write_guard_security_matrix(isolated_rpg_db, monkeypatch):
    client = TestClient(app)
    url = "/api/v1/rpg/settings/ai"
    valid_body = json.dumps({"action": "save", "model": "gemini-2.5-flash", "verify": False})

    # 1. text/plain -> 415
    r = client.post(url, content=valid_body, headers={"Host": "localhost:8000", "Content-Type": "text/plain"})
    assert r.status_code == 415

    # 2. Sec-Fetch-Site: cross-site -> 403
    r = client.post(
        url,
        content=valid_body,
        headers={
            "Host": "localhost:8000",
            "Content-Type": "application/json",
            "Sec-Fetch-Site": "cross-site",
        },
    )
    assert r.status_code == 403

    # 3. Origin mismatch -> 403
    r = client.post(
        url,
        content=valid_body,
        headers={
            "Host": "localhost:8000",
            "Origin": "https://evil.example",
            "Content-Type": "application/json",
        },
    )
    assert r.status_code == 403

    # 4. Spoofed / malformed Host headers -> 403
    for bad_host in ("10.evil.com", "localhost.evil.com", "localhost:3000@evil", ""):
        r = client.post(
            url,
            content=valid_body,
            headers={"Host": bad_host, "Content-Type": "application/json"},
        )
        assert r.status_code == 403, f"Host {bad_host!r} should be rejected"

    # 5. Valid localhost in dev without token -> 200
    r = client.post(
        url,
        content=valid_body,
        headers={
            "Host": "localhost:8000",
            "Origin": "http://localhost:8000",
            "Content-Type": "application/json",
        },
    )
    assert r.status_code == 200

    # 6. Production: unauthenticated user -> 401; authenticated user without admin token -> 403
    monkeypatch.setenv("APP_ENV", "production")
    r_unauth = client.post(
        url,
        content=valid_body,
        headers={"Host": "localhost:8000", "Content-Type": "application/json"},
    )
    assert r_unauth.status_code == 401

    app.dependency_overrides[get_current_user] = lambda: AuthUser(
        user_id="test-prod-user", claims={"sub": "test-prod-user"}
    )
    r = client.post(
        url,
        content=valid_body,
        headers={"Host": "localhost:8000", "Content-Type": "application/json"},
    )
    assert r.status_code == 403

    # 7. With RPG_SETTINGS_ADMIN_TOKEN: wrong/missing -> 401; correct -> 200
    monkeypatch.setenv("RPG_SETTINGS_ADMIN_TOKEN", "super-secret-admin-token")
    r_missing = client.post(
        url,
        content=valid_body,
        headers={"Host": "novel.example.com", "Content-Type": "application/json"},
    )
    assert r_missing.status_code == 401
    r_wrong = client.post(
        url,
        content=valid_body,
        headers={
            "Host": "novel.example.com",
            "Content-Type": "application/json",
            "X-Admin-Token": "wrong-token",
        },
    )
    assert r_wrong.status_code == 401
    r_ok = client.post(
        url,
        content=valid_body,
        headers={
            "Host": "novel.example.com",
            "Content-Type": "application/json",
            "X-Admin-Token": "super-secret-admin-token",
        },
    )
    assert r_ok.status_code == 200

    # 8. Kill switch RPG_ALLOW_WEB_API_KEY_CONFIG=false -> 403 even with valid token
    monkeypatch.setenv("RPG_ALLOW_WEB_API_KEY_CONFIG", "false")
    r_kill = client.post(
        url,
        content=valid_body,
        headers={
            "Host": "novel.example.com",
            "Content-Type": "application/json",
            "X-Admin-Token": "super-secret-admin-token",
        },
    )
    assert r_kill.status_code == 403


def test_startup_security_posture_refuses_insecure_container(monkeypatch):
    monkeypatch.setenv("RUNNING_IN_DOCKER", "1")
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("AUTH_REQUIRED", "false")
    with pytest.raises(RuntimeError):
        validate_runtime_security_posture()

    # Production with AUTH_REQUIRED=true passes
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("AUTH_REQUIRED", "true")
    validate_runtime_security_posture()


def test_rpg_spa_deep_route_and_assets_routing(isolated_rpg_db):
    client = TestClient(app)

    # /rpg and deep route /rpg/play/<id> return index.html (when built)
    r_root = client.get("/rpg")
    r_deep = client.get("/rpg/play/ses_nonexistent_123")
    if (RPG_STATIC_DIR / "index.html").is_file():
        assert r_root.status_code == 200
        assert "text/html" in r_root.headers.get("content-type", "")
        assert r_deep.status_code == 200
        assert "text/html" in r_deep.headers.get("content-type", "")

        js_files = list((RPG_STATIC_DIR / "assets").glob("*.js"))
        assert len(js_files) >= 1
        r_js = client.get(f"/rpg/assets/{js_files[0].name}")
        assert r_js.status_code == 200
        assert "javascript" in r_js.headers.get("content-type", "")

    # Missing asset MUST return 404, NOT index.html
    r_missing = client.get("/rpg/assets/does-not-exist-12345.js")
    assert r_missing.status_code == 404


def test_rpg_seed_cover_images_exist_and_serve(isolated_rpg_db):
    stories = load_seed_stories()
    stories_with_images = [s for s in stories if s.coverStyle.imageUrl]
    assert len(stories_with_images) >= 10

    client = TestClient(app)
    for story in stories_with_images:
        url = story.coverStyle.imageUrl
        assert url and url.startswith("/rpg/covers/")
        rel_path = url.removeprefix("/rpg/")
        assert (PROJECT_ROOT / "web/rpg/public" / rel_path).is_file()
        built_file = RPG_STATIC_DIR / rel_path
        if built_file.is_file():
            resp = client.get(url)
            assert resp.status_code == 200
            assert "image/" in resp.headers.get("content-type", "")


def test_gemini_truncated_json_returns_friendly_error_not_raw_exception(monkeypatch):
    class FakeResp:
        candidates = [type("C", (), {"finish_reason": "STOP"})()]
        text = '{"chapterTitle": "Chương 2", "narrative": "Đoạn bị cắt ngang'

    class FakeAioModels:
        async def generate_content(self, **kwargs):
            return FakeResp()

    class FakeClient:
        def __init__(self, **kwargs):
            self.aio = type("Aio", (), {"models": FakeAioModels()})()

    monkeypatch.setattr(gemini_engine.genai, "Client", FakeClient)

    with pytest.raises(gemini_engine.AiProviderError) as exc_info:
        asyncio.run(
            gemini_engine._call_gemini_json(
                api_key="test-key",
                model="gemini-2.5-flash",
                system_instruction="sys",
                contents="user",
                json_schema={},
                temperature=0.5,
            )
        )
    assert "định dạng" in str(exc_info.value)


# ---------------------------------------------------------------------------
# DeepSeek provider
# ---------------------------------------------------------------------------


def _clear_ai_env(monkeypatch):
    for name in (
        "DEEPSEEK_API_KEY",
        "GEMINI_API_KEY",
        "RPG_AI_PROVIDER",
        "RPG_AI_FALLBACK",
        "RPG_DEEPSEEK_MODEL",
        "RPG_GEMINI_MODEL",
        "GEMINI_MODEL",
        "GEMINI_DEFAULT_MODEL",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(settings, "gemini_api_key", "")


def test_legacy_ai_settings_file_is_read_as_gemini(isolated_rpg_db, monkeypatch):
    from app.modules.rpg.infrastructure import ai_config

    _clear_ai_env(monkeypatch)
    (isolated_rpg_db["tmp_path"] / "rpg-ai-settings.json").write_text(
        json.dumps({"apiKey": "AIzaLegacyKey123456", "model": "gemini-2.5-flash"}), encoding="utf-8"
    )
    assert ai_config.get_active_provider() == "gemini"
    cfg = ai_config.get_effective_ai_config()
    assert cfg.provider == "gemini"
    assert cfg.ai_mode == "gemini"
    assert cfg.api_key == "AIzaLegacyKey123456"
    assert cfg.source == "ui"


def test_save_and_clear_deepseek_preserves_gemini_key(isolated_rpg_db, monkeypatch):
    from app.modules.rpg.infrastructure import ai_config

    _clear_ai_env(monkeypatch)
    ai_config.save_stored_ai_settings(provider="gemini", api_key="AIzaGeminiKey123456", model="gemini-2.5-flash")
    cfg = ai_config.save_stored_ai_settings(provider="deepseek", api_key="sk-deepseek-key-123456")
    assert cfg.provider == "deepseek"
    assert cfg.ai_mode == "deepseek"
    assert cfg.model == "deepseek-flash"
    # Saving the backup provider must not steal the primary slot.
    assert ai_config.get_active_provider() == "gemini"
    assert ai_config.get_effective_ai_config("gemini").api_key == "AIzaGeminiKey123456"

    cleared = ai_config.clear_stored_ai_key("deepseek")
    assert cleared.ai_mode == "unconfigured"
    assert ai_config.get_effective_ai_config().ai_mode == "gemini"
    assert ai_config.get_effective_ai_config("gemini").ai_mode == "gemini"


import httpx as _httpx_for_mock

_REAL_ASYNC_CLIENT = _httpx_for_mock.AsyncClient


def _mock_deepseek_client(monkeypatch, handler):
    import httpx

    from app.modules.rpg.infrastructure import deepseek_engine

    real = _REAL_ASYNC_CLIENT

    def factory(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        return real(*args, **kwargs)

    monkeypatch.setattr(deepseek_engine.httpx, "AsyncClient", factory)

    async def no_sleep(_):
        return None

    monkeypatch.setattr(deepseek_engine.asyncio, "sleep", no_sleep)
    return deepseek_engine


def _ds_call(engine):
    return asyncio.run(
        engine.call_deepseek_json(
            api_key="sk-secret-test",
            model="deepseek-flash",
            system_instruction="sys",
            contents="user",
            json_schema={"type": "object"},
            temperature=0.5,
        )
    )


def _ds_response(content, finish="stop"):
    import httpx

    return httpx.Response(200, json={"choices": [{"message": {"content": content}, "finish_reason": finish}]})


def test_call_deepseek_json_parses_and_sends_expected_body(monkeypatch):
    seen = {}

    def handler(request):
        seen["body"] = json.loads(request.content)
        seen["auth"] = request.headers.get("authorization")
        return _ds_response('{"ok": true}')

    engine = _mock_deepseek_client(monkeypatch, handler)
    assert _ds_call(engine) == {"ok": True}
    assert seen["body"]["response_format"] == {"type": "json_object"}
    assert seen["body"]["thinking"] == {"type": "disabled"}
    assert "json" in seen["body"]["messages"][0]["content"].lower()
    assert seen["auth"] == "Bearer sk-secret-test"
    assert seen["body"]["max_tokens"] == 4096


def test_call_deepseek_json_blank_twice_and_length_and_401(monkeypatch):
    from app.modules.rpg.infrastructure.ai_errors import AiProviderError

    calls = {"n": 0}

    def blank(request):
        calls["n"] += 1
        return _ds_response("   ")

    engine = _mock_deepseek_client(monkeypatch, blank)
    with pytest.raises(AiProviderError):
        _ds_call(engine)
    assert calls["n"] == 2

    engine = _mock_deepseek_client(monkeypatch, lambda r: _ds_response('{"a": "cut', finish="length"))
    with pytest.raises(AiProviderError) as exc_info:
        _ds_call(engine)
    assert "cắt ngắn" in str(exc_info.value)

    import httpx

    engine = _mock_deepseek_client(
        monkeypatch, lambda r: httpx.Response(401, json={"error": {"message": "RAW-LEAK-TEXT sk-secret-test"}})
    )
    with pytest.raises(AiProviderError) as exc_info:
        _ds_call(engine)
    assert "RAW-LEAK-TEXT" not in str(exc_info.value)
    assert "sk-secret-test" not in str(exc_info.value)


def test_generate_next_story_turn_dispatches_to_deepseek(isolated_rpg_db, monkeypatch):
    from app.modules.rpg.infrastructure import ai_config

    _clear_ai_env(monkeypatch)
    ai_config.save_stored_ai_settings(provider="deepseek", api_key="sk-deepseek-key-123456")
    captured = {}

    async def fake_deepseek(**kwargs):
        captured.update(kwargs)
        return {
            "chapterTitle": "Chương 2",
            "narrative": "Bạn bước đi.",
            "choices": ["A", "B", "C"],
            "updatedMemorySummary": "tóm tắt",
            "gameStatus": "ongoing",
        }

    async def boom(**kwargs):
        raise AssertionError("gemini must not be called")

    monkeypatch.setattr(gemini_engine, "call_deepseek_json", fake_deepseek)
    monkeypatch.setattr(gemini_engine, "_call_gemini_json", boom)

    repo: RpgRepository = isolated_rpg_db["repo"]
    from app.modules.rpg.application.service import rpg_service
    from app.modules.rpg.schemas import StartTemplateRequest

    session, _ = asyncio.run(
        rpg_service.start_from_template("ds-owner", StartTemplateRequest(templateId="tpl_kinh_di_tang_13", readingStyle="medium"))
    )
    internal = repo.get_session_by_id(session.id, "ds-owner")
    assert internal is not None
    out = asyncio.run(gemini_engine.generate_next_story_turn(internal, [], "đi tiếp"))
    assert out.narrative == "Bạn bước đi."
    assert captured["api_key"] == "sk-deepseek-key-123456"
    assert captured["model"] == "deepseek-flash"


def test_get_settings_ai_exposes_providers_without_raw_key(isolated_rpg_db, monkeypatch):
    from app.modules.rpg.infrastructure import ai_config

    _clear_ai_env(monkeypatch)
    raw = "sk-deepseek-super-secret-key-9999"
    ai_config.save_stored_ai_settings(provider="deepseek", api_key=raw)
    r = TestClient(app).get("/api/v1/rpg/settings/ai")
    assert r.status_code == 200
    data = r.json()
    assert data["provider"] == "deepseek"
    assert data["aiMode"] == "deepseek"
    assert data["providers"]["deepseek"]["hasApiKey"] is True
    assert data["providers"]["gemini"]["hasApiKey"] is False
    assert raw not in r.text



# ---------------------------------------------------------------------------
# Provider fallback: Gemini lỗi thì tự chạy lại bằng DeepSeek (và ngược lại)
# ---------------------------------------------------------------------------


def _setup_both_providers(monkeypatch, ai_config):
    _clear_ai_env(monkeypatch)
    monkeypatch.delenv("RPG_AI_FALLBACK", raising=False)
    monkeypatch.setattr(settings, "gemini_api_key", "")
    ai_config.save_stored_ai_settings(provider="deepseek", api_key="sk-deepseek-fallback-1234")
    ai_config.save_stored_ai_settings(
        provider="gemini", api_key="AIza-gemini-primary-123456", make_active=True
    )


def _valid_turn_payload(narrative: str) -> dict:
    return {
        "chapterTitle": "Chương 2",
        "narrative": narrative,
        "choices": ["A", "B", "C"],
        "updatedMemorySummary": "tóm tắt",
        "gameStatus": "ongoing",
    }


def test_gemini_failure_falls_back_to_deepseek_for_turn(isolated_rpg_db, monkeypatch):
    from app.modules.rpg.application.service import rpg_service
    from app.modules.rpg.infrastructure import ai_config
    from app.modules.rpg.schemas import StartTemplateRequest

    _setup_both_providers(monkeypatch, ai_config)
    calls: list[str] = []

    async def failing_gemini(**kwargs):
        calls.append("gemini")
        raise gemini_engine.AiProviderError("Không thể kết nối AI lúc này.")

    async def fake_deepseek(**kwargs):
        calls.append("deepseek")
        assert kwargs["api_key"] == "sk-deepseek-fallback-1234"
        return _valid_turn_payload("DeepSeek viết tiếp.")

    monkeypatch.setattr(gemini_engine, "_call_gemini_json", failing_gemini)
    monkeypatch.setattr(gemini_engine, "call_deepseek_json", fake_deepseek)

    repo: RpgRepository = isolated_rpg_db["repo"]
    session, _ = asyncio.run(
        rpg_service.start_from_template("fb-owner", StartTemplateRequest(templateId="tpl_kinh_di_tang_13", readingStyle="medium"))
    )
    internal = repo.get_session_by_id(session.id, "fb-owner")
    assert internal is not None
    out = asyncio.run(gemini_engine.generate_next_story_turn(internal, [], "đi tiếp"))
    assert out.narrative == "DeepSeek viết tiếp."
    assert calls == ["gemini", "deepseek"]


def test_invalid_primary_output_also_falls_back(isolated_rpg_db, monkeypatch):
    from app.modules.rpg.infrastructure import ai_config

    _setup_both_providers(monkeypatch, ai_config)

    async def run(cfg):
        if cfg.provider == "gemini":
            raise gemini_engine.AiProviderError("AI trả về đoạn truyện thiếu nội dung.")
        return cfg.provider

    assert asyncio.run(gemini_engine._generate_with_fallback(run)) == "deepseek"


def test_safety_block_does_not_fall_back(isolated_rpg_db, monkeypatch):
    from app.modules.rpg.infrastructure import ai_config

    _setup_both_providers(monkeypatch, ai_config)
    calls: list[str] = []

    async def run(cfg):
        calls.append(cfg.provider)
        raise gemini_engine.AiSafetyBlockedError("Hành động này chạm bộ lọc an toàn của AI.")

    with pytest.raises(gemini_engine.AiSafetyBlockedError):
        asyncio.run(gemini_engine._generate_with_fallback(run))
    assert calls == ["gemini"]


def test_no_fallback_without_second_key_or_when_disabled(isolated_rpg_db, monkeypatch):
    from app.modules.rpg.infrastructure import ai_config

    _setup_both_providers(monkeypatch, ai_config)
    calls: list[str] = []

    async def run(cfg):
        calls.append(cfg.provider)
        raise gemini_engine.AiProviderError("lỗi gemini")

    monkeypatch.setenv("RPG_AI_FALLBACK", "false")
    with pytest.raises(gemini_engine.AiProviderError, match="lỗi gemini"):
        asyncio.run(gemini_engine._generate_with_fallback(run))
    assert calls == ["gemini"]

    monkeypatch.delenv("RPG_AI_FALLBACK")
    ai_config.clear_stored_ai_key("deepseek")
    calls.clear()
    with pytest.raises(gemini_engine.AiProviderError, match="lỗi gemini"):
        asyncio.run(gemini_engine._generate_with_fallback(run))
    assert calls == ["gemini"]


def test_primary_without_key_uses_configured_fallback(isolated_rpg_db, monkeypatch):
    from app.modules.rpg.infrastructure import ai_config

    _clear_ai_env(monkeypatch)
    monkeypatch.setattr(settings, "gemini_api_key", "")
    # Active provider = gemini but only deepseek holds a key (hand-written file).
    (isolated_rpg_db["tmp_path"] / "rpg-ai-settings.json").write_text(
        json.dumps(
            {
                "provider": "gemini",
                "providers": {"deepseek": {"apiKey": "sk-deepseek-fallback-1234"}},
            }
        ),
        encoding="utf-8",
    )
    assert ai_config.get_active_provider() == "gemini"

    async def run(cfg):
        return cfg.provider

    assert asyncio.run(gemini_engine._generate_with_fallback(run)) == "deepseek"

    ai_config.clear_stored_ai_key("deepseek")
    with pytest.raises(gemini_engine.AiNotConfiguredError):
        asyncio.run(gemini_engine._generate_with_fallback(run))


def test_slow_primary_hits_budget_then_falls_back(isolated_rpg_db, monkeypatch):
    from app.modules.rpg.infrastructure import ai_config

    _setup_both_providers(monkeypatch, ai_config)
    monkeypatch.setattr(gemini_engine, "PROVIDER_BUDGET_SEC", 0.05)

    async def run(cfg):
        if cfg.provider == "gemini":
            await asyncio.sleep(1)
        return cfg.provider

    assert asyncio.run(gemini_engine._generate_with_fallback(run)) == "deepseek"


# ---------------------------------------------------------------------------
# Review fixes: safety, active-provider semantics, settings API, redaction
# ---------------------------------------------------------------------------

from types import SimpleNamespace as _NS

_HDRS = {
    "Host": "localhost:8000",
    "Origin": "http://localhost:8000",
    "Content-Type": "application/json",
}
_SETTINGS_URL = "/api/v1/rpg/settings/ai"


def _post_ai(client, body: dict):
    return client.post(_SETTINGS_URL, content=json.dumps(body), headers=_HDRS)


def _delete_ai(client, query: str = "", extra: dict | None = None):
    headers = {"Host": "localhost:8000", "Origin": "http://localhost:8000", **(extra or {})}
    return client.delete(_SETTINGS_URL + query, headers=headers)


def _stored_json(isolated) -> dict:
    return json.loads((isolated["tmp_path"] / "rpg-ai-settings.json").read_text(encoding="utf-8"))


def test_mask_api_key_shows_only_last_four():
    from app.modules.rpg.infrastructure.ai_config import mask_api_key

    assert mask_api_key("AIzaSyABCDEFGH1234") == "••••••••1234"
    assert mask_api_key("abcdefghij") == "••••••••"
    assert mask_api_key("short") == "••••••••"
    assert mask_api_key("   ") == ""


# --- Fix 1: safety blocks never fall back ---------------------------------


def test_check_finish_reason_prompt_feedback_block_is_safety():
    resp = _NS(candidates=[], prompt_feedback=_NS(block_reason="PROHIBITED_CONTENT"), text="")
    with pytest.raises(gemini_engine.AiSafetyBlockedError):
        gemini_engine._check_finish_reason(resp)
    # UNSPECIFIED / missing feedback is a plain provider error, not a safety block.
    for feedback in (_NS(block_reason="BLOCK_REASON_UNSPECIFIED"), _NS(block_reason=None), None):
        with pytest.raises(gemini_engine.AiProviderError) as exc_info:
            gemini_engine._check_finish_reason(_NS(candidates=[], prompt_feedback=feedback, text=""))
        assert not isinstance(exc_info.value, gemini_engine.AiSafetyBlockedError)


@pytest.mark.parametrize("reason", ["SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "SPII", "RECITATION", "IMAGE_SAFETY"])
def test_check_finish_reason_safety_variants(reason):
    resp = _NS(candidates=[_NS(finish_reason=reason)], text="")
    with pytest.raises(gemini_engine.AiSafetyBlockedError):
        gemini_engine._check_finish_reason(resp)


def test_gemini_prompt_block_does_not_fall_back(isolated_rpg_db, monkeypatch):
    from app.modules.rpg.infrastructure import ai_config

    _setup_both_providers(monkeypatch, ai_config)
    calls: list[str] = []

    class FakeModels:
        async def generate_content(self, **kwargs):
            calls.append("gemini")
            return _NS(candidates=[], prompt_feedback=_NS(block_reason="SAFETY"), text="")

    class FakeClient:
        def __init__(self, *a, **k):
            self.aio = _NS(models=FakeModels())

    async def fake_deepseek(**kwargs):
        calls.append("deepseek")
        return {}

    monkeypatch.setattr(gemini_engine.genai, "Client", FakeClient)
    monkeypatch.setattr(gemini_engine, "call_deepseek_json", fake_deepseek)

    async def run(cfg):
        return await gemini_engine._call_json(
            cfg, system_instruction="s", contents="c", json_schema={"type": "object"}, temperature=0.5
        )

    with pytest.raises(gemini_engine.AiSafetyBlockedError):
        asyncio.run(gemini_engine._generate_with_fallback(run))
    assert calls == ["gemini"]


def test_deepseek_400_content_risk_is_safety_and_no_fallback(isolated_rpg_db, monkeypatch):
    import httpx

    from app.modules.rpg.infrastructure import ai_config

    # Deepseek primary, gemini backup.
    _clear_ai_env(monkeypatch)
    ai_config.save_stored_ai_settings(provider="gemini", api_key="AIza-gemini-backup-123456")
    ai_config.save_stored_ai_settings(provider="deepseek", api_key="sk-deepseek-primary-1234", make_active=True)
    assert ai_config.get_active_provider() == "deepseek"

    engine = _mock_deepseek_client(
        monkeypatch,
        lambda r: httpx.Response(400, json={"error": {"message": "Content Exists Risk", "type": "invalid_request_error"}}),
    )
    gemini_calls: list[str] = []

    async def gem(**kwargs):
        gemini_calls.append("gemini")
        return {}

    monkeypatch.setattr(gemini_engine, "_call_gemini_json", gem)

    with pytest.raises(engine.AiSafetyBlockedError):
        _ds_call(engine)

    async def run(cfg):
        return await gemini_engine._call_json(
            cfg, system_instruction="s", contents="c", json_schema={"type": "object"}, temperature=0.5
        )

    with pytest.raises(gemini_engine.AiSafetyBlockedError):
        asyncio.run(gemini_engine._generate_with_fallback(run))
    assert gemini_calls == []


def test_deepseek_content_filter_finish_is_safety(monkeypatch):
    engine = _mock_deepseek_client(monkeypatch, lambda r: _ds_response("{}", finish="content_filter"))
    with pytest.raises(engine.AiSafetyBlockedError):
        _ds_call(engine)


# --- Fix 2 / 3: active-provider semantics ---------------------------------


def test_clear_active_provider_switches_to_other_with_key(isolated_rpg_db, monkeypatch):
    from app.modules.rpg.infrastructure import ai_config

    _setup_both_providers(monkeypatch, ai_config)
    assert ai_config.get_active_provider() == "gemini"
    ai_config.clear_stored_ai_key("gemini")
    assert ai_config.get_active_provider() == "deepseek"
    assert _stored_json(isolated_rpg_db)["provider"] == "deepseek"


def test_clear_active_provider_without_other_key_drops_stored_provider(isolated_rpg_db, monkeypatch):
    from app.modules.rpg.infrastructure import ai_config

    _clear_ai_env(monkeypatch)
    ai_config.save_stored_ai_settings(provider="gemini", api_key="AIza-only-gemini-123456", make_active=True)
    ai_config.clear_stored_ai_key("gemini")
    assert "provider" not in _stored_json(isolated_rpg_db)
    monkeypatch.setenv("RPG_AI_PROVIDER", "deepseek")
    assert ai_config.get_active_provider() == "deepseek"
    monkeypatch.delenv("RPG_AI_PROVIDER")
    assert ai_config.get_active_provider() == "gemini"


def test_clear_non_active_provider_keeps_active(isolated_rpg_db, monkeypatch):
    from app.modules.rpg.infrastructure import ai_config

    _setup_both_providers(monkeypatch, ai_config)
    ai_config.clear_stored_ai_key("deepseek")
    assert ai_config.get_active_provider() == "gemini"


def test_clear_active_keeps_active_when_env_key_remains(isolated_rpg_db, monkeypatch):
    from app.modules.rpg.infrastructure import ai_config

    _setup_both_providers(monkeypatch, ai_config)
    monkeypatch.setenv("GEMINI_API_KEY", "AIza-env-key-123456")
    ai_config.clear_stored_ai_key("gemini")
    assert ai_config.get_active_provider() == "gemini"
    assert ai_config.get_effective_ai_config("gemini").source == "env"


def test_concurrent_saves_do_not_lose_updates(isolated_rpg_db, monkeypatch):
    import threading

    from app.modules.rpg.infrastructure import ai_config

    _clear_ai_env(monkeypatch)

    def save(provider, key):
        ai_config.save_stored_ai_settings(provider=provider, api_key=key)

    threads = []
    for _ in range(5):
        threads.append(threading.Thread(target=save, args=("gemini", "AIza-thread-gemini-1234")))
        threads.append(threading.Thread(target=save, args=("deepseek", "sk-thread-deepseek-1234")))
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert ai_config.get_effective_ai_config("gemini").api_key == "AIza-thread-gemini-1234"
    assert ai_config.get_effective_ai_config("deepseek").api_key == "sk-thread-deepseek-1234"


def test_post_deepseek_save_keeps_active_when_gemini_has_key(isolated_rpg_db, monkeypatch):
    from app.modules.rpg.infrastructure import ai_config

    _clear_ai_env(monkeypatch)
    ai_config.save_stored_ai_settings(provider="gemini", api_key="AIza-primary-123456", make_active=True)
    client = TestClient(app)
    r = _post_ai(client, {"action": "save", "provider": "deepseek", "apiKey": "sk-ds-backup-123456"})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["provider"] == "gemini"
    assert data["providers"]["deepseek"]["hasApiKey"] is True
    assert data["providers"]["deepseek"]["isActive"] is False
    assert "dự phòng" in data["message"]
    stored = _stored_json(isolated_rpg_db)
    assert stored["providers"]["deepseek"]["apiKey"] == "sk-ds-backup-123456"
    assert stored["providers"]["gemini"]["apiKey"] == "AIza-primary-123456"
    assert "sk-ds-backup-123456" not in r.text


def test_post_deepseek_save_becomes_active_without_primary(isolated_rpg_db, monkeypatch):
    _clear_ai_env(monkeypatch)
    client = TestClient(app)
    r = _post_ai(client, {"action": "save", "provider": "deepseek", "apiKey": "sk-ds-first-123456"})
    assert r.status_code == 200
    data = r.json()
    assert data["provider"] == "deepseek"
    assert data["aiMode"] == "deepseek"
    assert "nguồn chính" in data["message"]


def test_post_make_active_and_set_active(isolated_rpg_db, monkeypatch):
    from app.modules.rpg.infrastructure import ai_config

    _setup_both_providers(monkeypatch, ai_config)
    client = TestClient(app)
    assert ai_config.get_active_provider() == "gemini"

    r = _post_ai(client, {"action": "save", "provider": "deepseek", "model": "deepseek-v4-pro", "makeActive": True})
    assert r.status_code == 200, r.text
    assert r.json()["provider"] == "deepseek"
    assert r.json()["providers"]["deepseek"]["model"] == "deepseek-v4-pro"

    r = _post_ai(client, {"action": "set_active", "provider": "gemini"})
    assert r.status_code == 200
    assert r.json()["provider"] == "gemini"
    assert _stored_json(isolated_rpg_db)["provider"] == "gemini"

    # No key -> 400 for both set_active and makeActive.
    ai_config.clear_stored_ai_key("deepseek")
    r = _post_ai(client, {"action": "set_active", "provider": "deepseek"})
    assert r.status_code == 400
    assert "chưa có API Key" in r.json()["error"]
    r = _post_ai(client, {"action": "save", "provider": "deepseek", "makeActive": True})
    assert r.status_code == 400
    assert ai_config.get_active_provider() == "gemini"

    # set_active without provider is rejected.
    assert _post_ai(client, {"action": "set_active"}).status_code == 400


def test_post_set_active_requires_write_guard(isolated_rpg_db, monkeypatch):
    from app.modules.rpg.infrastructure import ai_config

    _setup_both_providers(monkeypatch, ai_config)
    r = TestClient(app).post(
        _SETTINGS_URL,
        content=json.dumps({"action": "set_active", "provider": "deepseek"}),
        headers={**_HDRS, "Sec-Fetch-Site": "cross-site"},
    )
    assert r.status_code == 403
    assert ai_config.get_active_provider() == "gemini"


def test_post_without_provider_writes_gemini_slot(isolated_rpg_db, monkeypatch):
    from app.modules.rpg.infrastructure import ai_config

    _clear_ai_env(monkeypatch)
    ai_config.save_stored_ai_settings(provider="deepseek", api_key="sk-ds-active-123456", make_active=True)
    r = _post_ai(TestClient(app), {"action": "save", "apiKey": "AIza-legacy-client-123456"})
    assert r.status_code == 200
    stored = _stored_json(isolated_rpg_db)
    assert stored["providers"]["gemini"]["apiKey"] == "AIza-legacy-client-123456"
    assert stored["providers"]["deepseek"]["apiKey"] == "sk-ds-active-123456"
    assert r.json()["provider"] == "deepseek"  # primary untouched


def test_legacy_file_then_deepseek_save_keeps_gemini_key(isolated_rpg_db, monkeypatch):
    from app.modules.rpg.infrastructure import ai_config

    _clear_ai_env(monkeypatch)
    (isolated_rpg_db["tmp_path"] / "rpg-ai-settings.json").write_text(
        json.dumps({"apiKey": "AIzaLegacyKey123456", "model": "gemini-2.5-flash"}), encoding="utf-8"
    )
    r = _post_ai(TestClient(app), {"action": "save", "provider": "deepseek", "apiKey": "sk-ds-after-legacy-1"})
    assert r.status_code == 200
    assert r.json()["provider"] == "gemini"
    assert ai_config.get_effective_ai_config("gemini").api_key == "AIzaLegacyKey123456"
    assert ai_config.get_effective_ai_config("deepseek").api_key == "sk-ds-after-legacy-1"


# --- Verify / list_models flows --------------------------------------------


def test_post_list_models_and_verify_deepseek(isolated_rpg_db, monkeypatch):
    from app.modules.rpg import api as rpg_api

    _clear_ai_env(monkeypatch)
    pings: list[tuple[str, str]] = []

    async def fake_discover(key, *, timeout_sec=6.0):
        return [{"id": "deepseek-flash", "displayName": "Flash"}, {"id": "deepseek-v4-pro", "displayName": "Pro"}]

    async def fake_ping(key, model, *, timeout_sec=6.0):
        pings.append((key, model))

    monkeypatch.setitem(rpg_api._PROVIDER_TABLE["deepseek"], "discover", fake_discover)
    monkeypatch.setitem(rpg_api._PROVIDER_TABLE["deepseek"], "ping", fake_ping)
    client = TestClient(app)

    r = _post_ai(client, {"action": "list_models", "provider": "deepseek", "apiKey": "sk-ds-scan-123456"})
    assert r.status_code == 200
    assert r.json()["recommendedModel"] == "deepseek-flash"
    # Scanning never persists anything.
    assert not (isolated_rpg_db["tmp_path"] / "rpg-ai-settings.json").exists()

    # No key anywhere -> 400.
    assert _post_ai(client, {"action": "list_models", "provider": "deepseek"}).status_code == 400

    r = _post_ai(
        client,
        {"action": "save", "provider": "deepseek", "apiKey": "sk-ds-verify-123456", "model": "deepseek-v4-pro", "verify": True},
    )
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["verified"] is True
    assert data["providers"]["deepseek"]["model"] == "deepseek-v4-pro"
    assert pings == [("sk-ds-verify-123456", "deepseek-v4-pro")]


def test_verify_auto_switch_deepseek_limited_to_presets(isolated_rpg_db, monkeypatch):
    from app.modules.rpg import api as rpg_api

    _clear_ai_env(monkeypatch)
    pings: list[str] = []

    async def fake_discover(key, *, timeout_sec=6.0):
        return [
            {"id": "deepseek-custom-x", "displayName": "x"},
            {"id": "other-model-z", "displayName": "z"},
            {"id": "deepseek-flash", "displayName": "f"},
        ]

    async def fake_ping(key, model, *, timeout_sec=6.0):
        pings.append(model)
        if model != "deepseek-flash":
            raise RuntimeError("HTTP 400 Model Not Exist")

    monkeypatch.setitem(rpg_api._PROVIDER_TABLE["deepseek"], "discover", fake_discover)
    monkeypatch.setitem(rpg_api._PROVIDER_TABLE["deepseek"], "ping", fake_ping)
    client = TestClient(app)

    r = _post_ai(
        client,
        {"action": "save", "provider": "deepseek", "apiKey": "sk-ds-switch-123456", "model": "deepseek-custom-x", "verify": True},
    )
    assert r.status_code == 200, r.text
    assert r.json()["autoSwitchedFrom"] == "deepseek-custom-x"
    assert r.json()["providers"]["deepseek"]["model"] == "deepseek-flash"
    assert "other-model-z" not in pings

    # Only a non-preset model is discoverable -> no auto switch, error returned, nothing saved.
    async def discover_no_preset(key, *, timeout_sec=6.0):
        return [{"id": "deepseek-custom-x", "displayName": "x"}, {"id": "other-model-z", "displayName": "z"}]

    monkeypatch.setitem(rpg_api._PROVIDER_TABLE["deepseek"], "discover", discover_no_preset)
    pings.clear()
    r = _post_ai(
        client,
        {"action": "save", "provider": "deepseek", "model": "deepseek-custom-x", "verify": True},
    )
    assert r.status_code == 400
    assert pings == ["deepseek-custom-x"]
    assert "Model DeepSeek không tồn tại" in r.json()["error"]


def test_verify_timeout_is_hard_capped_and_classified(isolated_rpg_db, monkeypatch):
    from app.modules.rpg import api as rpg_api

    _clear_ai_env(monkeypatch)

    async def hanging_ping(key, model, *, timeout_sec=6.0):
        await asyncio.sleep(30)

    async def hanging_discover(key, *, timeout_sec=6.0):
        await asyncio.sleep(30)

    real_wait_for = asyncio.wait_for

    async def fast_wait_for(aw, timeout):
        return await real_wait_for(aw, timeout=0.05)

    monkeypatch.setitem(rpg_api._PROVIDER_TABLE["deepseek"], "ping", hanging_ping)
    monkeypatch.setitem(rpg_api._PROVIDER_TABLE["deepseek"], "discover", hanging_discover)
    monkeypatch.setattr(rpg_api.asyncio, "wait_for", fast_wait_for)
    r = _post_ai(
        TestClient(app),
        {"action": "save", "provider": "deepseek", "apiKey": "sk-ds-slow-123456", "verify": True},
    )
    assert r.status_code == 400
    assert "timeout" in r.json()["error"]

    r = _post_ai(TestClient(app), {"action": "list_models", "provider": "deepseek", "apiKey": "sk-ds-slow-123456"})
    assert r.status_code == 400
    assert "timeout" in r.json()["error"]


# --- DELETE ----------------------------------------------------------------


def test_delete_ai_settings_provider_validation_and_guard(isolated_rpg_db, monkeypatch):
    from app.modules.rpg.infrastructure import ai_config

    _setup_both_providers(monkeypatch, ai_config)
    client = TestClient(app)

    r = _delete_ai(client, "?provider=deepseek")
    assert r.status_code == 200
    assert r.json()["providers"]["deepseek"]["hasApiKey"] is False
    assert r.json()["providers"]["gemini"]["hasApiKey"] is True
    assert r.json()["provider"] == "gemini"

    assert _delete_ai(client, "?provider=bad").status_code == 400
    r = _delete_ai(client, "?provider=gemini", extra={"Sec-Fetch-Site": "cross-site"})
    assert r.status_code == 403
    assert ai_config.get_effective_ai_config("gemini").has_api_key is True


def test_delete_active_provider_switches_primary(isolated_rpg_db, monkeypatch):
    from app.modules.rpg.infrastructure import ai_config

    _setup_both_providers(monkeypatch, ai_config)
    r = _delete_ai(TestClient(app), "?provider=gemini")
    assert r.status_code == 200
    assert r.json()["provider"] == "deepseek"


# --- Env precedence --------------------------------------------------------


def test_env_provider_key_and_model_precedence(isolated_rpg_db, monkeypatch):
    from app.modules.rpg.infrastructure import ai_config

    _clear_ai_env(monkeypatch)
    monkeypatch.setenv("RPG_AI_PROVIDER", "deepseek")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-env-deepseek-9999")
    monkeypatch.setenv("RPG_DEEPSEEK_MODEL", "deepseek-v4-pro")
    r = TestClient(app).get(_SETTINGS_URL)
    data = r.json()
    assert data["provider"] == "deepseek"
    assert data["providers"]["deepseek"]["source"] == "env"
    assert data["providers"]["deepseek"]["model"] == "deepseek-v4-pro"
    assert data["providers"]["gemini"]["hasApiKey"] is False
    assert "sk-env-deepseek-9999" not in r.text

    # A UI-stored key/model wins over env; stored provider wins over RPG_AI_PROVIDER.
    ai_config.save_stored_ai_settings(provider="deepseek", api_key="sk-ui-deepseek-1111", model="deepseek-flash")
    ai_config.save_stored_ai_settings(provider="gemini", api_key="AIza-ui-gemini-123456", make_active=True)
    cfg = ai_config.get_effective_ai_config("deepseek")
    assert (cfg.source, cfg.model, cfg.api_key) == ("ui", "deepseek-flash", "sk-ui-deepseek-1111")
    assert ai_config.get_active_provider() == "gemini"


# --- DeepSeek engine: retry, errors, redaction -----------------------------


def test_format_deepseek_user_error_mapping():
    from app.modules.rpg.infrastructure.deepseek_engine import format_deepseek_user_error as fmt

    assert "timeout" in fmt("ReadTimeout: ")
    assert "timeout" in fmt("TimeoutError: ")
    assert "Model DeepSeek không tồn tại" in fmt("HTTP 400 Model Not Exist")
    assert "không hợp lệ" in fmt("HTTP 400 Bad request")
    assert "không hợp lệ" in fmt("HTTP 401 Authentication Fails")
    assert "hết số dư" in fmt("HTTP 402 Insufficient Balance")
    assert "rate limit" in fmt("HTTP 429 Rate limit reached")
    assert "quá tải" in fmt("HTTP 503 overloaded")
    assert "Không thể xác thực" in fmt("something odd")


def test_gemini_format_error_classifies_empty_timeout():
    assert "timeout" in gemini_engine.format_gemini_user_error("ReadTimeout: ")
    assert "timeout" in gemini_engine.format_gemini_user_error("TimeoutError: ")


def test_deepseek_429_then_success_retries(monkeypatch):
    import httpx

    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, json={"error": {"message": "slow down"}})
        return _ds_response('{"ok": 1}')

    engine = _mock_deepseek_client(monkeypatch, handler)
    assert _ds_call(engine) == {"ok": 1}
    assert calls["n"] == 2


def test_deepseek_connect_error_retried_once(monkeypatch):
    import httpx

    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        if calls["n"] == 1:
            raise httpx.ConnectError("boom", request=request)
        return _ds_response('{"ok": 2}')

    engine = _mock_deepseek_client(monkeypatch, handler)
    assert _ds_call(engine) == {"ok": 2}
    assert calls["n"] == 2


def test_deepseek_read_timeout_is_not_retried(monkeypatch):
    import httpx

    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        raise httpx.ReadTimeout("slow", request=request)

    engine = _mock_deepseek_client(monkeypatch, handler)
    with pytest.raises(engine.AiProviderError) as exc_info:
        _ds_call(engine)
    assert calls["n"] == 1
    assert "quá thời gian" in str(exc_info.value)


def test_deepseek_model_and_bad_request_messages(monkeypatch):
    import httpx

    engine = _mock_deepseek_client(
        monkeypatch, lambda r: httpx.Response(400, json={"error": {"message": "Model Not Exist"}})
    )
    with pytest.raises(engine.AiProviderError) as exc_info:
        _ds_call(engine)
    assert "Model DeepSeek không tồn tại" in str(exc_info.value)

    engine = _mock_deepseek_client(
        monkeypatch, lambda r: httpx.Response(422, json={"error": {"message": "bad field"}})
    )
    with pytest.raises(engine.AiProviderError) as exc_info:
        _ds_call(engine)
    assert "Yêu cầu tới DeepSeek không hợp lệ" in str(exc_info.value)
    assert not isinstance(exc_info.value, engine.AiSafetyBlockedError)


def test_deepseek_redaction_helper_and_logs(monkeypatch):
    import logging

    import httpx

    from app.modules.rpg.infrastructure.deepseek_engine import _redact

    out = _redact("key sk-abc_DEF-123 and Authorization: Bearer abc.def.ghi end")
    assert "sk-abc_DEF-123" not in out
    assert "abc.def.ghi" not in out
    assert out.count("[REDACTED]") == 2

    engine = _mock_deepseek_client(
        monkeypatch,
        lambda r: httpx.Response(401, json={"error": {"message": "bad key sk-LEAKED-123", "type": "auth", "code": "x"}}),
    )
    records: list[str] = []

    class _FakeLogger:
        def _log(self, msg, *args, **kwargs):
            records.append(msg % args if args else msg)

        error = warning = info = debug = _log

    monkeypatch.setattr(engine, "logger", _FakeLogger())
    with pytest.raises(engine.AiProviderError):
        _ds_call(engine)
    text = " | ".join(records)
    assert "sk-LEAKED-123" not in text
    assert "HTTP 401" in text and "[REDACTED]" in text


def test_both_providers_fail_reports_primary_message(isolated_rpg_db, monkeypatch):
    from app.modules.rpg.infrastructure import ai_config

    _setup_both_providers(monkeypatch, ai_config)
    calls: list[str] = []

    async def run(cfg):
        calls.append(cfg.provider)
        raise gemini_engine.AiProviderError(f"lỗi từ {cfg.provider}")

    with pytest.raises(gemini_engine.AiProviderError) as exc_info:
        asyncio.run(gemini_engine._generate_with_fallback(run))
    assert str(exc_info.value) == "lỗi từ gemini"
    assert calls == ["gemini", "deepseek"]


def test_fallback_safety_block_is_reraised(isolated_rpg_db, monkeypatch):
    from app.modules.rpg.infrastructure import ai_config

    _setup_both_providers(monkeypatch, ai_config)

    async def run(cfg):
        if cfg.provider == "gemini":
            raise gemini_engine.AiProviderError("gemini down")
        raise gemini_engine.AiSafetyBlockedError("blocked by deepseek")

    with pytest.raises(gemini_engine.AiSafetyBlockedError):
        asyncio.run(gemini_engine._generate_with_fallback(run))


# ---------------------------------------------------------------------------
# Memory / prompt coherence improvements
# ---------------------------------------------------------------------------


def _coherence_session(memory: str = "Giờ trong truyện: 01:55"):
    from app.modules.rpg.schemas import PlaySessionInternal, ProtagonistProfile

    return PlaySessionInternal(
        id="s-coh",
        templateId=None,
        title="Truyện thử",
        genre="kinh_di",
        readingStyle="medium",
        protagonist=ProtagonistProfile(name="An Test", role="Sinh viên", personality="Bình tĩnh", flaw="Hay quên"),
        stats=[StatItem(key="sinh_luc", label="Sinh Lực", value=80, max=100, isKey=True)],
        inventory=[],
        npcs=[],
        memorySummary=memory,
        status="ongoing",
        turnCount=8,
        updatedAt=0,
        ownerId="owner-coh",
        worldPrompt="Luật thử",
    )


def _coherence_turns(n: int):
    from app.modules.rpg.schemas import StoryTurnDTO

    return [
        StoryTurnDTO(
            id=f"t{i}",
            sessionId="s-coh",
            turnNumber=i,
            narrative=f"NARRATIVE_MARK_{i}_END",
            choices=["a", "b", "c"],
            createdAt=0,
        )
        for i in range(1, n + 1)
    ]


def test_truncate_memory_summary_under_limit_unchanged():
    from app.modules.rpg.domain.rules import truncate_memory_summary

    assert truncate_memory_summary("Ngắn gọn thôi.", 100) == "Ngắn gọn thôi."


def test_truncate_memory_summary_cuts_at_sentence_end():
    from app.modules.rpg.domain.rules import truncate_memory_summary

    text = "Câu một đã xong. Câu hai cũng xong rồi! Câu ba bị cắt ngang giữa chừng không dấu"
    out = truncate_memory_summary(text, 45)
    assert out == "Câu một đã xong. Câu hai cũng xong rồi!"
    assert len(out) <= 45


def test_truncate_memory_summary_whitespace_fallback_never_splits_word():
    from app.modules.rpg.domain.rules import truncate_memory_summary

    text = "Dấu chấm. " + "từngữ " * 30
    out = truncate_memory_summary(text, 50)
    assert len(out) <= 50
    assert out.endswith("từngữ")
    assert text.startswith(out)


def test_truncate_memory_summary_length_never_exceeds_limit():
    from app.modules.rpg.domain.rules import truncate_memory_summary

    text = "abc def ghi. " * 400
    for limit in (10, 37, 100, 3000):
        assert len(truncate_memory_summary(text, limit)) <= limit


def test_apply_turn_state_update_keeps_memory_up_to_4000_chars():
    stats = [StatItem(key="sinh_luc", label="Sinh Lực", value=80, max=100, isKey=True)]
    mem = ("Một câu ký ức. " * 300).strip()
    assert len(mem) > 4000
    out = TurnOutput(narrative="Mọi việc vẫn ổn.\n\n“Ừ, ổn thật.”", choices=["A", "B", "C"], updatedMemorySummary=mem, gameStatus="ongoing")
    applied = apply_turn_state_update(stats, [], [], out, next_turn_number=2, target_turns=30)
    assert 3500 < len(applied.sanitized_memory) <= 4000

    mid = "Ký ức vừa. " * 100  # ~1100 chars, previously cut at 600
    out2 = TurnOutput(narrative="Mọi việc vẫn ổn.\n\n“Ừ, ổn thật.”", choices=["A", "B", "C"], updatedMemorySummary=mid, gameStatus="ongoing")
    applied2 = apply_turn_state_update(stats, [], [], out2, next_turn_number=2, target_turns=30)
    assert applied2.sanitized_memory == mid.strip()


def test_build_turn_user_input_uses_last_six_turns():
    text = gemini_engine.build_turn_user_input(_coherence_session(), _coherence_turns(8), "đi tiếp")
    assert "DIỄN BIẾN 6 LƯỢT GẦN NHẤT" in text
    for i in range(3, 9):
        assert f"NARRATIVE_MARK_{i}_END" in text
    assert "NARRATIVE_MARK_2_END" not in text
    assert "NARRATIVE_MARK_1_END" not in text


def test_build_system_instruction_has_memory_sections_and_npc_rule():
    text = gemini_engine.build_system_instruction(_coherence_session())
    assert "memoryUpdate" in text
    assert "250–350 chữ" not in text
    assert "NPC CŨNG KHÔNG ĐƯỢC" in text
    assert "BÍ MẬT PHẢI MỞ DẦN" in text


def test_gemini_config_uses_4096_max_output_tokens(monkeypatch):
    captured: dict = {}

    class FakeResp:
        candidates = [type("C", (), {"finish_reason": "STOP"})()]
        text = '{"ok": true}'

    class FakeAioModels:
        async def generate_content(self, **kwargs):
            captured.update(kwargs)
            return FakeResp()

    class FakeClient:
        def __init__(self, **kwargs):
            self.aio = type("Aio", (), {"models": FakeAioModels()})()

    monkeypatch.setattr(gemini_engine.genai, "Client", FakeClient)
    result = asyncio.run(
        gemini_engine._call_gemini_json(
            api_key="test-key",
            model="gemini-2.5-flash",
            system_instruction="sys",
            contents="c",
            json_schema={"type": "object"},
            temperature=0.5,
        )
    )
    assert result == {"ok": True}
    assert captured["config"].max_output_tokens == 4096


def test_bus_template_world_prompt_mentions_both_win_paths():
    bus = next(s for s in load_seed_stories() if "0 Giờ 49" in s.title)
    wp = bus.worldPrompt
    assert "Km 49" in wp and "bùa" in wp and "phanh khẩn cấp" in wp
    assert "04:49" in wp and "01:55" in wp
    assert "trước 04:49" not in wp
    assert "ĐÚNG LÚC xe qua Km 49" in wp
    assert "vòng lặp tiếp tục" in wp


# ---------------------------------------------------------------------------
# Memory labels, truncation, custom-story goal, brief memory length
# ---------------------------------------------------------------------------


def _assert_labels_in_order(text: str):
    from app.modules.rpg.domain.rules import MEMORY_SECTION_LABELS

    positions = [text.index(label) for label in MEMORY_SECTION_LABELS]
    assert positions == sorted(positions)


def test_truncate_memory_summary_exactly_at_limit_unchanged():
    from app.modules.rpg.domain.rules import truncate_memory_summary

    text = "Một hai ba bốn năm sáu bảy"
    assert truncate_memory_summary(text, len(text)) == text


def test_truncate_memory_summary_whitespace_right_after_window_keeps_last_word():
    from app.modules.rpg.domain.rules import truncate_memory_summary

    text = "aaaa bbbb cccc dddd"
    assert truncate_memory_summary(text, 9) == "aaaa bbbb"


def test_truncate_memory_summary_sentence_threshold_is_60_percent():
    from app.modules.rpg.domain.rules import truncate_memory_summary

    # Dấu chấm ở chỉ số 11 -> 12 ký tự = đúng 60% của 20: chưa đủ ngưỡng, cắt ở khoảng trắng.
    below = "a" * 11 + "." + " bbbbbb" + " " + "c" * 16
    assert truncate_memory_summary(below, 20) == "a" * 11 + ". bbbbbb"
    # Dấu chấm ở chỉ số 12 -> 13 ký tự > 60%: cắt ở cuối câu.
    above = "a" * 12 + "." + " bbbbbb" + " " + "c" * 16
    assert truncate_memory_summary(above, 20) == "a" * 12 + "."


def test_truncate_memory_summary_cuts_at_newline_boundary():
    from app.modules.rpg.domain.rules import truncate_memory_summary

    text = "dòng một ngắn\ndòng hai khá dài hơn nhiều nữa"
    assert truncate_memory_summary(text, 20) == "dòng một ngắn"


def test_truncate_memory_summary_no_whitespace_hard_cuts():
    from app.modules.rpg.domain.rules import truncate_memory_summary

    assert truncate_memory_summary("x" * 50, 20) == "x" * 20


def _four_section_memory(event_count: int) -> str:
    events = " ".join(f"Sự kiện số {i:03d} đã xảy ra." for i in range(1, event_count + 1))
    return (
        "Giờ trong truyện: 02:10\n"
        "Mục tiêu đang theo đuổi: Tìm ra kẻ đánh cắp chiếc đồng hồ gia truyền.\n"
        "Manh mối & ai biết gì: Chỉ mình Bạn biết về dấu chân.\n"
        f"Diễn biến chính: {events}"
    )


def test_truncate_memory_summary_section_aware_drops_oldest_events():
    from app.modules.rpg.domain.rules import MEMORY_SECTION_LABELS, truncate_memory_summary

    text = _four_section_memory(200)
    limit = 3000
    assert len(text) > limit
    out = truncate_memory_summary(text, limit)
    assert len(out) <= limit
    for label in MEMORY_SECTION_LABELS:
        assert label in out
    _assert_labels_in_order(out)
    # Ba mục đầu giữ nguyên, câu mới nhất còn, câu cũ nhất bị bỏ.
    assert out.startswith(text[: text.index("Diễn biến chính:")])
    assert "Sự kiện số 200 đã xảy ra." in out
    assert "Sự kiện số 001 " not in out
    # Bỏ trọn câu: phần đầu mục là một câu nguyên vẹn.
    body = out.split("Diễn biến chính:", 1)[1].strip()
    assert body.startswith("Sự kiện số ") and body.endswith("đã xảy ra.")


def test_truncate_memory_summary_section_aware_handles_dien_bien_not_last():
    from app.modules.rpg.domain.rules import truncate_memory_summary

    events = " ".join(f"Sự kiện số {i:03d} đã xảy ra." for i in range(1, 80))
    text = (
        f"Diễn biến chính: {events}\n"
        "Giờ trong truyện: 03:00\n"
        "Mục tiêu đang theo đuổi: Thoát khỏi tòa nhà.\n"
        "Manh mối & ai biết gì: Không ai biết."
    )
    out = truncate_memory_summary(text, 1000)
    assert len(out) <= 1000
    assert out.endswith("Manh mối & ai biết gì: Không ai biết.")
    assert "Giờ trong truyện: 03:00" in out
    assert "Sự kiện số 079 đã xảy ra." in out
    assert "Sự kiện số 001 " not in out


def test_truncate_memory_summary_section_aware_falls_back_to_generic_cut():
    from app.modules.rpg.domain.rules import truncate_memory_summary

    # Mục "Diễn biến chính:" chỉ có một câu rất dài không dấu chấm: không bỏ được câu cũ.
    text = "Giờ trong truyện: 01:00\nDiễn biến chính: " + "từ " * 100
    out = truncate_memory_summary(text, 120)
    assert len(out) <= 120
    assert text.startswith(out)
    assert out.endswith("từ")


def test_start_from_template_initial_memory_has_four_labels_in_order(isolated_rpg_db):
    from app.modules.rpg.application.service import rpg_service
    from app.modules.rpg.schemas import StartTemplateRequest

    repo: RpgRepository = isolated_rpg_db["repo"]
    session, _ = asyncio.run(
        rpg_service.start_from_template("mem-owner", StartTemplateRequest(templateId="tpl_kinh_di_tang_13", readingStyle="medium"))
    )
    internal = repo.get_session_by_id(session.id, "mem-owner")
    assert internal is not None
    _assert_labels_in_order(internal.memorySummary)
    assert len(internal.memorySummary.splitlines()) == 4


_CUSTOM_GOAL = "Tìm ra kẻ đã đánh cắp chiếc đồng hồ gia truyền"


def _custom_request():
    from app.modules.rpg.schemas import ProtagonistProfile, StartCustomRequest

    return StartCustomRequest(
        title="Truyện Thử Nghiệm",
        genre="kinh_di",
        readingStyle="medium",
        protagonist=ProtagonistProfile(name="An Test", role="Sinh viên", personality="Bình tĩnh", flaw="Hay quên"),
        worldSetting="Một ngôi nhà cổ bị bỏ hoang ở ngoại ô thành phố.",
        goal=_CUSTOM_GOAL,
    )


def _patch_opening(monkeypatch, opening: CustomOpeningOutput):
    async def fake_opening(payload, target_turns=30):
        return opening

    monkeypatch.setattr(
        "app.modules.rpg.application.service.generate_custom_story_opening", fake_opening
    )


def test_start_custom_story_keeps_public_goal_and_bounds_memory(isolated_rpg_db, monkeypatch):
    from app.modules.rpg.application.service import rpg_service

    long_memory = (
        "Giờ trong truyện: 01:00\n"
        f"Mục tiêu đang theo đuổi: {_CUSTOM_GOAL}.\n"
        "Manh mối & ai biết gì: Chưa có.\n"
        "Diễn biến chính: " + " ".join(f"Sự kiện {i:04d} đã xảy ra." for i in range(1, 400))
    )
    assert len(long_memory) > 3000
    _patch_opening(
        monkeypatch,
        CustomOpeningOutput(
            openingScene="Bạn đứng trước cánh cổng gỉ sét của ngôi nhà cổ.",
            worldSecretsPrompt="Bí mật ẩn: kẻ trộm là người quản gia.",
            initialMemorySummary=long_memory,
        ),
    )
    repo: RpgRepository = isolated_rpg_db["repo"]
    session, _ = asyncio.run(rpg_service.start_custom_story("custom-owner-1", _custom_request()))
    internal = repo.get_session_by_id(session.id, "custom-owner-1")
    assert internal is not None
    assert "Bí mật ẩn: kẻ trộm là người quản gia." in internal.worldPrompt
    assert "MỤC TIÊU CỦA NGƯỜI CHƠI (công khai" in internal.worldPrompt
    assert internal.worldPrompt.endswith(_CUSTOM_GOAL)
    assert len(internal.memorySummary) <= 4000
    assert _CUSTOM_GOAL in internal.memorySummary
    _assert_labels_in_order(internal.memorySummary)


def test_start_custom_story_empty_ai_fields_still_carry_goal(isolated_rpg_db, monkeypatch):
    from app.modules.rpg.application.service import rpg_service

    _patch_opening(
        monkeypatch,
        CustomOpeningOutput(
            openingScene="Bạn đứng trước cánh cổng gỉ sét của ngôi nhà cổ.",
            worldSecretsPrompt="",
            initialMemorySummary="",
        ),
    )
    repo: RpgRepository = isolated_rpg_db["repo"]
    session, _ = asyncio.run(rpg_service.start_custom_story("custom-owner-2", _custom_request()))
    internal = repo.get_session_by_id(session.id, "custom-owner-2")
    assert internal is not None
    assert "Bối cảnh: Một ngôi nhà cổ bị bỏ hoang" in internal.worldPrompt
    assert "MỤC TIÊU CỦA NGƯỜI CHƠI (công khai" in internal.worldPrompt
    assert _CUSTOM_GOAL in internal.worldPrompt
    _assert_labels_in_order(internal.memorySummary)
    goal_line = next(
        line for line in internal.memorySummary.splitlines() if line.startswith("Mục tiêu đang theo đuổi:")
    )
    assert _CUSTOM_GOAL in goal_line


def _valid_outline():
    from app.modules.rpg.schemas import StoryOutline

    return StoryOutline(
        centralConflict="Xung đột thử",
        beats=[{"key": k, "summary": k} for k in ("inciting", "midpoint", "dark_moment", "climax")],
    )


def test_start_custom_story_fetches_outline_when_opening_lacks_one(isolated_rpg_db, monkeypatch):
    from app.modules.rpg.application import service as service_mod
    from app.modules.rpg.application.service import rpg_service

    _patch_opening(
        monkeypatch,
        CustomOpeningOutput(openingScene="Bạn đứng trước cánh cổng gỉ sét của ngôi nhà cổ.", worldSecretsPrompt="BI_MAT"),
    )
    calls: list[float] = []

    async def fake_outline(payload, opening, target_turns, budget_sec=0.0):
        calls.append(budget_sec)
        assert opening.worldSecretsPrompt == "BI_MAT"
        return _valid_outline()

    monkeypatch.setattr(service_mod, "generate_custom_story_outline", fake_outline)
    repo: RpgRepository = isolated_rpg_db["repo"]
    session, _ = asyncio.run(rpg_service.start_custom_story("custom-owner-ol", _custom_request()))
    internal = repo.get_session_by_id(session.id, "custom-owner-ol")
    assert len(calls) == 1 and 0 < calls[0] <= service_mod.OUTLINE_BUDGET_SEC
    assert internal.storyOutline is not None
    assert internal.storyOutline.centralConflict == "Xung đột thử"


def test_start_custom_story_keeps_opening_outline_without_extra_call(isolated_rpg_db, monkeypatch):
    from app.modules.rpg.application import service as service_mod
    from app.modules.rpg.application.service import rpg_service

    _patch_opening(
        monkeypatch,
        CustomOpeningOutput(
            openingScene="Bạn đứng trước cánh cổng gỉ sét của ngôi nhà cổ.", storyOutline=_valid_outline()
        ),
    )

    async def boom(*args, **kwargs):
        raise AssertionError("không được gọi dàn ý dự phòng")

    monkeypatch.setattr(service_mod, "generate_custom_story_outline", boom)
    repo: RpgRepository = isolated_rpg_db["repo"]
    session, _ = asyncio.run(rpg_service.start_custom_story("custom-owner-ol2", _custom_request()))
    assert repo.get_session_by_id(session.id, "custom-owner-ol2").storyOutline is not None


def test_custom_opening_prompt_requires_goal_in_memory(isolated_rpg_db, monkeypatch):
    from app.modules.rpg.infrastructure import ai_config

    _setup_both_providers(monkeypatch, ai_config)
    captured: dict = {}

    async def fake_call_json(cfg, **kwargs):
        captured.update(kwargs)
        return {
            "openingScene": "Bạn đứng trước cánh cổng gỉ sét của ngôi nhà cổ.",
            "openingChoices": ["a", "b", "c"],
        }

    monkeypatch.setattr(gemini_engine, "_call_json", fake_call_json)
    asyncio.run(gemini_engine.generate_custom_story_opening(_custom_request()))
    prompt = captured["contents"]
    assert f"- Mục tiêu chính: {_CUSTOM_GOAL}" in prompt
    assert 'Mục tiêu đang theo đuổi:" PHẢI chứa mục tiêu chính của người chơi' in prompt
    from app.modules.rpg.domain.rules import MEMORY_SECTION_LABELS

    for label in MEMORY_SECTION_LABELS:
        assert label in prompt


def test_system_instruction_memory_update_independent_of_reading_style():
    # Ký ức do code ghép nên prompt không còn yêu cầu độ dài ký ức theo nhịp đọc.
    medium = gemini_engine.build_system_instruction(_coherence_session())
    brief_session = _coherence_session().model_copy(update={"readingStyle": "brief"})
    brief = gemini_engine.build_system_instruction(brief_session)
    for text in (medium, brief):
        assert "memoryUpdate" in text
        assert "250–350 chữ" not in text and "200–300 chữ" not in text


def test_system_instruction_public_goal_is_not_a_secret_and_npc_name_rule():
    text = gemini_engine.build_system_instruction(_coherence_session())
    assert "KHÔNG phải bí mật" in text
    assert 'giữ trong ký ức mục "Mục tiêu đang theo đuổi:"' in text
    assert "đã biết tên trong truyện" in text


def test_generate_with_fallback_logs_elapsed_time(isolated_rpg_db, monkeypatch):
    import logging

    from app.modules.rpg.infrastructure import ai_config

    _setup_both_providers(monkeypatch, ai_config)
    messages: list[str] = []

    class _Capture(logging.Handler):
        def emit(self, record):
            messages.append(record.getMessage())

    handler = _Capture(level=logging.INFO)
    # Alembic fileConfig (isolated_rpg_db) tắt các logger có sẵn; bật lại để bắt log.
    monkeypatch.setattr(gemini_engine.logger, "disabled", False)
    monkeypatch.setattr(gemini_engine.logger, "level", logging.INFO)
    gemini_engine.logger.addHandler(handler)

    async def run(cfg):
        return "ok"

    try:
        assert asyncio.run(gemini_engine._generate_with_fallback(run)) == "ok"
    finally:
        gemini_engine.logger.removeHandler(handler)
    assert any("output generated by gemini" in m and " in " in m and m.endswith("s") for m in messages), messages


# ---------------------------------------------------------------------------
# Story arc: độ dài truyện, dàn ý kín (Task 2)
# ---------------------------------------------------------------------------

_ARC_BEAT_KEYS = ("inciting", "midpoint", "dark_moment", "climax")


def _arc_outline(conflict: str = "BÍ_MẬT_DÀN_Ý") -> StoryOutline:
    return StoryOutline(
        centralConflict=conflict,
        antagonist="a",
        beats=[{"key": k, "summary": "s"} for k in _ARC_BEAT_KEYS],
        victoryEnding="v",
        tragicEnding="t",
        plantedClues=[],
    )


def _arc_create_session(repo: RpgRepository, **extra):
    tpl = repo.get_template_by_id("tpl_kinh_di_tang_13")
    assert tpl is not None
    return repo.create_session(
        owner_id="arc-user",
        template_id=tpl.id,
        title=tpl.title,
        genre=tpl.genre,
        reading_style="medium",
        protagonist=tpl.protagonist,
        world_prompt=tpl.worldPrompt,
        stats=tpl.initialStats,
        inventory=tpl.initialInventory,
        npcs=tpl.initialNpcs,
        memory_summary="m",
        opening_chapter_title="C1",
        opening_scene=tpl.openingScene,
        opening_choices=tpl.openingChoices,
        **extra,
    )


def _arc_set_columns(session_id: str, **values) -> None:
    from sqlalchemy import update as sa_update

    from app.db.session import db_session
    from app.modules.rpg.models import RpgPlaySessionModel

    with db_session() as db:
        db.execute(sa_update(RpgPlaySessionModel).where(RpgPlaySessionModel.id == session_id).values(**values))
        db.commit()


def test_seed_templates_start_with_zero_reads():
    raw = json.loads((PROJECT_ROOT / "app/modules/rpg/domain/seed_stories.json").read_text(encoding="utf-8"))
    templates = raw if isinstance(raw, list) else raw.get("templates", raw.get("stories", []))
    assert templates
    assert all(t["readCount"] == 0 for t in templates)


def test_recount_migration_sets_read_count_to_real_sessions(isolated_rpg_db):
    from sqlalchemy import create_engine, text

    cfg = isolated_rpg_db["alembic_cfg"]
    repo: RpgRepository = isolated_rpg_db["repo"]
    _arc_create_session(repo)
    _arc_create_session(repo)

    command.downgrade(cfg, "i7d8e9f0a1b2")
    eng = create_engine(isolated_rpg_db["db_url"])
    try:
        with eng.begin() as conn:
            conn.execute(text("UPDATE rpg_story_templates SET read_count = 2410"))
    finally:
        eng.dispose()

    command.upgrade(cfg, "head")
    eng = create_engine(isolated_rpg_db["db_url"])
    try:
        with eng.connect() as conn:
            counts = dict(conn.execute(text("SELECT id, read_count FROM rpg_story_templates")).all())
    finally:
        eng.dispose()
    assert counts["tpl_kinh_di_tang_13"] == 2
    assert all(v == 0 for k, v in counts.items() if k != "tpl_kinh_di_tang_13")


def test_story_arc_migration_down_and_up(isolated_rpg_db):
    from sqlalchemy import create_engine, inspect

    cfg = isolated_rpg_db["alembic_cfg"]
    command.downgrade(cfg, "h6c7d8e9f0a1")
    eng = create_engine(isolated_rpg_db["db_url"])
    try:
        cols = {c["name"] for c in inspect(eng).get_columns("rpg_play_sessions")}
        assert "target_turns" not in cols and "story_outline" not in cols
    finally:
        eng.dispose()
    command.upgrade(cfg, "head")
    eng = create_engine(isolated_rpg_db["db_url"])
    try:
        cols = {c["name"] for c in inspect(eng).get_columns("rpg_play_sessions")}
    finally:
        eng.dispose()
    assert {"target_turns", "story_outline"} <= cols


def test_session_dto_exposes_target_and_act_but_never_outline(isolated_rpg_db):
    repo: RpgRepository = isolated_rpg_db["repo"]
    ses, _ = _arc_create_session(repo, target_turns=15, story_outline=_arc_outline())
    assert ses.storyOutline is not None and ses.storyOutline.centralConflict == "BÍ_MẬT_DÀN_Ý"
    public = to_public_session(ses)
    dumped = public.model_dump_json()
    assert "BÍ_MẬT_DÀN_Ý" not in dumped and "storyOutline" not in dumped
    assert public.targetTurns == 15 and public.act == 1

    reread = repo.get_session_by_id(ses.id, "arc-user")
    assert reread is not None and reread.storyOutline is not None and reread.targetTurns == 15


def test_corrupt_outline_json_reads_as_none(isolated_rpg_db):
    repo: RpgRepository = isolated_rpg_db["repo"]
    ses, _ = _arc_create_session(repo, target_turns=30, story_outline=_arc_outline())
    for bad in ('{"beats": 1}', "không phải json", '{"centralConflict": "x", "beats": []}'):
        _arc_set_columns(ses.id, story_outline=bad)
        reread = repo.get_session_by_id(ses.id, "arc-user")
        assert reread is not None and reread.storyOutline is None


def test_legacy_null_target_turns_uses_effective_target(isolated_rpg_db):
    repo: RpgRepository = isolated_rpg_db["repo"]
    ses, _ = _arc_create_session(repo)
    _arc_set_columns(ses.id, target_turns=None, turn_count=45)
    reread = repo.get_session_by_id(ses.id, "arc-user")
    assert reread is not None and reread.targetTurns == 55 and reread.act == 3

    _arc_set_columns(ses.id, turn_count=5)
    assert repo.get_session_by_id(ses.id, "arc-user").targetTurns == 30


def test_append_turn_persists_target_turns(isolated_rpg_db):
    repo: RpgRepository = isolated_rpg_db["repo"]
    ses, _ = _arc_create_session(repo)
    _arc_set_columns(ses.id, target_turns=None)
    updated, _ = repo.append_turn_and_update_session(
        session_id=ses.id,
        owner_id="arc-user",
        expected_turn_count=1,
        chapter_title=None,
        user_action="x",
        narrative="Đoạn truyện tiếp theo.",
        choices=["a", "b", "c"],
        state_diff=StateDiff(),
        next_stats=ses.stats,
        next_inventory=ses.inventory,
        next_npcs=ses.npcs,
        updated_memory_summary="m",
        next_status="ongoing",
        target_turns=30,
    )
    from app.db.session import db_session
    from app.modules.rpg.models import RpgPlaySessionModel

    with db_session() as db:
        assert db.get(RpgPlaySessionModel, ses.id).target_turns == 30
    assert updated.targetTurns == 30


def test_start_requests_accept_story_length():
    from app.modules.rpg.schemas import StartTemplateRequest

    assert StartTemplateRequest(templateId="x").storyLength == "medium"
    assert StartTemplateRequest(templateId="x", storyLength="long").storyLength == "long"
    with pytest.raises(ValidationError):
        StartTemplateRequest(templateId="x", storyLength="epic")


# ---------------------------------------------------------------------------
# Story arc: ép kết trong ngân sách lượt (Task 3)
# ---------------------------------------------------------------------------


def _arc_stats(v: int = 80) -> list[StatItem]:
    return [StatItem(key="sinh_luc", label="Sinh Lực", value=v, max=100, isKey=True)]


def _arc_out(status: str, choices=("A", "B", "C")) -> TurnOutput:
    return TurnOutput(narrative="Đoạn truyện đủ dài để hợp lệ.", choices=list(choices), gameStatus=status)


def test_victory_blocked_before_climax_and_choices_refilled():
    r = apply_turn_state_update(_arc_stats(), [], [], _arc_out("victory", []), next_turn_number=26, target_turns=30)
    assert r.next_status == "ongoing" and len(r.normalized_choices) == 3 and not r.forced_ending


def test_victory_allowed_from_climax_turn():
    r = apply_turn_state_update(_arc_stats(), [], [], _arc_out("victory", []), next_turn_number=27, target_turns=30)
    assert r.next_status == "victory" and r.normalized_choices == []


def test_ongoing_at_target_is_spare_turn_not_forced():
    r = apply_turn_state_update(_arc_stats(), [], [], _arc_out("ongoing"), next_turn_number=30, target_turns=30)
    assert r.next_status == "ongoing" and not r.forced_ending and len(r.normalized_choices) == 3


@pytest.mark.parametrize("hp,expected", [(31, "victory"), (30, "bad_ending"), (5, "bad_ending")])
def test_ongoing_after_spare_turn_is_forced_by_key_stat(hp, expected):
    r = apply_turn_state_update(_arc_stats(hp), [], [], _arc_out("ongoing"), next_turn_number=31, target_turns=30)
    assert r.next_status == expected and r.forced_ending and r.normalized_choices == []


def test_early_bad_ending_still_allowed():
    r = apply_turn_state_update(_arc_stats(), [], [], _arc_out("bad_ending", []), next_turn_number=3, target_turns=30)
    assert r.next_status == "bad_ending" and not r.forced_ending


# ---------------------------------------------------------------------------
# Story arc: prompt, schema theo lượt, sinh dàn ý (Task 4)
# ---------------------------------------------------------------------------


def test_turn_schema_enum_follows_turn(isolated_rpg_db, monkeypatch):
    from app.modules.rpg.infrastructure import ai_config

    _setup_both_providers(monkeypatch, ai_config)
    captured: dict = {}

    async def fake_call(cfg, **kw):
        captured["schema"] = kw["json_schema"]
        captured["contents"] = kw["contents"]
        return {"narrative": "Đoạn truyện đủ dài.", "choices": [], "gameStatus": "victory"}

    monkeypatch.setattr(gemini_engine, "_call_json", fake_call)
    final = _coherence_session().model_copy(update={"turnCount": 29, "targetTurns": 30})
    asyncio.run(gemini_engine.generate_next_story_turn(final, [], "hành động"))
    assert captured["schema"]["properties"]["gameStatus"]["enum"] == ["victory", "bad_ending"]
    assert "NHIỆM VỤ ĐẠO DIỄN CHO LƯỢT 30/30" in captured["contents"]

    early = _coherence_session().model_copy(update={"turnCount": 4, "targetTurns": 30})
    asyncio.run(gemini_engine.generate_next_story_turn(early, [], "hành động"))
    assert captured["schema"]["properties"]["gameStatus"]["enum"] == ["ongoing", "bad_ending"]
    # Hằng schema gốc không bị sửa.
    from app.modules.rpg.schemas import TURN_OUTPUT_JSON_SCHEMA

    assert TURN_OUTPUT_JSON_SCHEMA["properties"]["gameStatus"]["enum"] == ["ongoing", "victory", "bad_ending"]


def test_turn_input_includes_hidden_outline_block_only_when_present():
    ses = _coherence_session()
    assert "DÀN Ý KÍN" not in gemini_engine.build_turn_user_input(ses, [], "x")
    with_outline = ses.model_copy(update={"storyOutline": _arc_outline("CX_MARKER")})
    text = gemini_engine.build_turn_user_input(with_outline, [], "x")
    assert "DÀN Ý KÍN" in text and "CX_MARKER" in text


def test_system_instruction_pacing_rules_and_lengths():
    medium = gemini_engine.build_system_instruction(_coherence_session())
    assert "150–220 chữ" in medium
    assert "NHỊP TRUYỆN" in medium
    assert "sau nhiều lượt kịch tính" not in medium
    brief = gemini_engine.build_system_instruction(_coherence_session().model_copy(update={"readingStyle": "brief"}))
    assert "80–120 chữ" in brief


def test_custom_opening_invalid_outline_becomes_none():
    out = CustomOpeningOutput(openingScene="Mở đầu đủ dài cho truyện.", storyOutline={"beats": "sai"})
    assert out.storyOutline is None
    ok = CustomOpeningOutput(openingScene="Mở đầu đủ dài cho truyện.", storyOutline=_arc_outline().model_dump())
    assert ok.storyOutline is not None


def test_custom_opening_schema_asks_for_outline_but_parsing_tolerates_missing():
    from app.modules.rpg.schemas import CUSTOM_OPENING_JSON_SCHEMA

    assert "storyOutline" in CUSTOM_OPENING_JSON_SCHEMA["properties"]
    assert "storyOutline" in CUSTOM_OPENING_JSON_SCHEMA["required"]
    assert CustomOpeningOutput(openingScene="Bạn đứng trước cánh cổng gỉ sét.").storyOutline is None


def test_generate_story_outline_returns_none_on_error_and_does_not_fall_back(isolated_rpg_db, monkeypatch):
    from app.modules.rpg.infrastructure import ai_config

    _setup_both_providers(monkeypatch, ai_config)
    calls: list[str] = []

    async def boom(cfg, **kw):
        calls.append(cfg.provider)
        raise gemini_engine.AiProviderError("x")

    monkeypatch.setattr(gemini_engine, "_call_json", boom)
    tpl = isolated_rpg_db["repo"].get_template_by_id("tpl_kinh_di_tang_13")
    assert asyncio.run(gemini_engine.generate_story_outline(tpl, 30)) is None
    assert len(calls) == 1


def test_generate_story_outline_parses_valid_output(isolated_rpg_db, monkeypatch):
    from app.modules.rpg.infrastructure import ai_config

    _setup_both_providers(monkeypatch, ai_config)
    seen: dict = {}

    async def ok(cfg, **kw):
        seen["contents"] = kw["contents"]
        return _arc_outline("XUNG_ĐỘT").model_dump()

    monkeypatch.setattr(gemini_engine, "_call_json", ok)
    tpl = isolated_rpg_db["repo"].get_template_by_id("tpl_kinh_di_tang_13")
    outline = asyncio.run(gemini_engine.generate_story_outline(tpl, 15))
    assert outline is not None and outline.centralConflict == "XUNG_ĐỘT"
    assert "15" in seen["contents"]


# ---------------------------------------------------------------------------
# Story arc: service, quota, API (Task 5)
# ---------------------------------------------------------------------------


def _arc_fake_turn(status: str = "ongoing"):
    async def fake(session, recent_turns, user_action):
        return TurnOutput(
            narrative="Bạn tiến lên giữa bóng tối.\n\n“Không còn đường lùi.”",
            choices=["A", "B", "C"] if status == "ongoing" else [],
            updatedMemorySummary="tóm tắt",
            gameStatus=status,
        )

    return fake


def test_template_start_survives_outline_failure(isolated_rpg_db, monkeypatch):
    from app.modules.rpg.application.service import rpg_service
    from app.modules.rpg.schemas import StartTemplateRequest

    async def failing_outline(template, target_turns):
        return None

    monkeypatch.setattr("app.modules.rpg.application.service.generate_story_outline", failing_outline)
    ses, first = asyncio.run(
        rpg_service.start_from_template(
            "arc-u1", StartTemplateRequest(templateId="tpl_kinh_di_tang_13", storyLength="short")
        )
    )
    assert ses.targetTurns == 15 and first.turnNumber == 1
    internal = isolated_rpg_db["repo"].get_session_by_id(ses.id, "arc-u1")
    assert internal.storyOutline is None


def test_template_start_stores_generated_outline(isolated_rpg_db, monkeypatch):
    from app.modules.rpg.application.service import rpg_service
    from app.modules.rpg.schemas import StartTemplateRequest

    seen: dict = {}

    async def outline(template, target_turns):
        seen["target"] = target_turns
        return _arc_outline("TPL_OUTLINE")

    monkeypatch.setattr("app.modules.rpg.application.service.generate_story_outline", outline)
    ses, _ = asyncio.run(
        rpg_service.start_from_template(
            "arc-u2", StartTemplateRequest(templateId="tpl_kinh_di_tang_13", storyLength="long")
        )
    )
    assert seen["target"] == 50 and ses.targetTurns == 50
    internal = isolated_rpg_db["repo"].get_session_by_id(ses.id, "arc-u2")
    assert internal.storyOutline is not None and internal.storyOutline.centralConflict == "TPL_OUTLINE"


def test_custom_start_stores_outline_and_target(isolated_rpg_db, monkeypatch):
    from app.modules.rpg.application.service import rpg_service

    seen: dict = {}

    async def fake_opening(payload, target_turns):
        seen["target"] = target_turns
        return CustomOpeningOutput(
            openingScene="Bạn mở mắt giữa căn phòng lạ.\n\n“Ai đó?”",
            openingChoices=["A", "B", "C"],
            storyOutline=_arc_outline("CUSTOM_OUTLINE").model_dump(),
        )

    monkeypatch.setattr("app.modules.rpg.application.service.generate_custom_story_opening", fake_opening)
    req = _custom_request().model_copy(update={"storyLength": "long"})
    ses, _ = asyncio.run(rpg_service.start_custom_story("arc-u3", req))
    assert seen["target"] == 50 and ses.targetTurns == 50
    internal = isolated_rpg_db["repo"].get_session_by_id(ses.id, "arc-u3")
    assert internal.storyOutline is not None and internal.storyOutline.centralConflict == "CUSTOM_OUTLINE"


def test_soft_quota_blocks_new_story_but_not_ongoing_turns(isolated_rpg_db, monkeypatch):
    from app.modules.rpg.application.service import QuotaExceededError, rpg_service
    from app.modules.rpg.schemas import StartTemplateRequest, TurnActionRequest

    ses, _ = _arc_create_session(isolated_rpg_db["repo"], target_turns=30)
    monkeypatch.setenv("RPG_DAILY_TURN_LIMIT", "2")
    monkeypatch.setattr(rpg_service.repo, "count_user_turns_since", lambda owner, since: 2)
    monkeypatch.setattr("app.modules.rpg.application.service.generate_next_story_turn", _arc_fake_turn())

    with pytest.raises(QuotaExceededError):
        asyncio.run(rpg_service.start_from_template("arc-user", StartTemplateRequest(templateId="tpl_kinh_di_tang_13")))
    with pytest.raises(QuotaExceededError):
        asyncio.run(rpg_service.start_custom_story("arc-user", _custom_request()))
    result = asyncio.run(rpg_service.play_turn(ses.id, "arc-user", TurnActionRequest(choiceIndex=0)))
    assert result["session"]["turnCount"] == 2


def test_hard_quota_blocks_all_turns(isolated_rpg_db, monkeypatch):
    from app.modules.rpg.application.service import QuotaExceededError, rpg_service
    from app.modules.rpg.schemas import TurnActionRequest

    ses, _ = _arc_create_session(isolated_rpg_db["repo"], target_turns=30)
    monkeypatch.setenv("RPG_DAILY_TURN_LIMIT", "2")
    monkeypatch.setattr(rpg_service.repo, "count_user_turns_since", lambda owner, since: 4)
    monkeypatch.setattr("app.modules.rpg.application.service.generate_next_story_turn", _arc_fake_turn())
    with pytest.raises(QuotaExceededError):
        asyncio.run(rpg_service.play_turn(ses.id, "arc-user", TurnActionRequest(choiceIndex=0)))

    monkeypatch.setenv("RPG_DAILY_TURN_HARD_LIMIT", "10")
    result = asyncio.run(rpg_service.play_turn(ses.id, "arc-user", TurnActionRequest(choiceIndex=0)))
    assert result["session"]["turnCount"] == 2


def test_legacy_session_target_is_persisted_on_next_turn(isolated_rpg_db, monkeypatch):
    from app.db.session import db_session
    from app.modules.rpg.application.service import rpg_service
    from app.modules.rpg.models import RpgPlaySessionModel
    from app.modules.rpg.schemas import TurnActionRequest

    repo: RpgRepository = isolated_rpg_db["repo"]
    ses, _ = _arc_create_session(repo)
    _arc_set_columns(ses.id, target_turns=None, turn_count=45)
    # Lượt 45 phải tồn tại để InvalidChoiceError không chặn: chơi bằng customText.
    monkeypatch.setattr("app.modules.rpg.application.service.generate_next_story_turn", _arc_fake_turn())
    result = asyncio.run(rpg_service.play_turn(ses.id, "arc-user", TurnActionRequest(customText="Tôi bước tiếp")))
    assert result["session"]["status"] == "ongoing" and result["session"]["targetTurns"] == 55
    with db_session() as db:
        assert db.get(RpgPlaySessionModel, ses.id).target_turns == 55


def test_forced_ending_turn_is_saved_and_session_closed(isolated_rpg_db, monkeypatch):
    from app.modules.rpg.application.service import rpg_service
    from app.modules.rpg.schemas import TurnActionRequest

    repo: RpgRepository = isolated_rpg_db["repo"]
    ses, _ = _arc_create_session(repo, target_turns=15)
    _arc_set_columns(ses.id, turn_count=15)
    monkeypatch.setattr("app.modules.rpg.application.service.generate_next_story_turn", _arc_fake_turn())
    result = asyncio.run(rpg_service.play_turn(ses.id, "arc-user", TurnActionRequest(customText="Tiếp tục")))
    assert result["session"]["status"] in ("victory", "bad_ending")
    assert result["turn"]["choices"] == []


def test_api_responses_never_contain_outline(isolated_rpg_db, monkeypatch):
    async def outline(template, target_turns):
        return _arc_outline("BÍ_MẬT_DÀN_Ý_API")

    monkeypatch.setattr("app.modules.rpg.application.service.generate_story_outline", outline)
    monkeypatch.setattr("app.modules.rpg.application.service.generate_next_story_turn", _arc_fake_turn())
    app.dependency_overrides[get_current_user] = lambda: AuthUser(user_id="arc-api", claims={"sub": "arc-api"})
    client = TestClient(app)

    r_start = client.post(
        "/api/v1/rpg/sessions",
        json={"mode": "template", "templateId": "tpl_kinh_di_tang_13", "storyLength": "short"},
    )
    assert r_start.status_code == 201
    assert r_start.json()["session"]["targetTurns"] == 15
    sid = r_start.json()["session"]["id"]
    r_get = client.get(f"/api/v1/rpg/sessions/{sid}")
    r_turn = client.post(f"/api/v1/rpg/sessions/{sid}/turn", json={"choiceIndex": 0})
    r_list = client.get("/api/v1/rpg/sessions")
    for r in (r_start, r_get, r_turn, r_list):
        assert r.status_code == 200 or r.status_code == 201
        assert "BÍ_MẬT_DÀN_Ý_API" not in r.text and "storyOutline" not in r.text


# ---------------------------------------------------------------------------
# Story arc: sửa sau review cuối
# ---------------------------------------------------------------------------


def test_story_arc_downgrade_keeps_existing_turns(isolated_rpg_db):
    from sqlalchemy import create_engine, text

    repo: RpgRepository = isolated_rpg_db["repo"]
    ses, _ = _arc_create_session(repo, target_turns=15, story_outline=_arc_outline())
    command.downgrade(isolated_rpg_db["alembic_cfg"], "h6c7d8e9f0a1")
    eng = create_engine(isolated_rpg_db["db_url"])
    try:
        with eng.connect() as conn:
            turns = conn.execute(
                text("SELECT COUNT(*) FROM rpg_story_turns WHERE session_id = :sid"), {"sid": ses.id}
            ).scalar_one()
            sessions = conn.execute(
                text("SELECT COUNT(*) FROM rpg_play_sessions WHERE id = :sid"), {"sid": ses.id}
            ).scalar_one()
    finally:
        eng.dispose()
    assert sessions == 1 and turns == 1
    command.upgrade(isolated_rpg_db["alembic_cfg"], "head")


def test_parallel_template_starts_cannot_exceed_session_quota(isolated_rpg_db, monkeypatch):
    from app.modules.rpg.application.service import QuotaExceededError, rpg_service
    from app.modules.rpg.schemas import StartTemplateRequest

    monkeypatch.setenv("RPG_DAILY_SESSION_LIMIT", "1")
    outline_calls: list[int] = []

    async def slow_outline(template, target_turns):
        outline_calls.append(target_turns)
        await asyncio.sleep(0.05)
        return None

    monkeypatch.setattr("app.modules.rpg.application.service.generate_story_outline", slow_outline)

    async def race():
        req = StartTemplateRequest(templateId="tpl_kinh_di_tang_13")
        return await asyncio.gather(
            *(rpg_service.start_from_template("race-owner", req) for _ in range(3)),
            return_exceptions=True,
        )

    results = asyncio.run(race())
    created = [r for r in results if not isinstance(r, BaseException)]
    rejected = [r for r in results if isinstance(r, QuotaExceededError)]
    assert len(created) == 1 and len(rejected) == 2
    assert len(outline_calls) == 1


def test_custom_opening_prompt_keeps_outline_out_of_memory(isolated_rpg_db, monkeypatch):
    from app.modules.rpg.infrastructure import ai_config

    _setup_both_providers(monkeypatch, ai_config)
    seen: dict = {}

    async def fake(cfg, **kw):
        seen["contents"] = kw["contents"]
        return {"openingScene": "Mở đầu đủ dài cho truyện thử.", "openingChoices": ["A", "B", "C"]}

    monkeypatch.setattr(gemini_engine, "_call_json", fake)
    asyncio.run(gemini_engine.generate_custom_story_opening(_custom_request(), 30))
    memory_rule = next(line for line in seen["contents"].splitlines() if line.startswith("5."))
    assert "storyOutline" in memory_rule
