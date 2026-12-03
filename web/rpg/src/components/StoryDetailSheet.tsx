import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  Backpack,
  BookOpen,
  Flame,
  Loader2,
  Shield,
  Sparkles,
  User,
  X,
  Zap,
} from "lucide-react";
import { rpgFetch } from "@/lib/api";
import { getGenreConfig } from "@/lib/genres";
import type { PlaySessionDTO, ReadingStyle, StoryLength, StoryTemplateDTO } from "@/lib/types";
import { useEscapeKey } from "@/lib/use-escape-key";
import { StoryCover } from "./StoryCover";
import { StoryLengthPicker } from "./StoryLengthPicker";

// Mở truyện mẫu chờ AI dựng dàn ý (tối đa ~20s phía server).
const TEMPLATE_START_TIMEOUT_MS = 45000;

interface StoryDetailSheetProps {
  story: StoryTemplateDTO | null;
  onClose: () => void;
}

export function StoryDetailSheet({ story, onClose }: StoryDetailSheetProps) {
  const navigate = useNavigate();
  const [readingStyle, setReadingStyle] = useState<ReadingStyle>("medium");
  const [storyLength, setStoryLength] = useState<StoryLength>("medium");
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEscapeKey(Boolean(story), onClose);

  useEffect(() => {
    setError(null);
    setStarting(false);
  }, [story?.id]);

  if (!story) return null;

  const genreConfig = getGenreConfig(story.genre);

  async function handleStart() {
    if (!story || starting) return;
    setStarting(true);
    setError(null);
    try {
      const data = await rpgFetch<{ session: PlaySessionDTO }>("/sessions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          mode: "template",
          templateId: story.id,
          readingStyle,
          storyLength,
        }),
        timeoutMs: TEMPLATE_START_TIMEOUT_MS,
      });
      navigate(`/play/${data.session.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Đã có lỗi xảy ra.");
      setStarting(false);
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-end justify-center bg-black/75 backdrop-blur-sm sm:items-center"
      onClick={onClose}
      style={
        {
          "--tint": genreConfig.tint,
          "--tint-rgb": genreConfig.tintRgb,
        } as React.CSSProperties
      }
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={story.title}
        onClick={(e) => e.stopPropagation()}
        className="relative max-h-[90dvh] w-full max-w-[640px] overflow-y-auto rounded-t-3xl border border-white/12 bg-[#101118] p-5 pb-[calc(1.25rem+env(safe-area-inset-bottom))] shadow-2xl sm:rounded-3xl"
      >
        <div className="mx-auto mb-4 h-1 w-10 rounded-full bg-white/20 sm:hidden" />

        <button
          type="button"
          onClick={onClose}
          aria-label="Đóng"
          className="absolute right-4 top-4 flex h-9 w-9 items-center justify-center rounded-full bg-white/8 text-zinc-300 transition hover:bg-white/15 hover:text-white"
        >
          <X className="h-4 w-4" />
        </button>

        <div className="flex gap-4 pr-8">
          <div className="w-24 shrink-0 sm:w-28">
            <StoryCover
              title={story.title}
              genre={story.genre}
              coverStyle={story.coverStyle}
              compact
            />
          </div>
          <div className="min-w-0 flex-1">
            <span
              className="inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[11px] font-semibold"
              style={{
                backgroundColor: `rgba(${genreConfig.tintRgb}, 0.16)`,
                color: genreConfig.tint,
              }}
            >
              <Flame className="h-3 w-3" />
              {genreConfig.name}
            </span>
            <h2 className="font-novel mt-1.5 text-lg font-bold leading-snug text-white sm:text-xl">
              {story.title}
            </h2>
            <p className="mt-1 text-xs leading-relaxed text-zinc-400">
              {story.tagline}
            </p>
          </div>
        </div>

        <p className="mt-4 text-sm leading-relaxed text-zinc-200">
          {story.synopsis}
        </p>

        <div className="mt-4 rounded-2xl border border-white/8 bg-white/[0.03] p-3.5">
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-zinc-400">
            <User className="h-3.5 w-3.5" style={{ color: genreConfig.tint }} />
            <span>Nhân vật bạn hóa thân</span>
          </div>
          <div className="mt-2 flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
            <span className="text-sm font-semibold text-white">
              {story.protagonist.name}
            </span>
            <span className="text-xs text-zinc-400">
              · {story.protagonist.role}
            </span>
          </div>
          <p className="mt-1 text-xs text-zinc-300">
            <span className="text-zinc-500">Tính cách:</span>{" "}
            {story.protagonist.personality}
          </p>
          <p className="mt-0.5 text-xs text-zinc-300">
            <span className="text-zinc-500">Điểm yếu:</span>{" "}
            {story.protagonist.flaw}
          </p>

          <div className="mt-3 grid grid-cols-3 gap-2">
            {story.initialStats.map((stat) => (
              <div
                key={stat.key}
                className="rounded-xl border border-white/6 bg-black/30 px-2.5 py-2"
              >
                <div className="flex items-center justify-between text-[11px]">
                  <span className="flex items-center gap-1 truncate text-zinc-300">
                    {stat.isKey && (
                      <Shield
                        className="h-3 w-3 shrink-0"
                        style={{ color: genreConfig.tint }}
                      />
                    )}
                    {stat.label}
                  </span>
                  <span className="font-semibold text-white">{stat.value}</span>
                </div>
                <div className="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-white/10">
                  <div
                    className="h-full rounded-full"
                    style={{
                      width: `${Math.round((stat.value / stat.max) * 100)}%`,
                      backgroundColor: stat.isKey
                        ? genreConfig.tint
                        : "rgba(255,255,255,0.65)",
                    }}
                  />
                </div>
              </div>
            ))}
          </div>

          {story.initialInventory.length > 0 && (
            <div className="mt-3 flex flex-wrap items-center gap-1.5">
              <Backpack className="h-3.5 w-3.5 text-zinc-400" />
              {story.initialInventory.map((item) => (
                <span
                  key={item}
                  className="rounded-lg border border-white/8 bg-white/[0.04] px-2 py-0.5 text-[11px] text-zinc-300"
                >
                  {item}
                </span>
              ))}
            </div>
          )}
        </div>

        <div className="mt-4">
          <div className="mb-2 text-xs font-medium text-zinc-400">
            Chọn nhịp đọc AI
          </div>
          <div className="grid grid-cols-2 gap-2 rounded-2xl border border-white/8 bg-black/30 p-1">
            <button
              type="button"
              onClick={() => setReadingStyle("medium")}
              className={`flex items-center justify-center gap-1.5 rounded-xl px-3 py-2.5 text-xs font-semibold transition ${
                readingStyle === "medium"
                  ? "bg-white/12 text-white shadow-sm"
                  : "text-zinc-400 hover:text-zinc-200"
              }`}
            >
              <BookOpen className="h-3.5 w-3.5" />
              <span>Chi tiết điện ảnh</span>
            </button>
            <button
              type="button"
              onClick={() => setReadingStyle("brief")}
              className={`flex items-center justify-center gap-1.5 rounded-xl px-3 py-2.5 text-xs font-semibold transition ${
                readingStyle === "brief"
                  ? "bg-white/12 text-white shadow-sm"
                  : "text-zinc-400 hover:text-zinc-200"
              }`}
            >
              <Zap className="h-3.5 w-3.5" />
              <span>Nhịp nhanh gọn</span>
            </button>
          </div>
        </div>

        <div className="mt-4">
          <div className="mb-2 text-xs font-medium text-zinc-400">
            Độ dài truyện
          </div>
          <StoryLengthPicker
            value={storyLength}
            onChange={setStoryLength}
            disabled={starting}
          />
        </div>

        {error && (
          <p className="mt-3 rounded-xl border border-red-500/30 bg-red-500/10 px-3 py-2 text-xs text-red-300">
            {error}
          </p>
        )}

        <button
          type="button"
          onClick={handleStart}
          disabled={starting}
          className="mt-4 flex w-full items-center justify-center gap-2 rounded-2xl px-4 py-3.5 text-sm font-bold text-white shadow-lg transition active:scale-[0.98] disabled:opacity-60"
          style={{
            backgroundColor: genreConfig.tint,
            boxShadow: `0 10px 28px -8px rgba(${genreConfig.tintRgb}, 0.65)`,
          }}
        >
          {starting ? (
            <>
              <Loader2 className="h-4 w-4 animate-spin" />
              <span>Đang dựng cốt truyện…</span>
            </>
          ) : (
            <>
              <Sparkles className="h-4 w-4" />
              <span>Bắt đầu nhập vai</span>
            </>
          )}
        </button>
      </div>
    </div>
  );
}
