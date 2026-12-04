import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import {
  BookOpen,
  ChevronRight,
  Cpu,
  Flame,
  KeyRound,
  Play,
  Search,
  Sparkles,
  X,
} from "lucide-react";
import { rpgFetch } from "@/lib/api";
import { ALL_GENRE_IDS, GENRES, getGenreConfig } from "@/lib/genres";
import type { AiStatusMode, PlaySessionDTO, StoryTemplateDTO } from "@/lib/types";
import { AiSettingsModal } from "./AiSettingsModal";
import { BottomNav } from "./BottomNav";
import { StoryCover } from "./StoryCover";
import { StoryDetailSheet } from "./StoryDetailSheet";
import { UserMenu } from "./UserMenu";

interface DiscoverClientProps {
  initialStories: StoryTemplateDTO[];
  initialAiMode: AiStatusMode;
}

function normalizeText(str: string): string {
  return str
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/đ/g, "d");
}

export function DiscoverClient({
  initialStories,
  initialAiMode,
}: DiscoverClientProps) {
  const [selectedGenre, setSelectedGenre] = useState<string>("all");
  const [searchQuery, setSearchQuery] = useState("");
  const [activeStory, setActiveStory] = useState<StoryTemplateDTO | null>(null);
  const [sessions, setSessions] = useState<PlaySessionDTO[]>([]);
  const [loadingSessions, setLoadingSessions] = useState(true);
  const [aiMode, setAiMode] = useState<AiStatusMode>(initialAiMode);
  const [aiModalOpen, setAiModalOpen] = useState(false);

  useEffect(() => {
    setAiMode(initialAiMode);
  }, [initialAiMode]);

  useEffect(() => {
    let cancelled = false;
    rpgFetch<{ sessions?: PlaySessionDTO[] }>("/sessions")
      .then((data) => {
        if (!cancelled) {
          setSessions(Array.isArray(data.sessions) ? data.sessions : []);
        }
      })
      .catch(() => {
        if (!cancelled) setSessions([]);
      })
      .finally(() => {
        if (!cancelled) setLoadingSessions(false);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const ongoingSessions = useMemo(
    () => sessions.filter((s) => s.status === "ongoing").slice(0, 6),
    [sessions]
  );

  const filteredStories = useMemo(() => {
    return initialStories.filter((story) => {
      if (selectedGenre !== "all" && story.genre !== selectedGenre) {
        return false;
      }
      if (!searchQuery.trim()) return true;
      const needle = normalizeText(searchQuery.trim());
      const haystack = normalizeText(
        [
          story.title,
          story.tagline,
          story.synopsis,
          story.protagonist.name,
          story.protagonist.role,
          story.coverStyle.badge,
        ].join(" ")
      );
      return haystack.includes(needle);
    });
  }, [initialStories, selectedGenre, searchQuery]);

  const activeTint =
    selectedGenre === "all"
      ? { tint: "#10b981", tintRgb: "16, 185, 129" }
      : {
          tint: getGenreConfig(selectedGenre).tint,
          tintRgb: getGenreConfig(selectedGenre).tintRgb,
        };

  return (
    <div
      className="genre-ambient min-h-dvh pb-24 transition-colors duration-300"
      style={
        {
          "--tint": activeTint.tint,
          "--tint-rgb": activeTint.tintRgb,
        } as React.CSSProperties
      }
    >
      <main className="mx-auto max-w-[720px] px-4 pt-4">
        <header className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2.5">
            <div
              className="flex h-9 w-9 items-center justify-center rounded-xl border text-white shadow-md"
              style={{
                backgroundColor: `rgba(${activeTint.tintRgb}, 0.16)`,
                borderColor: `rgba(${activeTint.tintRgb}, 0.4)`,
              }}
            >
              <Sparkles className="h-4.5 w-4.5" style={{ color: activeTint.tint }} />
            </div>
            <div>
              <h1 className="text-base font-bold tracking-tight text-white">
                Novel-AI
              </h1>
              <p className="text-[11px] text-zinc-400">
                Truyện nhập vai tương tác
              </p>
            </div>
          </div>

          <div className="flex items-center gap-1.5">
            <a
              href="/reader"
              className="inline-flex items-center gap-1 rounded-full border border-white/12 bg-white/[0.04] px-2.5 py-1.5 text-[11px] font-semibold text-zinc-200 transition hover:bg-white/10"
              title="Chuyển sang Thư viện đọc EPUB"
            >
              <BookOpen className="h-3 w-3 text-zinc-300" />
              <span>Đọc EPUB</span>
            </a>

            <button
              type="button"
              onClick={() => setAiModalOpen(true)}
              className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1.5 text-[11px] font-semibold transition active:scale-95 ${
                aiMode !== "unconfigured"
                  ? "border-emerald-500/40 bg-emerald-500/15 text-emerald-300 hover:bg-emerald-500/22"
                  : "border-amber-500/40 bg-amber-500/15 text-amber-300 hover:bg-amber-500/22"
              }`}
              title="Bấm để cài đặt API Key cho AI"
            >
              <span
                className={`h-1.5 w-1.5 rounded-full ${
                  aiMode !== "unconfigured" ? "bg-emerald-400 animate-pulse" : "bg-amber-400"
                }`}
              />
              {aiMode !== "unconfigured" ? (
                <Cpu className="h-3 w-3" />
              ) : (
                <KeyRound className="h-3 w-3" />
              )}
              <span>
                {aiMode === "gemini"
                  ? "Gemini Live"
                  : aiMode === "deepseek"
                    ? "DeepSeek Live"
                    : "Cài API Key"}
              </span>
            </button>

            <UserMenu />
          </div>
        </header>

        <div className="relative mt-4">
          <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-zinc-400" />
          <input
            type="search"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Tìm tên truyện, nhân vật, motip (trọng sinh, tầng 13…)"
            className="w-full rounded-2xl border border-white/10 bg-[#12131c]/90 py-3 pl-10 pr-10 text-sm text-white placeholder:text-zinc-500 focus:border-white/25 focus:outline-none"
          />
          {searchQuery && (
            <button
              type="button"
              onClick={() => setSearchQuery("")}
              aria-label="Xóa tìm kiếm"
              className="absolute right-3 top-1/2 -translate-y-1/2 rounded-full p-1 text-zinc-400 hover:bg-white/10 hover:text-white"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          )}
        </div>

        {!loadingSessions && ongoingSessions.length > 0 && (
          <section className="mt-5">
            <div className="mb-2.5 flex items-center justify-between">
              <h2 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-zinc-300">
                <Play className="h-3.5 w-3.5" style={{ color: activeTint.tint }} />
                <span>Đang chơi dở</span>
              </h2>
              <Link
                to="/library"
                className="inline-flex items-center gap-0.5 text-xs font-medium text-zinc-400 hover:text-white"
              >
                <span>Tất cả</span>
                <ChevronRight className="h-3.5 w-3.5" />
              </Link>
            </div>

            <div className="no-scrollbar -mx-4 flex gap-3 overflow-x-auto px-4 pb-1">
              {ongoingSessions.map((session) => {
                const g = getGenreConfig(session.genre);
                const keyStat =
                  session.stats.find((s) => s.isKey) ?? session.stats[0];
                const pct = keyStat
                  ? Math.round((keyStat.value / keyStat.max) * 100)
                  : 100;
                return (
                  <Link
                    key={session.id}
                    to={`/play/${session.id}`}
                    className="group flex w-[235px] shrink-0 flex-col justify-between rounded-2xl border border-white/10 bg-[#12131c]/95 p-3.5 transition hover:border-white/20 active:scale-[0.98]"
                  >
                    <div>
                      <div className="flex items-center justify-between gap-2">
                        <span
                          className="rounded-full px-2 py-0.5 text-[10px] font-semibold"
                          style={{
                            backgroundColor: `rgba(${g.tintRgb}, 0.18)`,
                            color: g.tint,
                          }}
                        >
                          {g.shortName}
                        </span>
                        <span className="text-[11px] text-zinc-400">
                          Lượt {session.turnCount}
                        </span>
                      </div>
                      <h3 className="font-novel mt-2 line-clamp-1 text-sm font-bold text-white">
                        {session.title}
                      </h3>
                      <p className="mt-0.5 line-clamp-1 text-[11px] text-zinc-400">
                        {session.protagonist.name} · {session.protagonist.role}
                      </p>
                    </div>

                    {keyStat && (
                      <div className="mt-3">
                        <div className="flex items-center justify-between text-[10px]">
                          <span className="text-zinc-400">{keyStat.label}</span>
                          <span className="font-semibold text-zinc-200">
                            {keyStat.value}/{keyStat.max}
                          </span>
                        </div>
                        <div className="mt-1 h-1.5 w-full overflow-hidden rounded-full bg-white/10">
                          <div
                            className="h-full rounded-full transition-all"
                            style={{ width: `${pct}%`, backgroundColor: g.tint }}
                          />
                        </div>
                      </div>
                    )}
                  </Link>
                );
              })}
            </div>
          </section>
        )}

        <section className="mt-5">
          <div className="no-scrollbar -mx-4 flex items-center gap-2 overflow-x-auto px-4 pb-1">
            <button
              type="button"
              onClick={() => setSelectedGenre("all")}
              className={`shrink-0 rounded-full border px-3.5 py-1.5 text-xs font-semibold transition ${
                selectedGenre === "all"
                  ? "border-emerald-400/50 bg-emerald-500/20 text-white"
                  : "border-white/10 bg-white/[0.03] text-zinc-400 hover:text-zinc-200"
              }`}
            >
              Tất cả ({initialStories.length})
            </button>
            {ALL_GENRE_IDS.filter((genreId) =>
              initialStories.some((s) => s.genre === genreId)
            ).map((genreId) => {
              const g = GENRES[genreId];
              const isSelected = selectedGenre === genreId;
              return (
                <button
                  key={genreId}
                  type="button"
                  onClick={() => setSelectedGenre(genreId)}
                  className="shrink-0 rounded-full border px-3.5 py-1.5 text-xs font-semibold transition"
                  style={
                    isSelected
                      ? {
                          backgroundColor: `rgba(${g.tintRgb}, 0.22)`,
                          borderColor: `rgba(${g.tintRgb}, 0.6)`,
                          color: "#ffffff",
                        }
                      : {
                          backgroundColor: "rgba(255,255,255,0.03)",
                          borderColor: "rgba(255,255,255,0.1)",
                          color: "#a1a4b5",
                        }
                  }
                >
                  {g.shortName}
                </button>
              );
            })}
          </div>
        </section>

        <Link
          to="/create"
          className="mt-4 flex items-center justify-between gap-3 rounded-2xl border border-white/10 bg-gradient-to-r from-white/[0.05] via-white/[0.03] to-transparent px-4 py-3 transition hover:border-white/20"
        >
          <div className="min-w-0">
            <div className="flex items-center gap-1.5 text-xs font-bold text-white">
              <Flame className="h-3.5 w-3.5" style={{ color: activeTint.tint }} />
              <span>Muốn tự viết luật chơi?</span>
            </div>
            <p className="mt-0.5 text-[11px] text-zinc-400">
              Tự tạo nhân vật, phân bổ chỉ số và mở thế giới riêng trong 30 giây.
            </p>
          </div>
          <span
            className="shrink-0 rounded-xl px-3 py-1.5 text-xs font-semibold text-white"
            style={{ backgroundColor: `rgba(${activeTint.tintRgb}, 0.25)` }}
          >
            Tạo ngay
          </span>
        </Link>

        <section className="mt-5">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="text-sm font-bold text-white">
              {selectedGenre === "all"
                ? "Kho Truyện Nhập Vai Nổi Bật"
                : GENRES[selectedGenre as keyof typeof GENRES]?.name}
            </h2>
            <span className="text-xs text-zinc-400">
              {filteredStories.length} tác phẩm
            </span>
          </div>

          {filteredStories.length === 0 ? (
            <div className="rounded-3xl border border-white/10 bg-white/[0.02] px-6 py-12 text-center">
              <p className="text-sm font-medium text-zinc-300">
                Không tìm thấy truyện phù hợp với “{searchQuery}”.
              </p>
              <button
                type="button"
                onClick={() => {
                  setSearchQuery("");
                  setSelectedGenre("all");
                }}
                className="mt-3 rounded-xl border border-white/15 bg-white/5 px-4 py-2 text-xs font-semibold text-white hover:bg-white/10"
              >
                Xem lại tất cả truyện
              </button>
            </div>
          ) : (
            <div className="grid grid-cols-2 gap-3.5 sm:grid-cols-3">
              {filteredStories.map((story) => (
                <button
                  key={story.id}
                  type="button"
                  onClick={() => setActiveStory(story)}
                  className="group flex flex-col text-left transition active:scale-[0.98]"
                >
                  <StoryCover
                    title={story.title}
                    genre={story.genre}
                    coverStyle={story.coverStyle}
                    readCount={story.readCount}
                    className="transition duration-300 group-hover:scale-[1.015] group-hover:border-white/25"
                  />
                  <p className="mt-2 line-clamp-2 px-0.5 text-xs leading-relaxed text-zinc-400 group-hover:text-zinc-300">
                    {story.tagline}
                  </p>
                </button>
              ))}
            </div>
          )}
        </section>
      </main>

      <StoryDetailSheet
        story={activeStory}
        onClose={() => setActiveStory(null)}
      />

      <AiSettingsModal
        open={aiModalOpen}
        onClose={() => setAiModalOpen(false)}
        onUpdated={(next) => setAiMode(next.aiMode)}
      />

      <BottomNav />
    </div>
  );
}
