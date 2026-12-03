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
    command.downgrade(cfg, "f4a5b6c7d8e9")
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
