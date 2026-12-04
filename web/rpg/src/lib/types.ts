export type MainGenreId = "kinh_di" | "tu_tien" | "ngon_tinh" | "cung_dau";
export type ExtendedGenreId =
  | "tham_tu"
  | "vien_tuong"
  | "hau_tan_the"
  | "tu_do";
export type GenreId = MainGenreId | ExtendedGenreId;

export type ReadingStyle = "medium" | "brief";
export type StoryLength = "short" | "medium" | "long";
export type GameStatus = "ongoing" | "victory" | "bad_ending";
export type AiStatusMode = "gemini" | "deepseek" | "unconfigured";
export type AiProvider = "gemini" | "deepseek";

export interface StatItem {
  key: string;
  label: string;
  value: number;
  max: number;
  isKey: boolean;
}

export interface ProtagonistProfile {
  name: string;
  role: string;
  personality: string;
  flaw: string;
}

export interface NpcRelation {
  name: string;
  role: string;
  affinity: number;
  statusNote: string;
}

export interface CoverStyle {
  gradientFrom: string;
  gradientVia: string;
  gradientTo: string;
  accent: string;
  motif:
    | "blood_moon"
    | "lantern"
    | "mirror"
    | "sword"
    | "ring"
    | "lotus"
    | "crown"
    | "fan"
    | "seal"
    | "city"
    | "spotlight"
    | "skyline"
    | "compass"
    | "nebula"
    | "ruins"
    | "quill";
  badge: string;
  imageUrl?: string | null;
}

export interface StatDelta {
  key: string;
  label?: string;
  delta: number;
  reason: string;
  previousValue?: number;
  newValue?: number;
}

export interface NpcDelta {
  name: string;
  role: string;
  affinityDelta: number;
  statusNote: string;
}

export interface StateDiff {
  statDeltas: StatDelta[];
  inventoryAdd: string[];
  inventoryRemove: string[];
  npcUpdates: NpcDelta[];
}

export interface StoryTemplateDTO {
  id: string;
  slug: string;
  title: string;
  genre: GenreId;
  tagline: string;
  synopsis: string;
  coverStyle: CoverStyle;
  protagonist: ProtagonistProfile;
  initialStats: StatItem[];
  initialInventory: string[];
  initialNpcs?: NpcRelation[];
  openingScene: string;
  openingChoices: string[];
  readCount: number;
  isCustom: boolean;
  createdAt: number;
}

export interface PlaySessionDTO {
  id: string;
  templateId: string | null;
  title: string;
  genre: GenreId;
  readingStyle: ReadingStyle;
  protagonist: ProtagonistProfile;
  stats: StatItem[];
  inventory: string[];
  npcs: NpcRelation[];
  memorySummary: string;
  status: GameStatus;
  turnCount: number;
  updatedAt: number;
  /** Tổng số lượt của truyện (truyện cũ: số lượt hiệu lực do server tính). */
  targetTurns: number;
  act: number;
}

export interface StoryTurnDTO {
  id: string;
  sessionId: string;
  turnNumber: number;
  chapterTitle: string | null;
  userAction: string | null;
  narrative: string;
  choices: string[];
  stateDiff: StateDiff | null;
  createdAt: number;
}

export interface PlaySessionDetailDTO {
  session: PlaySessionDTO;
  turns: StoryTurnDTO[];
  aiMode: AiStatusMode;
}

export interface PublicAiSettings {
  aiMode: AiStatusMode;
  hasApiKey: boolean;
  maskedKey: string | null;
  model: string;
  source: "ui" | "env" | "none";
  requiresAdminToken?: boolean;
  provider?: AiProvider;
  providers?: Record<
    AiProvider,
    {
      hasApiKey: boolean;
      maskedKey: string | null;
      model: string;
      source: "ui" | "env" | "none";
      isActive?: boolean;
    }
  >;
}
