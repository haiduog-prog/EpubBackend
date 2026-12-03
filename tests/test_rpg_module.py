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
    TurnOutput,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]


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
    assert repo.upsert_seed_templates() == 12


def test_seed_upsert_idempotent_preserves_read_count_and_36_unique_choices(isolated_rpg_db):
    repo: RpgRepository = isolated_rpg_db["repo"]
    stories = repo.list_templates()
    assert len(stories) == 12

    all_choices = {c for s in stories for c in s.openingChoices}
    assert len(all_choices) == 36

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
    )
    assert applied.next_stats[0].value == 0
    assert applied.next_stats[1].value == 100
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
    applied_win = apply_turn_state_update(healthy, [], [], early_win, next_turn_number=3, min_turns_for_victory=8)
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
    applied = apply_turn_state_update(session.stats, session.inventory, session.npcs, out, next_turn_number=2)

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
    assert len(stories_data) == 12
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

    # 5. Daily turn quota=1 blocks Turn 3 with 429
    monkeypatch.setenv("RPG_DAILY_TURN_LIMIT", "1")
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

    session, _ = rpg_service.start_from_template(
        "ds-owner", StartTemplateRequest(templateId="tpl_kinh_di_tang_13", readingStyle="medium")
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
    session, _ = rpg_service.start_from_template(
        "fb-owner", StartTemplateRequest(templateId="tpl_kinh_di_tang_13", readingStyle="medium")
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
