from __future__ import annotations

import copy
import logging
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

GenreId = Literal[
    "kinh_di",
    "tu_tien",
    "ngon_tinh",
    "cung_dau",
    "tham_tu",
    "vien_tuong",
    "hau_tan_the",
    "tu_do",
]
ReadingStyle = Literal["medium", "brief"]
GameStatus = Literal["ongoing", "victory", "bad_ending"]
AiStatusMode = Literal["gemini", "deepseek", "unconfigured"]
AiProvider = Literal["gemini", "deepseek"]
StoryLength = Literal["short", "medium", "long"]
BeatKey = Literal["inciting", "midpoint", "dark_moment", "climax"]
BEAT_KEYS: tuple[str, ...] = ("inciting", "midpoint", "dark_moment", "climax")
OUTLINE_TEXT_MAX = 400
OUTLINE_CLUE_MAX = 200
OUTLINE_HIDDEN_FACT_MAX = 400
OUTLINE_CLUES_LIMIT = 5
OUTLINE_HIDDEN_FACTS_LIMIT = 6

logger = logging.getLogger(__name__)

# Tên mốc mà model hay viết lệch (nhất là DeepSeek, vốn không bị ép theo schema).
_BEAT_KEY_ALIASES: dict[str, str] = {
    "inciting": "inciting",
    "incitingincident": "inciting",
    "inciting_incident": "inciting",
    "midpoint": "midpoint",
    "mid_point": "midpoint",
    "darkmoment": "dark_moment",
    "dark_moment": "dark_moment",
    "dark": "dark_moment",
    "climax": "climax",
}


def _normalize_beat_key(value: Any) -> Any:
    if not isinstance(value, str):
        return value
    cleaned = re.sub(r"[\s\-]+", "_", value.strip().lower())
    return _BEAT_KEY_ALIASES.get(cleaned, _BEAT_KEY_ALIASES.get(cleaned.replace("_", ""), cleaned))


def _normalize_beats(value: Any) -> Any:
    """Nhận các dạng mốc lệch hay gặp: object theo tên mốc, danh sách chuỗi đúng thứ tự, khóa viết lệch."""
    if isinstance(value, dict):
        return [{"key": _normalize_beat_key(k), "summary": v} for k, v in value.items()]
    if isinstance(value, list):
        if len(value) == len(BEAT_KEYS) and all(isinstance(x, str) for x in value):
            return [{"key": k, "summary": x} for k, x in zip(BEAT_KEYS, value)]
        return [
            {**x, "key": _normalize_beat_key(x.get("key"))} if isinstance(x, dict) else x
            for x in value
        ]
    return value


def _cut_text(value: Any, limit: int) -> str:
    """Cắt chuỗi về tối đa `limit` ký tự, cắt ở ranh giới từ và thêm "…" để không cụt giữa chữ."""
    if not isinstance(value, str):
        return ""
    text = value.strip()
    if len(text) <= limit:
        return text
    head = text[: limit - 1]
    space = head.rfind(" ")
    if space >= limit // 2:
        head = head[:space]
    return head.rstrip(" ,;:-–") + "…"


def outline_error_summary(exc: Exception, raw: Any) -> str:
    """Tóm tắt lý do bỏ dàn ý để ghi log, không kèm nội dung truyện."""
    shape = type(raw).__name__
    if isinstance(raw, dict):
        beats = raw.get("beats")
        shape += f" keys={sorted(raw)} beats={type(beats).__name__}"
        if isinstance(beats, list):
            shape += f"[{len(beats)}]"
    return f"{type(exc).__name__}: {str(exc).splitlines()[0][:200]} ({shape})"


_SENTENCE_GAP = re.compile(r"(?<=[.!?…])\s+")


def _split_sentences(text: str) -> list[str]:
    """Điểm ngắt câu an toàn: sau . ! ? … (không ngay sau dấu đóng ngoặc kép), ngoài lời thoại đang mở,
    câu sau mở bằng chữ hoa hoặc ngoặc kép."""
    sentences: list[str] = []
    start = 0
    for gap in _SENTENCE_GAP.finditer(text):
        before = text[: gap.start()]
        inside_quote = before.count("“") > before.count("”") or before.count('"') % 2 == 1
        nxt = text[gap.end() : gap.end() + 1]
        if not inside_quote and nxt and (nxt.isupper() or nxt in "“\""):
            sentences.append(text[start : gap.start()])
            start = gap.end()
    sentences.append(text[start:])
    return [x for x in sentences if x.strip()]


OPENING_PARAGRAPHS = 3
_MIN_SPLIT_LENGTH = 300


def split_into_paragraphs(text: str, parts: int = OPENING_PARAGRAPHS) -> str:
    """Đoạn dài viết liền một khối thì chia thành `parts` đoạn theo ranh giới câu; đã có xuống dòng thì giữ nguyên."""
    if "\n" in text or len(text) < _MIN_SPLIT_LENGTH:
        return text
    sentences = _split_sentences(text)
    if len(sentences) < parts:
        return text
    target = len(text) / parts
    paragraphs: list[list[str]] = [[]]
    size = 0
    for index, sentence in enumerate(sentences):
        remaining = len(sentences) - index
        need_new = len(paragraphs) < parts and paragraphs[-1] and (
            size >= target * len(paragraphs) or remaining <= parts - len(paragraphs)
        )
        if need_new:
            paragraphs.append([])
        paragraphs[-1].append(sentence)
        size += len(sentence) + 1
    return "\n\n".join(" ".join(p) for p in paragraphs)


class OutlineBeat(BaseModel):
    model_config = ConfigDict(extra="ignore")
    key: BeatKey
    summary: str = ""

    @field_validator("summary", mode="before")
    @classmethod
    def cut_summary(cls, v: Any) -> str:
        return _cut_text(v, OUTLINE_TEXT_MAX)


CASE_TEXT_MAX = 300
CASE_WORLD_MAX = 4000
CASE_SUSPECTS_LIMIT = 6
CASE_CLUES_LIMIT = 5


def _cut_text_list(value: Any, limit: int, count: int) -> list[str]:
    if not isinstance(value, list):
        return []
    items = [_cut_text(x, limit) for x in value]
    return [x for x in items if x][:count]


class CaseSuspect(BaseModel):
    """Một nghi phạm trong hồ sơ vụ án, kể cả hung thủ (không có trường nào đánh dấu ai là hung thủ)."""

    model_config = ConfigDict(extra="ignore")
    name: str = ""
    role: str = ""
    motive: str = ""
    cover: str = ""
    alibi: str = ""
    misleadingClue: str = ""
    clearedBy: str = ""

    @field_validator("name", "role", "motive", "cover", "alibi", "misleadingClue", "clearedBy", mode="before")
    @classmethod
    def cut_fields(cls, v: Any) -> str:
        return _cut_text(v, CASE_TEXT_MAX)


class CaseClue(BaseModel):
    model_config = ConfigDict(extra="ignore")
    clue: str = ""
    location: str = ""
    matches: list[str] = Field(default_factory=list)
    decisiveDetail: str = ""

    @field_validator("clue", "location", "decisiveDetail", mode="before")
    @classmethod
    def cut_fields(cls, v: Any) -> str:
        return _cut_text(v, CASE_TEXT_MAX)

    @field_validator("matches", mode="before")
    @classmethod
    def cut_matches(cls, v: Any) -> list[str]:
        return _cut_text_list(v, 80, CASE_SUSPECTS_LIMIT)


class CaseFile(BaseModel):
    """Hồ sơ vụ án có cấu trúc cho thể loại phá án.

    Code kiểm tra hồ sơ trước khi lưu (`domain.case_file.case_file_errors`) và chỉ đưa cho AI kể truyện
    phần được phép theo từng chặng: trước khoảnh khắc đen tối, AI không biết ai là hung thủ.
    Mọi trường đều có giá trị mặc định để hồ sơ đã lưu luôn đọc lại được.
    """

    model_config = ConfigDict(extra="ignore")
    culprit: str = ""
    method: str = ""
    truth: str = ""
    suspects: list[CaseSuspect] = Field(default_factory=list)
    clues: list[CaseClue] = Field(default_factory=list)
    worldEarly: str = ""

    @field_validator("culprit", mode="before")
    @classmethod
    def cut_culprit(cls, v: Any) -> str:
        return _cut_text(v, 80)

    @field_validator("method", "truth", mode="before")
    @classmethod
    def cut_long_fields(cls, v: Any) -> str:
        return _cut_text(v, OUTLINE_HIDDEN_FACT_MAX)

    @field_validator("worldEarly", mode="before")
    @classmethod
    def cut_world(cls, v: Any) -> str:
        return _cut_text(v, CASE_WORLD_MAX)

    @field_validator("suspects", mode="before")
    @classmethod
    def limit_suspects(cls, v: Any) -> Any:
        return v[:CASE_SUSPECTS_LIMIT] if isinstance(v, list) else []

    @field_validator("clues", mode="before")
    @classmethod
    def limit_clues(cls, v: Any) -> Any:
        return v[:CASE_CLUES_LIMIT] if isinstance(v, list) else []


_CASE_TEXT = {"type": "string"}
CASE_FILE_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "culprit": {"type": "string", "description": "Tên hung thủ, viết đúng như trong suspects."},
        "method": {"type": "string", "description": "Thủ pháp gây án, không nêu tên người."},
        "truth": {"type": "string", "description": "Động cơ thật và dòng thời gian thật của vụ án."},
        "suspects": {
            "type": "array",
            "description": "3–5 nghi phạm, gồm cả hung thủ.",
            "items": {
                "type": "object",
                "properties": {
                    "name": _CASE_TEXT,
                    "role": _CASE_TEXT,
                    "motive": _CASE_TEXT,
                    "cover": _CASE_TEXT,
                    "alibi": _CASE_TEXT,
                    "misleadingClue": _CASE_TEXT,
                    "clearedBy": _CASE_TEXT,
                },
                "required": ["name", "role", "motive", "cover", "alibi", "misleadingClue", "clearedBy"],
            },
        },
        "clues": {
            "type": "array",
            "description": "3–4 manh mối thật dẫn tới hung thủ.",
            "items": {
                "type": "object",
                "properties": {
                    "clue": _CASE_TEXT,
                    "location": _CASE_TEXT,
                    "matches": {"type": "array", "items": {"type": "string"}},
                    "decisiveDetail": _CASE_TEXT,
                },
                "required": ["clue", "location", "matches", "decisiveDetail"],
            },
        },
        "worldEarly": {"type": "string", "description": "Luật thế giới viết lại, không lộ hung thủ."},
    },
    "required": ["culprit", "method", "truth", "suspects", "clues", "worldEarly"],
}


class StoryOutline(BaseModel):
    """Dàn ý kín của một truyện: chỉ AI điều phối thấy, không bao giờ trả về cho người chơi."""

    model_config = ConfigDict(extra="ignore")
    centralConflict: str
    antagonist: str = ""
    beats: list[OutlineBeat]
    victoryEnding: str = ""
    tragicEnding: str = ""
    plantedClues: list[str] = Field(default_factory=list)
    hiddenFacts: list[str] = Field(default_factory=list)
    # Chỉ code gắn vào sau khi hồ sơ qua kiểm tra; dàn ý do AI trả về luôn bị bỏ trường này.
    caseFile: CaseFile | None = None

    @field_validator("beats", mode="before")
    @classmethod
    def normalize_beats(cls, v: Any) -> Any:
        return _normalize_beats(v)

    @field_validator("centralConflict", "antagonist", "victoryEnding", "tragicEnding", mode="before")
    @classmethod
    def cut_text_fields(cls, v: Any) -> str:
        return _cut_text(v, OUTLINE_TEXT_MAX)

    @field_validator("plantedClues", mode="before")
    @classmethod
    def cut_clues(cls, v: Any) -> list[str]:
        if not isinstance(v, list):
            return []
        clues = [_cut_text(x, OUTLINE_CLUE_MAX) for x in v]
        return [c for c in clues if c][:OUTLINE_CLUES_LIMIT]

    @field_validator("hiddenFacts", mode="before")
    @classmethod
    def cut_hidden_facts(cls, v: Any) -> list[str]:
        if not isinstance(v, list):
            return []
        facts = [_cut_text(x, OUTLINE_HIDDEN_FACT_MAX) for x in v]
        return [f for f in facts if f][:OUTLINE_HIDDEN_FACTS_LIMIT]

    @model_validator(mode="after")
    def check_complete(self) -> "StoryOutline":
        if not self.centralConflict:
            raise ValueError("Dàn ý thiếu xung đột chính.")
        keys = [b.key for b in self.beats]
        if sorted(keys) != sorted(BEAT_KEYS):
            raise ValueError("Dàn ý phải có đủ 4 mốc, mỗi mốc đúng một lần.")
        self.beats = sorted(self.beats, key=lambda b: BEAT_KEYS.index(b.key))
        return self

    def beat(self, key: str) -> OutlineBeat | None:
        return next((b for b in self.beats if b.key == key), None)


STORY_OUTLINE_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "centralConflict": {"type": "string", "description": "Xung đột chính của cả truyện, 1–2 câu."},
        "antagonist": {"type": "string", "description": "Phe/nhân vật đối địch và động cơ của họ."},
        "beats": {
            "type": "array",
            "description": "Đúng 4 mốc theo thứ tự: inciting, midpoint, dark_moment, climax.",
            "items": {
                "type": "object",
                "properties": {
                    "key": {"type": "string", "enum": list(BEAT_KEYS)},
                    "summary": {"type": "string"},
                },
                "required": ["key", "summary"],
            },
        },
        "victoryEnding": {"type": "string", "description": "Kết thắng trông như thế nào."},
        "tragicEnding": {"type": "string", "description": "Kết bi kịch trông như thế nào."},
        "plantedClues": {
            "type": "array",
            "items": {"type": "string"},
            "description": "2–5 chi tiết cài cắm sớm để trả ở cao trào.",
        },
        "hiddenFacts": {
            "type": "array",
            "items": {"type": "string"},
            "description": "0–6 sự thật phụ chỉ AI biết: nghi phạm giả (động cơ, điều đang che giấu, manh mối gây nhiễu) hoặc chi tiết ẩn khác. Không phải manh mối để trả ở cao trào.",
        },
    },
    "required": ["centralConflict", "antagonist", "beats", "victoryEnding", "tragicEnding", "plantedClues"],
}


def _clamp_int(value: Any, lo: int, hi: int, default: int = 0) -> int:
    try:
        n = int(round(float(value)))
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, n))


class StatItem(BaseModel):
    key: str
    label: str
    value: int
    max: int = 100
    isKey: bool = False


class ProtagonistProfile(BaseModel):
    name: str = Field(..., min_length=1, max_length=60)
    role: str = Field(..., min_length=2, max_length=120)
    personality: str = Field(..., min_length=2, max_length=160)
    flaw: str = Field(..., min_length=2, max_length=160)


class NpcRelation(BaseModel):
    name: str
    role: str
    affinity: int = 0
    statusNote: str = ""

    @field_validator("affinity", mode="before")
    @classmethod
    def clamp_affinity(cls, v: Any) -> int:
        return _clamp_int(v, -100, 100, 0)


class CoverStyle(BaseModel):
    gradientFrom: str
    gradientVia: str
    gradientTo: str
    accent: str
    motif: str
    badge: str
    imageUrl: str | None = None


class StatDelta(BaseModel):
    key: str
    label: str | None = None
    delta: int
    reason: str = ""
    previousValue: int | None = None
    newValue: int | None = None


class NpcDelta(BaseModel):
    name: str
    role: str = "Nhân vật phụ"
    affinityDelta: int = 0
    statusNote: str = ""


class StateDiff(BaseModel):
    statDeltas: list[StatDelta] = Field(default_factory=list)
    inventoryAdd: list[str] = Field(default_factory=list)
    inventoryRemove: list[str] = Field(default_factory=list)
    npcUpdates: list[NpcDelta] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Client-facing DTOs (NEVER expose world_prompt or owner_id)
# ---------------------------------------------------------------------------


class StoryTemplatePublicDTO(BaseModel):
    id: str
    slug: str
    title: str
    genre: GenreId
    tagline: str
    synopsis: str
    coverStyle: CoverStyle
    protagonist: ProtagonistProfile
    initialStats: list[StatItem]
    initialInventory: list[str]
    initialNpcs: list[NpcRelation] = Field(default_factory=list)
    openingScene: str
    openingChoices: list[str]
    readCount: int
    isCustom: bool
    createdAt: int


class PlaySessionPublicDTO(BaseModel):
    id: str
    templateId: str | None
    title: str
    genre: GenreId
    readingStyle: ReadingStyle
    protagonist: ProtagonistProfile
    stats: list[StatItem]
    inventory: list[str]
    npcs: list[NpcRelation]
    memorySummary: str
    status: GameStatus
    turnCount: int
    updatedAt: int
    targetTurns: int = 30
    act: int = 1


class StoryTurnDTO(BaseModel):
    id: str
    sessionId: str
    turnNumber: int
    chapterTitle: str | None = None
    userAction: str | None = None
    narrative: str
    choices: list[str]
    stateDiff: StateDiff | None = None
    createdAt: int


# Internal backend-only models (carry world_prompt & owner_id)
class StoryTemplateInternal(StoryTemplatePublicDTO):
    worldPrompt: str


class PlaySessionInternal(PlaySessionPublicDTO):
    ownerId: str
    worldPrompt: str
    storyOutline: StoryOutline | None = None


def to_public_template(tpl: StoryTemplateInternal) -> StoryTemplatePublicDTO:
    data = tpl.model_dump(exclude={"worldPrompt"})
    return StoryTemplatePublicDTO(**data)


def to_public_session(ses: PlaySessionInternal) -> PlaySessionPublicDTO:
    data = ses.model_dump(exclude={"ownerId", "worldPrompt", "storyOutline"})
    return PlaySessionPublicDTO(**data)


# ---------------------------------------------------------------------------
# Request schemas
# ---------------------------------------------------------------------------


class StartTemplateRequest(BaseModel):
    mode: Literal["template"] = "template"
    templateId: str = Field(..., min_length=1, max_length=64)
    readingStyle: ReadingStyle = "medium"
    storyLength: StoryLength = "medium"


class StartCustomRequest(BaseModel):
    mode: Literal["custom"] = "custom"
    title: str = Field(..., min_length=2, max_length=100)
    genre: GenreId
    readingStyle: ReadingStyle = "medium"
    storyLength: StoryLength = "medium"
    protagonist: ProtagonistProfile
    worldSetting: str = Field(..., min_length=10, max_length=800)
    goal: str = Field(..., min_length=5, max_length=400)
    bonusStats: dict[str, int] | None = None

    @field_validator("title", "worldSetting", "goal", mode="before")
    @classmethod
    def strip_text(cls, v: Any) -> Any:
        return v.strip() if isinstance(v, str) else v


class TurnActionRequest(BaseModel):
    choiceIndex: int | None = Field(default=None, ge=0, le=2)
    customText: str | None = Field(default=None, max_length=500)

    @field_validator("customText", mode="before")
    @classmethod
    def strip_custom(cls, v: Any) -> Any:
        return v.strip() if isinstance(v, str) else v

    @model_validator(mode="after")
    def require_choice_or_text(self) -> "TurnActionRequest":
        if self.choiceIndex is None and not (self.customText and len(self.customText) > 0):
            raise ValueError("Vui lòng chọn 1 gợi ý hoặc nhập hành động của bạn.")
        return self


class UpdateStyleRequest(BaseModel):
    readingStyle: ReadingStyle


class AiSettingsRequest(BaseModel):
    action: Literal["save", "list_models", "set_active"] = "save"
    apiKey: str | None = Field(default=None, max_length=256)
    model: str | None = Field(default=None, min_length=2, max_length=120)
    verify: bool = False
    provider: AiProvider | None = None
    makeActive: bool = False

    @field_validator("apiKey", "model", mode="before")
    @classmethod
    def strip_opt(cls, v: Any) -> Any:
        if isinstance(v, str):
            trimmed = v.strip()
            return trimmed if trimmed else None
        return v


# ---------------------------------------------------------------------------
# Forgiving Gemini Output Schemas (never reject minor extra/missing items)
# ---------------------------------------------------------------------------


class RawStatDelta(BaseModel):
    model_config = ConfigDict(extra="ignore")
    key: str = ""
    delta: int = 0
    reason: str = ""

    @field_validator("delta", mode="before")
    @classmethod
    def coerce_delta(cls, v: Any) -> int:
        return _clamp_int(v, -100, 100, 0)


class RawNpcUpdate(BaseModel):
    model_config = ConfigDict(extra="ignore")
    name: str = ""
    role: str = "Nhân vật phụ"
    affinityDelta: int = 0
    statusNote: str = ""

    @field_validator("affinityDelta", mode="before")
    @classmethod
    def coerce_aff(cls, v: Any) -> int:
        return _clamp_int(v, -100, 100, 0)


class RawMemoryUpdate(BaseModel):
    """Phần ký ức MỚI của một lượt; code tự ghép vào ký ức cũ (xem `merge_memory`)."""

    model_config = ConfigDict(extra="ignore")
    storyTime: str = ""
    newGoals: list[str] = Field(default_factory=list)
    completedGoals: list[str] = Field(default_factory=list)
    newClues: list[str] = Field(default_factory=list)
    event: str = ""

    @field_validator("storyTime", "event", mode="before")
    @classmethod
    def coerce_text(cls, v: Any) -> str:
        return _cut_text(v, 300)

    @field_validator("newGoals", "completedGoals", "newClues", mode="before")
    @classmethod
    def coerce_items(cls, v: Any) -> list[str]:
        if not isinstance(v, list):
            return []
        items = [_cut_text(x.replace(";", ","), 300) for x in v if isinstance(x, str)]
        return [x for x in items if x][:5]

    def has_content(self) -> bool:
        return bool(self.storyTime or self.newGoals or self.completedGoals or self.newClues or self.event)


class TurnOutput(BaseModel):
    model_config = ConfigDict(extra="ignore")
    chapterTitle: str = ""
    narrative: str = Field(..., min_length=10)
    choices: list[str] = Field(default_factory=list)
    statDeltas: list[RawStatDelta] = Field(default_factory=list)
    inventoryAdd: list[str] = Field(default_factory=list)
    inventoryRemove: list[str] = Field(default_factory=list)
    npcUpdates: list[RawNpcUpdate] = Field(default_factory=list)
    # Trường cũ (AI viết lại cả ký ức): chỉ dùng khi chưa có ký ức trước đó, không bao giờ ghi đè.
    updatedMemorySummary: str = ""
    memoryUpdate: RawMemoryUpdate = Field(default_factory=RawMemoryUpdate)
    gameStatus: GameStatus = "ongoing"

    @field_validator("memoryUpdate", mode="before")
    @classmethod
    def coerce_memory_update(cls, v: Any) -> Any:
        return v if isinstance(v, (dict, RawMemoryUpdate)) else {}

    @field_validator("narrative", mode="before")
    @classmethod
    def clean_narrative(cls, v: Any) -> str:
        if not isinstance(v, str) or not v.strip():
            raise ValueError("AI không trả về nội dung truyện hợp lệ.")
        return v.strip()

    @field_validator("chapterTitle", "updatedMemorySummary", mode="before")
    @classmethod
    def coerce_str(cls, v: Any) -> str:
        return v.strip() if isinstance(v, str) else ""

    @field_validator("choices", "inventoryAdd", "inventoryRemove", mode="before")
    @classmethod
    def coerce_str_list(cls, v: Any) -> list[str]:
        if not isinstance(v, list):
            return []
        return [str(x).strip() for x in v if isinstance(x, str) and x.strip()]

    @field_validator("gameStatus", mode="before")
    @classmethod
    def coerce_status(cls, v: Any) -> str:
        if v in ("ongoing", "victory", "bad_ending"):
            return v
        return "ongoing"


class CustomOpeningOutput(BaseModel):
    model_config = ConfigDict(extra="ignore")
    chapterTitle: str = "Chương 1: Khởi Đầu Định Mệnh"
    openingScene: str = Field(..., min_length=20)
    openingChoices: list[str] = Field(default_factory=list)
    starterNpcs: list[NpcRelation] = Field(default_factory=list)
    worldSecretsPrompt: str = ""
    initialMemorySummary: str = ""
    storyOutline: StoryOutline | None = None

    @field_validator("storyOutline", mode="before")
    @classmethod
    def drop_invalid_outline(cls, v: Any) -> Any:
        """Dàn ý không bắt buộc: sai cấu trúc thì bỏ, chương mở đầu vẫn hợp lệ."""
        if v is None or isinstance(v, StoryOutline):
            return v
        if isinstance(v, dict):
            v = {k: x for k, x in v.items() if k != "caseFile"}
        try:
            return StoryOutline.model_validate(v)
        except (ValueError, TypeError) as exc:
            logger.warning("RPG opening outline dropped: %s", outline_error_summary(exc, v))
            return None

    @field_validator("openingScene", mode="before")
    @classmethod
    def clean_opening(cls, v: Any) -> str:
        if not isinstance(v, str) or not v.strip():
            raise ValueError("AI không tạo được đoạn mở đầu hợp lệ.")
        return split_into_paragraphs(v.strip())

    @field_validator("openingChoices", mode="before")
    @classmethod
    def normalize_opening_choices(cls, v: Any) -> list[str]:
        raw = [str(x).strip() for x in v if isinstance(x, str) and x.strip()] if isinstance(v, list) else []
        fallbacks = [
            "Quan sát kỹ xung quanh và tìm manh mối trước khi hành động",
            "Chủ động bước lên đối mặt trực tiếp với tình huống trước mắt",
            "Kiểm tra vật phẩm tùy thân để tìm cách ứng biến khôn khéo hơn",
        ]
        result = raw[:3]
        for fb in fallbacks:
            if len(result) >= 3:
                break
            result.append(fb)
        return result


# JSON Schemas sent to Gemini Structured Output
TURN_OUTPUT_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "chapterTitle": {
            "type": "string",
            "description": "Tên chương mới nếu chuyển cảnh lớn, hoặc chuỗi rỗng nếu vẫn trong cảnh hiện tại.",
        },
        "narrative": {
            "type": "string",
            "description": "Đoạn truyện 100% tiếng Việt thuần (tuyệt đối không lẫn chữ Hán hay tiếng Anh), ngôi thứ hai ('Bạn'), chia 2-4 đoạn bằng \\n\\n, kết thúc trọn vẹn không cắt cụt câu, lời thoại đặt trong dấu ngoặc kép “...”.",
        },
        "choices": {
            "type": "array",
            "items": {"type": "string"},
            "description": "Đúng 3 lựa chọn hành động/lời thoại tiếp theo gắn sát tình huống vừa xảy ra (không mở đầu bằng nhãn 'Cẩn trọng...', 'Táo bạo...', 'Khéo léo...'; không gợi ý vật phẩm không còn trong túi đồ).",
        },
        "statDeltas": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "key": {"type": "string"},
                    "delta": {"type": "integer"},
                    "reason": {"type": "string"},
                },
                "required": ["key", "delta", "reason"],
            },
        },
        "inventoryAdd": {"type": "array", "items": {"type": "string"}},
        "inventoryRemove": {"type": "array", "items": {"type": "string"}},
        "npcUpdates": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "role": {"type": "string"},
                    "affinityDelta": {"type": "integer"},
                    "statusNote": {"type": "string"},
                },
                "required": ["name", "role", "affinityDelta", "statusNote"],
            },
        },
        "memoryUpdate": {
            "type": "object",
            "description": "Chỉ phần ký ức MỚI của lượt này; hệ thống tự ghép vào ký ức cũ, không viết lại ký ức.",
            "properties": {
                "storyTime": {
                    "type": "string",
                    "description": "Giờ trong truyện sau lượt này nếu thời gian đã trôi hoặc đã đổi cảnh; ngược lại chuỗi rỗng.",
                },
                "newGoals": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Mục tiêu MỚI vừa mở ra trong lượt này (thường để trống).",
                },
                "completedGoals": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Mục tiêu đang có vừa hoàn thành hoặc không còn theo đuổi được, chép đúng câu chữ trong ký ức (thường để trống).",
                },
                "newClues": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Manh mối, sự thật hoặc lời khai MỚI được tiết lộ trong lượt này, mỗi mục một câu ngắn tự đủ nghĩa (ai, cái gì, ở đâu, ai biết); không lặp lại điều ký ức đã có.",
                },
                "event": {
                    "type": "string",
                    "description": "Một câu (tối đa 40 chữ) tóm tắt sự kiện chính của lượt này.",
                },
            },
            "required": ["storyTime", "newGoals", "completedGoals", "newClues", "event"],
        },
        "gameStatus": {"type": "string", "enum": ["ongoing", "victory", "bad_ending"]},
    },
    "required": [
        "chapterTitle",
        "narrative",
        "choices",
        "statDeltas",
        "inventoryAdd",
        "inventoryRemove",
        "npcUpdates",
        "memoryUpdate",
        "gameStatus",
    ],
}

CUSTOM_OPENING_JSON_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "chapterTitle": {"type": "string"},
        "openingScene": {"type": "string"},
        "openingChoices": {"type": "array", "items": {"type": "string"}},
        "starterNpcs": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "role": {"type": "string"},
                    "affinity": {"type": "integer"},
                    "statusNote": {"type": "string"},
                },
                "required": ["name", "role", "affinity", "statusNote"],
            },
        },
        "worldSecretsPrompt": {"type": "string"},
        "initialMemorySummary": {"type": "string"},
        "storyOutline": STORY_OUTLINE_JSON_SCHEMA,
    },
    "required": [
        "chapterTitle",
        "openingScene",
        "openingChoices",
        "starterNpcs",
        "worldSecretsPrompt",
        "initialMemorySummary",
        "storyOutline",
    ],
}


def build_turn_output_schema(allowed: tuple[str, ...]) -> dict[str, Any]:
    """Schema lượt truyện với `gameStatus` chỉ nhận các trạng thái được phép ở lượt này."""
    schema = copy.deepcopy(TURN_OUTPUT_JSON_SCHEMA)
    schema["properties"]["gameStatus"]["enum"] = list(allowed)
    return schema
