# RPG Story Arc Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Truyện RPG có độ dài do người chơi chọn (15/30/50 lượt), có dàn ý kín, server giao nhiệm vụ nhịp truyện theo hồi, và luôn kết trong ngân sách lượt.

**Architecture:**
- Một module thuần `app/modules/rpg/domain/story_arc.py` tính hồi, lượt mốc, chỉ thị đạo diễn và trạng thái được phép.
- Engine AI (`gemini_engine.py`) nhận chỉ thị và dàn ý vào prompt, và gửi schema JSON có `enum` `gameStatus` theo lượt.
- `rules.py` kiểm tra lại kết quả và tự chốt kết ở lượt dự phòng.
- Dàn ý lưu kín trong cột mới `rpg_play_sessions.story_outline`.

**Tech Stack:** Python 3.11+, FastAPI, Pydantic v2, SQLAlchemy 2.0, Alembic, google-genai / DeepSeek, React 19 + Vite + TypeScript.

**Spec:** `docs/superpowers/specs/2026-12-03-rpg-story-arc-design.md`. Đọc spec trước mỗi task; mục số (5.x) dưới đây trỏ vào spec.

## Global Constraints

- Độ dài: `{"short": 15, "medium": 30, "long": 50}`, mặc định `"medium"`. Chương mở đầu là lượt 1.
- Tỉ lệ hồi:
  - hồi 1: `turn/target ≤ 0.25`
  - hồi 2: `≤ 0.6`
  - hồi 3: `≤ 0.85`
  - còn lại là hồi 4
- Lượt mốc theo tỉ lệ:
  - `inciting` 0.25
  - `midpoint` 0.5
  - `dark_moment` 0.75
  - `climax` 0.9

  Làm tròn bằng `floor(x + 0.5)`.
- Độ dài lượt:
  - `medium`: 3 đoạn, 150–220 chữ
  - `brief`: 2 đoạn, 80–120 chữ
- Ký ức:
  - `medium`: 250–350 chữ
  - `brief`: 200–300 chữ
- Ngưỡng tự chốt kết: chỉ số sinh tử > 30% max thì `victory`, ngược lại `bad_ending`.
- Quota:
  - `RPG_DAILY_TURN_LIMIT` (mặc định 50) là giới hạn mềm, chặn mở truyện mới.
  - `RPG_DAILY_TURN_HARD_LIMIT` mặc định gấp đôi giới hạn mềm, chặn mọi lượt.
- Dàn ý truyện mẫu: ngân sách 20s, chỉ nhà cung cấp chính, không fallback. Timeout client khi mở truyện mẫu là 45000 ms.
- Phiên cũ: `effective_target = max(30, turn_count + 10)`.
- `storyOutline` không bao giờ xuất hiện trong response API, ký ức hay lựa chọn.
- Lời dẫn không nhắc tới "hồi", "lượt mốc", "dàn ý".
- Chạy test:
  - Tắt server local trước (`Get-Process python` / uvicorn), rồi chạy `pytest tests/test_rpg_module.py -q`. Fixture `isolated_rpg_db` dùng SQLite trong `tmp_path`.
  - Không chạm `storage/` hay `data/local_db.sqlite3` (AGENTS.md).
- `tests/test_module_boundaries.py` phải xanh.
- Commit kết thúc bằng dòng `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. **Phiên cũ đang `ongoing` với `turn_count` lớn (ví dụ 45):** chơi tiếp không bị ép kết ngay, đích lượt thành 55 và được ghi vào DB ở lượt đầu tiên chơi tiếp. Test ở Task 5.
2. **DeepSeek trả `victory` ở lượt 3 dù schema cấm:** server hạ về `ongoing` và bù đủ 3 lựa chọn. Test ở Task 3.
3. **`story_outline` trong DB là JSON hỏng hoặc thiếu beat:** session vẫn đọc được với `storyOutline=None`, lượt vẫn chạy. Test ở Task 2.
4. **AI sinh dàn ý cho truyện mẫu lỗi hoặc quá 20s:** mở truyện vẫn trả 201, có `targetTurns`, không có dàn ý. Test ở Task 5.
5. **Người chơi đã dùng 50 lượt rồi chơi tiếp truyện đang dở:** được phép; mở truyện mới thì nhận 429; tới 100 lượt thì cả hai đều 429. Test ở Task 5.

---

### Task 1: Module đạo diễn thuần `story_arc`

**Files:**
- Modify: `app/modules/rpg/schemas.py` (thêm `StoryLength`, `OutlineBeat`, `StoryOutline`, `STORY_OUTLINE_JSON_SCHEMA`)
- Create: `app/modules/rpg/domain/story_arc.py`
- Test: `tests/test_rpg_story_arc.py`

**Interfaces:**
- Produces, trong `schemas.py`:
  - `StoryLength = Literal["short", "medium", "long"]`
  - `BeatKey = Literal["inciting", "midpoint", "dark_moment", "climax"]`
  - `class OutlineBeat(BaseModel)`: `key: BeatKey`, `summary: str`
  - `class StoryOutline(BaseModel)`: `centralConflict: str`, `antagonist: str`, `beats: list[OutlineBeat]`, `victoryEnding: str`, `tragicEnding: str`, `plantedClues: list[str]`, cùng method `beat(key: str) -> OutlineBeat | None`
  - `STORY_OUTLINE_JSON_SCHEMA: dict[str, Any]`
- Produces, trong `story_arc.py`:
  - `STORY_LENGTH_TURNS: dict[str, int]`
  - `act_for(turn: int, target: int) -> int`
  - `beat_turns(target: int) -> dict[str, int]`
  - `allowed_statuses(turn: int, target: int) -> tuple[str, ...]`
  - `directive_for(turn: int, target: int, outline: StoryOutline | None) -> str`
  - `effective_target(target_turns: int | None, turn_count: int) -> int`

- [ ] **Step 1: Viết test thất bại** trong `tests/test_rpg_story_arc.py`:

```python
import pytest
from app.modules.rpg.domain.story_arc import (
    STORY_LENGTH_TURNS, act_for, allowed_statuses, beat_turns, directive_for, effective_target,
)
from app.modules.rpg.schemas import StoryOutline

def _outline():
    return StoryOutline(
        centralConflict="Xung đột X", antagonist="Kẻ Y",
        beats=[{"key": k, "summary": f"Mốc {k}"} for k in ("inciting", "midpoint", "dark_moment", "climax")],
        victoryEnding="Kết thắng Z", tragicEnding="Kết bi W", plantedClues=["Manh mối A"],
    )

def test_story_length_turns():
    assert STORY_LENGTH_TURNS == {"short": 15, "medium": 30, "long": 50}

@pytest.mark.parametrize("target,expected", [
    (15, {"inciting": 4, "midpoint": 8, "dark_moment": 11, "climax": 14}),
    (30, {"inciting": 8, "midpoint": 15, "dark_moment": 23, "climax": 27}),
    (50, {"inciting": 13, "midpoint": 25, "dark_moment": 38, "climax": 45}),
])
def test_beat_turns(target, expected):
    assert beat_turns(target) == expected

def test_beat_turns_strictly_increasing_below_target_for_legacy_targets():
    for target in range(30, 120):
        vals = list(beat_turns(target).values())
        assert vals == sorted(set(vals)) and vals[-1] < target

@pytest.mark.parametrize("turn,act", [(1, 1), (7, 1), (8, 2), (18, 2), (19, 3), (25, 3), (26, 4), (30, 4), (31, 4)])
def test_act_for_30(turn, act):
    assert act_for(turn, 30) == act

def test_allowed_statuses():
    assert allowed_statuses(5, 30) == ("ongoing", "bad_ending")
    assert allowed_statuses(26, 30) == ("ongoing", "bad_ending")
    assert allowed_statuses(27, 30) == ("ongoing", "victory", "bad_ending")
    assert allowed_statuses(30, 30) == ("victory", "bad_ending")
    assert allowed_statuses(31, 30) == ("victory", "bad_ending")

def test_directive_beat_uses_outline_summary_and_ending_is_mandatory():
    o = _outline()
    assert "Mốc midpoint" in directive_for(15, 30, o)
    assert "Mốc midpoint" not in directive_for(14, 30, o)
    final = directive_for(30, 30, o)
    assert "Kết thắng Z" in final and "Kết bi W" in final and "Xung đột X" in final
    assert directive_for(31, 30, o) == final
    assert directive_for(15, 30, None)  # chỉ thị chung, không rỗng
    assert directive_for(30, 30, None)

def test_effective_target():
    assert effective_target(15, 3) == 15
    assert effective_target(None, 5) == 30
    assert effective_target(None, 45) == 55

def test_story_outline_requires_all_four_beats_and_truncates():
    with pytest.raises(ValueError):
        StoryOutline(centralConflict="x", antagonist="y", beats=[{"key": "inciting", "summary": "a"}],
                     victoryEnding="v", tragicEnding="t", plantedClues=[])
    long = _outline().model_copy(update={}).model_dump()
    long["beats"][0]["summary"] = "a" * 1000
    long["plantedClues"] = ["c"] * 9
    o = StoryOutline(**long)
    assert len(o.beats[0].summary) <= 400 and len(o.plantedClues) <= 4
```

- [ ] **Step 2: Chạy test, phải thất bại**

Chạy: `pytest tests/test_rpg_story_arc.py -q`. Kết quả mong đợi: lỗi `ImportError` / `ModuleNotFoundError`.

- [ ] **Step 3: Viết `StoryOutline` và các kiểu liên quan trong `schemas.py`**
  - Validator `mode="before"` cắt ngắn chuỗi:
    - các trường văn bản và `summary`: 400 ký tự
    - mỗi `plantedClues`: 200 ký tự, tối đa 4 mục
  - Validator `mode="after"`: `beats` phải chứa đủ 4 `key`, mỗi key đúng một lần, rồi sắp theo thứ tự inciting → climax. Thiếu thì `ValueError`. `centralConflict` rỗng thì `ValueError`.
  - `STORY_OUTLINE_JSON_SCHEMA`: object với đúng 6 trường trên, tất cả `required`. `beats.items.key` dùng `enum` 4 giá trị.

- [ ] **Step 4: Viết `story_arc.py`**

`beat_turns` dùng `floor(target * f + 0.5)`, rồi ép mỗi mốc ≥ mốc trước + 1 và ≤ `target - 1`.

`directive_for` trả chỉ thị tiếng Việt (câu chữ do người làm tự viết, spec mục 8). Quy tắc chọn chỉ thị:
- `turn >= target`: chỉ thị kết bắt buộc. Nêu `centralConflict`, `victoryEnding` và `tragicEnding` nếu có dàn ý. Đòi `choices` rỗng và `gameStatus` là `victory` hoặc `bad_ending`.
- `turn == target - 1`: chuẩn bị kết, khép các tuyến phụ, không mở tuyến mới.
- `turn` trùng một lượt mốc: chỉ thị bắt buộc cho mốc đó. Kèm `summary` từ dàn ý nếu có; với `climax` thì kèm thêm `plantedClues`.
- Còn lại: chỉ thị theo hồi.
  - Hồi 1: dựng nhân vật và mối đe dọa, cài manh mối.
  - Hồi 2: phe đối địch chủ động ra tay, áp lực tăng.
  - Hồi 3: thất bại có giá, đồng minh lung lay.
  - Hồi 4: dồn về đối đầu.
- Mọi chỉ thị nhắc thêm: không được kết thắng trước lượt `beat_turns(target)["climax"]`.

- [ ] **Step 5: Chạy test, phải qua**

Chạy: `pytest tests/test_rpg_story_arc.py tests/test_module_boundaries.py -q`. Kết quả mong đợi: tất cả PASS.

- [ ] **Step 6: Commit**

`git add app/modules/rpg/schemas.py app/modules/rpg/domain/story_arc.py tests/test_rpg_story_arc.py && git commit -m "feat(rpg): add story arc director domain module"`

---

### Task 2: Migration, model, repository, DTO

**Files:**
- Create: `alembic/versions/i7d8e9f0a1b2_add_rpg_story_arc_columns.py`
- Modify:
  - `app/modules/rpg/models.py` (`RpgPlaySessionModel`)
  - `app/modules/rpg/schemas.py` (`PlaySessionPublicDTO`, `PlaySessionInternal`, `to_public_session`, `StartTemplateRequest`, `StartCustomRequest`)
  - `app/modules/rpg/infrastructure/repository.py` (`_map_session`, `create_session`, `append_turn_and_update_session`)
- Test: `tests/test_rpg_module.py`

**Interfaces:**
- Consumes: `StoryOutline`, `StoryLength` (Task 1); `act_for`, `effective_target` (Task 1).
- Produces:
  - `PlaySessionPublicDTO.targetTurns: int = 30`
  - `PlaySessionPublicDTO.act: int = 1`
  - `PlaySessionInternal.storyOutline: StoryOutline | None = None`
  - `StartTemplateRequest.storyLength: StoryLength = "medium"`, và tương tự cho `StartCustomRequest`
  - `RpgRepository.create_session(..., target_turns: int = 30, story_outline: StoryOutline | None = None)`
  - `RpgRepository.append_turn_and_update_session(..., target_turns: int)`: luôn ghi cột `target_turns`

- [ ] **Step 1: Viết test thất bại** (thêm vào `tests/test_rpg_module.py`):

```python
def test_story_arc_migration_down_and_up(isolated_rpg_db):
    cfg = isolated_rpg_db["alembic_cfg"]
    command.downgrade(cfg, "h6c7d8e9f0a1")
    command.upgrade(cfg, "head")
    # cột tồn tại lại sau upgrade
    from sqlalchemy import create_engine, inspect
    cols = {c["name"] for c in inspect(create_engine(isolated_rpg_db["db_url"])).get_columns("rpg_play_sessions")}
    assert {"target_turns", "story_outline"} <= cols

def test_session_dto_exposes_target_and_act_but_never_outline(isolated_rpg_db):
    repo = isolated_rpg_db["repo"]
    tpl = repo.get_template_by_id("tpl_kinh_di_tang_13")
    outline = StoryOutline(centralConflict="BÍ_MẬT_DÀN_Ý", antagonist="a",
        beats=[{"key": k, "summary": "s"} for k in ("inciting", "midpoint", "dark_moment", "climax")],
        victoryEnding="v", tragicEnding="t", plantedClues=[])
    ses, _ = repo.create_session(owner_id="u1", template_id=tpl.id, title=tpl.title, genre=tpl.genre,
        reading_style="medium", protagonist=tpl.protagonist, world_prompt=tpl.worldPrompt,
        stats=tpl.initialStats, inventory=tpl.initialInventory, npcs=tpl.initialNpcs, memory_summary="m",
        opening_chapter_title="C1", opening_scene=tpl.openingScene, opening_choices=tpl.openingChoices,
        target_turns=15, story_outline=outline)
    assert ses.storyOutline and ses.storyOutline.centralConflict == "BÍ_MẬT_DÀN_Ý"
    public = to_public_session(ses).model_dump_json()
    assert "BÍ_MẬT_DÀN_Ý" not in public and "storyOutline" not in public
    assert to_public_session(ses).targetTurns == 15 and to_public_session(ses).act == 1

def test_corrupt_outline_json_reads_as_none(isolated_rpg_db):
    # tạo session như trên, rồi UPDATE story_outline = '{"beats": 1}' bằng db_session(); get_session_by_id
    # → storyOutline is None, không raise
    ...

def test_legacy_null_target_turns_uses_effective_target(isolated_rpg_db):
    # tạo session, UPDATE target_turns = NULL, turn_count = 45 → get_session_by_id(...).targetTurns == 55
    ...
```

Để sửa trực tiếp cột trong DB, dùng `app.db.session.db_session()`. Hai test có `...` phải viết đầy đủ theo chú thích.

- [ ] **Step 2: Chạy test, phải thất bại**

Chạy: `pytest tests/test_rpg_module.py -q -k "story_arc_migration or target_and_act or corrupt_outline or legacy_null"`. Kết quả mong đợi: FAIL.

- [ ] **Step 3: Viết migration `i7d8e9f0a1b2`** với `down_revision = "h6c7d8e9f0a1"`.
  - `upgrade`: thêm `target_turns` (Integer, nullable) và `story_outline` (Text, nullable).
  - `downgrade`: xóa hai cột trong `op.batch_alter_table("rpg_play_sessions")` để chạy được trên SQLite.
  - Thêm hai cột tương ứng vào `RpgPlaySessionModel`.

- [ ] **Step 4: Sửa schemas và repository**
  - `_map_session`:
    - parse `story_outline` qua `_safe_json`, rồi `StoryOutline.model_validate`; nếu lỗi thì `None` (bắt `ValidationError`, `TypeError`)
    - `targetTurns = effective_target(row.target_turns, turn_count)`
    - `act = act_for(turn_count, targetTurns)`
  - `to_public_session`: loại thêm `storyOutline`.
  - `create_session`: ghi `story_outline` bằng `outline.model_dump_json()` hoặc `None`.

- [ ] **Step 5: Sửa test migration cũ**

`test_alembic_upgrade_and_downgrade_rpg_migration` vẫn downgrade về `g5b6c7d8e9f0`, xuyên qua cả hai migration. Giữ nguyên test, chỉ xác nhận nó qua.

- [ ] **Step 6: Chạy test, phải qua**

Chạy: `pytest tests/test_rpg_module.py -q`. Kết quả mong đợi: các test mới PASS, không test cũ nào hỏng.

- [ ] **Step 7: Commit**

`git commit -m "feat(rpg): store story length and hidden outline per session"`

---

### Task 3: Luật ép kết trong `apply_turn_state_update`

**Files:**
- Modify: `app/modules/rpg/domain/rules.py`
- Test: `tests/test_rpg_module.py` (sửa `test_rpg_rules_clamping_bad_ending_and_early_victory_block`, thêm test mới)

**Interfaces:**
- Consumes: `beat_turns` (Task 1).
- Produces:
  - `apply_turn_state_update(current_stats, current_inventory, current_npcs, output, *, next_turn_number: int, target_turns: int, previous_memory_summary: str = "") -> AppliedTurnState`
  - `AppliedTurnState.forced_ending: bool`
  - Xóa `get_min_turns_for_victory` và tham số `min_turns_for_victory`.

- [ ] **Step 1: Viết test thất bại**

```python
def _stats(v=80):
    return [StatItem(key="sinh_luc", label="Sinh Lực", value=v, max=100, isKey=True)]

def _out(status, choices=("A", "B", "C")):
    return TurnOutput(narrative="Đoạn truyện đủ dài để hợp lệ.", choices=list(choices), gameStatus=status)

def test_victory_blocked_before_climax_and_choices_refilled():
    r = apply_turn_state_update(_stats(), [], [], _out("victory", []), next_turn_number=26, target_turns=30)
    assert r.next_status == "ongoing" and len(r.normalized_choices) == 3

def test_victory_allowed_from_climax_turn():
    r = apply_turn_state_update(_stats(), [], [], _out("victory", []), next_turn_number=27, target_turns=30)
    assert r.next_status == "victory" and r.normalized_choices == []

def test_ongoing_at_target_is_spare_turn_not_forced():
    r = apply_turn_state_update(_stats(), [], [], _out("ongoing"), next_turn_number=30, target_turns=30)
    assert r.next_status == "ongoing" and not r.forced_ending and len(r.normalized_choices) == 3

@pytest.mark.parametrize("hp,expected", [(31, "victory"), (30, "bad_ending"), (5, "bad_ending")])
def test_ongoing_after_spare_turn_is_forced_by_key_stat(hp, expected):
    r = apply_turn_state_update(_stats(hp), [], [], _out("ongoing"), next_turn_number=31, target_turns=30)
    assert r.next_status == expected and r.forced_ending and r.normalized_choices == []

def test_early_bad_ending_still_allowed():
    r = apply_turn_state_update(_stats(), [], [], _out("bad_ending", []), next_turn_number=3, target_turns=30)
    assert r.next_status == "bad_ending"
```

Trong test cũ ở dòng 167, đổi `next_turn_number=3, min_turns_for_victory=8` thành `next_turn_number=3, target_turns=30`.

- [ ] **Step 2: Chạy test, phải thất bại**

Chạy: `pytest tests/test_rpg_module.py -q -k "victory or spare_turn or bad_ending"`. Kết quả mong đợi: FAIL do `TypeError` (tham số `target_turns` chưa có).

- [ ] **Step 3: Viết lại phần kiểm tra trạng thái**

Thứ tự kiểm tra:
1. Hạ `victory` về `ongoing` nếu `next_turn_number < climax`.
2. Chỉ số sinh tử ≤ 0 thì `bad_ending`.
3. Vẫn `ongoing` và `next_turn_number >= target_turns + 1` thì tự chốt theo ngưỡng 30% và đặt `forced_ending=True`.

Phần chuẩn hóa lựa chọn giữ nguyên.

- [ ] **Step 4: Chạy test, phải qua**

Chạy: `pytest tests/test_rpg_module.py -q`. Kết quả mong đợi: PASS. Các lời gọi `apply_turn_state_update` khác trong test và `service.py` sẽ hỏng do thiếu `target_turns`. Ở task này chỉ thêm `target_turns=session.targetTurns` vào lời gọi trong `service.py`; phần còn lại của service làm ở Task 5.

- [ ] **Step 5: Commit**

`git commit -m "feat(rpg): force story endings within the turn budget"`

---

### Task 4: Prompt, schema theo lượt, sinh dàn ý

**Files:**
- Modify:
  - `app/modules/rpg/schemas.py` (`build_turn_output_schema`, `CUSTOM_OPENING_JSON_SCHEMA`, `CustomOpeningOutput.storyOutline`)
  - `app/modules/rpg/infrastructure/gemini_engine.py`
- Test: `tests/test_rpg_module.py`

**Interfaces:**
- Consumes: `allowed_statuses`, `directive_for`, `act_for` (Task 1); `PlaySessionInternal.targetTurns` và `.storyOutline` (Task 2).
- Produces:
  - `build_turn_output_schema(allowed: tuple[str, ...]) -> dict[str, Any]`, trong `schemas.py`
  - `CustomOpeningOutput.storyOutline: StoryOutline | None = None`: validator `mode="before"` trả `None` khi dữ liệu sai
  - `generate_custom_story_opening(payload: StartCustomRequest, target_turns: int) -> CustomOpeningOutput`
  - `generate_story_outline(template: StoryTemplateInternal, target_turns: int) -> StoryOutline | None`
  - `OUTLINE_BUDGET_SEC = 20.0`

- [ ] **Step 1: Viết test thất bại**

```python
def test_turn_schema_enum_follows_turn(monkeypatch):
    captured = {}
    async def fake_call(cfg, **kw):
        captured["schema"] = kw["json_schema"]; captured["contents"] = kw["contents"]
        return {"narrative": "Đoạn truyện đủ dài.", "choices": [], "gameStatus": "victory"}
    monkeypatch.setattr(gemini_engine, "_call_json", fake_call)
    # cấu hình provider có key như các test fallback hiện có (dùng helper/monkeypatch sẵn có trong file)
    ses = _coherence_session().model_copy(update={"turnCount": 29, "targetTurns": 30})
    asyncio.run(gemini_engine.generate_next_story_turn(ses, [], "hành động"))
    assert captured["schema"]["properties"]["gameStatus"]["enum"] == ["victory", "bad_ending"]
    assert "NHIỆM VỤ ĐẠO DIỄN CHO LƯỢT 30/30" in captured["contents"]

def test_turn_input_includes_hidden_outline_block_only_when_present():
    ses = _coherence_session()
    assert "DÀN Ý KÍN" not in gemini_engine.build_turn_user_input(ses, [], "x")
    with_outline = ses.model_copy(update={"storyOutline": StoryOutline(centralConflict="CX", antagonist="A",
        beats=[{"key": k, "summary": "s"} for k in ("inciting", "midpoint", "dark_moment", "climax")],
        victoryEnding="v", tragicEnding="t", plantedClues=[])})
    assert "DÀN Ý KÍN" in gemini_engine.build_turn_user_input(with_outline, [], "x")

def test_system_instruction_pacing_rules_and_lengths():
    medium = gemini_engine.build_system_instruction(_coherence_session())
    assert "150–220 chữ" in medium and "khoảng 250–350 chữ" in medium
    assert "NHỊP TRUYỆN" in medium
    brief = gemini_engine.build_system_instruction(_coherence_session().model_copy(update={"readingStyle": "brief"}))
    assert "80–120 chữ" in brief and "khoảng 200–300 chữ" in brief

def test_custom_opening_invalid_outline_becomes_none():
    out = CustomOpeningOutput(openingScene="Mở đầu đủ dài cho truyện.", storyOutline={"beats": "sai"})
    assert out.storyOutline is None

def test_generate_story_outline_returns_none_on_error_and_does_not_fall_back(isolated_rpg_db, monkeypatch):
    calls = []
    async def boom(cfg, **kw):
        calls.append(cfg.provider); raise gemini_engine.AiProviderError("x")
    monkeypatch.setattr(gemini_engine, "_call_json", boom)
    # cấu hình cả hai provider có key (như test_gemini_failure_falls_back_to_deepseek_for_turn)
    tpl = isolated_rpg_db["repo"].get_template_by_id("tpl_kinh_di_tang_13")
    assert asyncio.run(gemini_engine.generate_story_outline(tpl, 30)) is None
    assert len(calls) == 1
```

Sửa `test_system_instruction_memory_length_depends_on_reading_style` theo số mới: `medium` thành "khoảng 250–350 chữ", `brief` giữ "khoảng 200–300 chữ".

- [ ] **Step 2: Chạy test, phải thất bại**

Chạy: `pytest tests/test_rpg_module.py -q -k "schema_enum or outline or pacing or memory_length"`. Kết quả mong đợi: FAIL.

- [ ] **Step 3: Sửa prompt theo spec 5.5**
  - `build_system_instruction`:
    - đổi độ dài lượt và độ dài ký ức theo Global Constraints
    - thêm nguyên tắc "NHỊP TRUYỆN" và luật không nhắc hồi/lượt/dàn ý
    - thay câu "Chỉ đặt gameStatus = victory khi … sau nhiều lượt kịch tính" bằng "chỉ kết khi khối NHIỆM VỤ ĐẠO DIỄN cho phép"
  - `build_turn_user_input` thêm hai khối:
    - "=== DÀN Ý KÍN (CHỈ AI BIẾT) ===": chỉ khi có dàn ý, kèm luật không chép vào ký ức hay lựa chọn
    - `=== NHIỆM VỤ ĐẠO DIỄN CHO LƯỢT {n}/{target} (hồi {act}) ===` với `n = turnCount + 1`
  - `generate_next_story_turn`: dùng `build_turn_output_schema(allowed_statuses(n, target))`. Nhớ `deepcopy` schema gốc để không sửa hằng chung.

- [ ] **Step 4: Thêm sinh dàn ý**
  - `generate_custom_story_opening` nhận `target_turns`. Prompt thêm yêu cầu 7: viết `storyOutline` khớp "Mục tiêu chính", nhịp theo `target_turns` lượt. `CUSTOM_OPENING_JSON_SCHEMA` thêm `storyOutline` (không đưa vào `required`).
  - `generate_story_outline`:
    - lấy `get_effective_ai_config()`; không có key thì trả `None`
    - gọi `asyncio.wait_for(_call_json(cfg, …, json_schema=STORY_OUTLINE_JSON_SCHEMA, temperature=0.9), OUTLINE_BUDGET_SEC)`
    - mọi `Exception` thì log warning và trả `None`
    - đầu vào gồm `worldPrompt`, nhân vật chính, `synopsis`, `openingScene` và `target_turns`

- [ ] **Step 5: Chạy test, phải qua**

Chạy: `pytest tests/test_rpg_module.py tests/test_rpg_story_arc.py -q`. Kết quả mong đợi: PASS.

- [ ] **Step 6: Commit**

`git commit -m "feat(rpg): direct pacing in prompts and generate hidden story outlines"`

---

### Task 5: Service, quota, API, cấu hình deploy

**Files:**
- Modify:
  - `app/modules/rpg/application/service.py`
  - `app/modules/rpg/api.py:157` (`await` `start_from_template`)
  - `docker-compose.vps.yml` (bỏ `RPG_MIN_TURNS_FOR_VICTORY`, thêm `RPG_DAILY_TURN_HARD_LIMIT: ${RPG_DAILY_TURN_HARD_LIMIT:-100}`)
- Test: `tests/test_rpg_module.py` (sửa `test_start_from_template_initial_memory_has_four_labels_in_order` và các test gọi `start_from_template` sang `asyncio.run`, kèm monkeypatch `generate_story_outline`)

**Interfaces:**
- Consumes: mọi thứ ở Task 1–4.
- Produces:
  - `RpgService.check_turn_quota(owner_id: str, *, starting_new_story: bool) -> None`
  - `async RpgService.start_from_template(owner_id, req) -> tuple[PlaySessionPublicDTO, StoryTurnDTO]`

- [ ] **Step 1: Viết test thất bại**

```python
def test_template_start_survives_outline_failure(isolated_rpg_db, monkeypatch):
    async def none_outline(tpl, target): return None
    monkeypatch.setattr(service_module, "generate_story_outline", none_outline)
    ses, _ = asyncio.run(rpg_service.start_from_template("u1",
        StartTemplateRequest(templateId="tpl_kinh_di_tang_13", storyLength="short")))
    assert ses.targetTurns == 15

def test_custom_start_stores_outline_and_target(isolated_rpg_db, monkeypatch):
    # fake generate_custom_story_opening trả CustomOpeningOutput có storyOutline; storyLength="long"
    # → repo.get_session_by_id(...).storyOutline is not None và .targetTurns == 50
    ...

def test_soft_quota_blocks_new_story_but_not_ongoing_turns(isolated_rpg_db, monkeypatch):
    monkeypatch.setenv("RPG_DAILY_TURN_LIMIT", "2")
    # monkeypatch repo.count_user_turns_since → 2
    # start_from_template → QuotaExceededError; play_turn trên phiên đã có (AI giả) → thành công
    ...

def test_hard_quota_blocks_all_turns(isolated_rpg_db, monkeypatch):
    monkeypatch.setenv("RPG_DAILY_TURN_LIMIT", "2")
    # count_user_turns_since → 4 (mặc định hard = 2×2) → play_turn raise QuotaExceededError
    ...

def test_legacy_session_target_is_persisted_on_next_turn(isolated_rpg_db, monkeypatch):
    # phiên có target_turns NULL, turn_count 45; play_turn với AI giả trả ongoing
    # → session.status == "ongoing"; đọc lại DB: cột target_turns == 55
    ...

def test_forced_ending_turn_is_saved_and_session_closed(isolated_rpg_db, monkeypatch):
    # phiên target 15, turn_count 15, AI giả trả ongoing → status kết thúc, turn.choices == []
    ...

def test_api_responses_never_contain_outline(isolated_rpg_db, monkeypatch):
    # đi qua TestClient: POST /api/v1/rpg/sessions (template, outline giả có chuỗi "BÍ_MẬT_DÀN_Ý"),
    # GET /sessions/{id}, POST /sessions/{id}/turn → "BÍ_MẬT_DÀN_Ý" not in response.text ở cả ba
    ...
```

Các test có `...` phải viết đầy đủ theo chú thích. Dùng cách giả AI và `TestClient` sẵn có trong `test_api_dto_strips_secrets_owner_isolation_quota_and_turn_flow`.

- [ ] **Step 2: Chạy test, phải thất bại**

Chạy: `pytest tests/test_rpg_module.py -q -k "outline_failure or stores_outline or quota or legacy_session_target or forced_ending or never_contain_outline"`. Kết quả mong đợi: FAIL.

- [ ] **Step 3: Viết service**
  - `check_turn_quota`:
    - `soft = _daily_limit("RPG_DAILY_TURN_LIMIT", 50)`
    - `hard`: đọc `RPG_DAILY_TURN_HARD_LIMIT`; không đặt thì `2 * soft`
    - `soft <= 0` thì không giới hạn
    - `starting_new_story` và `used >= soft`: thông báo "đã dùng hết {soft} lượt hôm nay; truyện đang dở vẫn chơi tiếp được trong Tủ truyện"
    - ngược lại, `used >= hard`: thông báo trần cứng
  - `start_from_template`: kiểm tra quota phiên, rồi quota lượt (`starting_new_story=True`); sau đó `await generate_story_outline(tpl, target)`, rồi `create_session(..., target_turns=target, story_outline=outline)`.
  - `start_custom_story`: dùng `starting_new_story=True`, truyền `target` vào `generate_custom_story_opening`, lưu `opening.storyOutline`.
  - `play_turn`:
    - kiểm tra quota với `starting_new_story=False`
    - truyền `target_turns=session.targetTurns` cho `apply_turn_state_update` và `append_turn_and_update_session`
    - nếu `applied.forced_ending`, ghi `logger.warning("RPG forced ending session=%s turn=%d", ...)`
  - `api.py:157`: thêm `await`.
  - `docker-compose.vps.yml`: đổi biến môi trường như ở mục Files.

- [ ] **Step 4: Chạy toàn bộ test RPG và ranh giới module**

Chạy: `pytest tests/test_rpg_module.py tests/test_rpg_story_arc.py tests/test_module_boundaries.py -q`. Kết quả mong đợi: PASS hết.

- [ ] **Step 5: Commit**

`git commit -m "feat(rpg): story length at start, soft/hard turn quota, outline on template start"`

---

### Task 6: Giao diện chọn độ dài và tiến độ

**Files:**
- Create: `web/rpg/src/components/StoryLengthPicker.tsx`
- Modify:
  - `web/rpg/src/lib/types.ts` (`StoryLength`; thêm `targetTurns: number`, `act: number` vào `PlaySessionDTO`)
  - `web/rpg/src/pages/CreatePage.tsx` (state `storyLength`, gửi trong body; giữ `timeoutMs: 90000`)
  - `web/rpg/src/components/StoryDetailSheet.tsx` (state `storyLength`, gửi trong body, `timeoutMs: 45000`; nút khi đang chờ hiện "Đang dựng cốt truyện…")
  - `web/rpg/src/components/reader/ReaderClient.tsx:250` ("Lượt {min(turnCount, targetTurns)}/{targetTurns}" và thanh tiến độ mảnh)
  - `web/rpg/src/pages/LibraryPage.tsx:206` ("Đang diễn ra · Lượt {min}/{target}")

**Interfaces:**
- Consumes: `targetTurns`, `act` từ API (Task 2); body nhận `storyLength` (Task 2).
- Produces: `StoryLengthPicker({ value: StoryLength; onChange: (v: StoryLength) => void; disabled?: boolean })` với nhãn "Ngắn · 15 lượt", "Vừa · 30 lượt", "Dài · 50 lượt". Kiểu nút giống nút chọn `readingStyle` sẵn có.

- [ ] **Step 1: Sửa kiểu dữ liệu và viết component**

Theo `.claude/rules/web-design.md`. Không thêm thư viện. Không hiện `act` ra giao diện.

- [ ] **Step 2: Gắn vào hai màn hình bắt đầu truyện, màn đọc và Tủ truyện**

- [ ] **Step 3: Build**

Chạy: `cd web/rpg; npm run build`. Kết quả mong đợi: `tsc -b` không lỗi và Vite build xong. Output vào `app/static/rpg/`, thư mục này đã nằm trong `.gitignore`, không commit.

- [ ] **Step 4: Kiểm tra bằng mắt**

Chạy `.\start_local.ps1`, mở `/rpg`, kiểm tra:
- bắt đầu một truyện mẫu với độ dài Ngắn
- màn đọc hiện "Lượt 1/15"
- Tủ truyện hiện "1/15"

Chụp màn hình. Tắt server sau khi xong.

- [ ] **Step 5: Commit**

`git commit -m "feat(rpg-web): pick story length and show turn progress"`

---

### Task 7: Kiểm tra cuối và review

- [ ] **Step 1: Tắt server, chạy toàn bộ test trên bản sao sạch**

Chạy `git archive HEAD` vào thư mục tạm, đặt `DATABASE_URL` riêng, rồi `pytest -q`. Kết quả mong đợi: không có lỗi mới. Năm lỗi có sẵn trong `tests/test_book_bible_review_regressions.py` không tính.

- [ ] **Step 2: Gọi subagent `reviewer` review toàn nhánh**

Bắt buộc vì có migration. Sửa các lỗi thật mà reviewer chỉ ra.

- [ ] **Step 3: Cập nhật graph**

Chạy `graphify update .`.

- [ ] **Step 4: Commit các sửa sau review** (nếu có).
