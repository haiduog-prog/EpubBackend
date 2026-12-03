import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  BookOpen,
  Dices,
  KeyRound,
  Loader2,
  Minus,
  Plus,
  Shield,
  Sparkles,
  Zap,
} from "lucide-react";
import { AiSettingsModal } from "@/components/AiSettingsModal";
import { BottomNav } from "@/components/BottomNav";
import { StoryLengthPicker } from "@/components/StoryLengthPicker";
import { UserMenu } from "@/components/UserMenu";
import { RpgApiError, rpgFetch } from "@/lib/api";
import { ALL_GENRE_IDS, GENRES, getGenreConfig } from "@/lib/genres";
import type { GenreId, PlaySessionDTO, ReadingStyle, StoryLength } from "@/lib/types";

const BONUS_BUDGET = 15;

export function CreatePage() {
  const navigate = useNavigate();
  const [genre, setGenre] = useState<GenreId>("kinh_di");
  const [title, setTitle] = useState("");
  const [name, setName] = useState("");
  const [role, setRole] = useState("");
  const [personality, setPersonality] = useState("");
  const [flaw, setFlaw] = useState("");
  const [worldSetting, setWorldSetting] = useState("");
  const [goal, setGoal] = useState("");
  const [readingStyle, setReadingStyle] = useState<ReadingStyle>("medium");
  const [storyLength, setStoryLength] = useState<StoryLength>("medium");
  const [bonusStats, setBonusStats] = useState<Record<string, number>>({});
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [needsApiKey, setNeedsApiKey] = useState(false);
  const [aiModalOpen, setAiModalOpen] = useState(false);

  const genreConfig = getGenreConfig(genre);

  const usedBonus = useMemo(
    () =>
      genreConfig.defaultStats.reduce(
        (sum, stat) => sum + (bonusStats[stat.key] ?? 0),
        0
      ),
    [genreConfig, bonusStats]
  );

  const remainingBonus = BONUS_BUDGET - usedBonus;

  function handleSelectGenre(nextGenre: GenreId) {
    setGenre(nextGenre);
    setBonusStats({});
    setError(null);
  }

  function adjustStat(
    statKey: string,
    maxVal: number,
    baseVal: number,
    delta: number
  ) {
    const currentBonus = bonusStats[statKey] ?? 0;
    const nextBonus = currentBonus + delta;
    if (nextBonus < 0) return;
    if (delta > 0 && remainingBonus < delta) return;
    if (baseVal + nextBonus > maxVal) return;

    setBonusStats((prev) => ({
      ...prev,
      [statKey]: nextBonus,
    }));
  }

  function applyQuickPreset() {
    const preset = genreConfig.presetIdeas[0];
    if (!preset) return;
    setTitle(preset.title);
    setName(preset.protagonist.name);
    setRole(preset.protagonist.role);
    setPersonality(preset.protagonist.personality);
    setFlaw(preset.protagonist.flaw);
    setWorldSetting(preset.worldSetting);
    setGoal(preset.goal);
    setError(null);
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (submitting) return;
    setError(null);
    setNeedsApiKey(false);
    setSubmitting(true);

    try {
      const data = await rpgFetch<{ session: PlaySessionDTO }>("/sessions", {
        method: "POST",
        timeoutMs: 90000,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          mode: "custom",
          title,
          genre,
          readingStyle,
          storyLength,
          protagonist: { name, role, personality, flaw },
          worldSetting,
          goal,
          bonusStats,
        }),
      });
      navigate(`/play/${data.session.id}`);
    } catch (err) {
      if (err instanceof RpgApiError && err.code === "AI_KEY_REQUIRED") {
        setNeedsApiKey(true);
        setAiModalOpen(true);
      }
      setError(err instanceof Error ? err.message : "Đã xảy ra lỗi.");
      setSubmitting(false);
    }
  }

  return (
    <div
      className="genre-ambient min-h-dvh pb-28 transition-colors duration-300"
      style={
        {
          "--tint": genreConfig.tint,
          "--tint-rgb": genreConfig.tintRgb,
        } as React.CSSProperties
      }
    >
      <main className="mx-auto max-w-[720px] px-4 pt-5">
        <header className="flex items-start justify-between gap-3">
          <div>
            <h1 className="font-novel text-xl font-bold text-white">
              Tạo Nhân Vật &amp; Thế Giới Riêng
            </h1>
            <p className="mt-1 text-xs text-zinc-400">
              AI sẽ mở màn câu chuyện ngôi thứ hai theo đúng hồ sơ và luật thế giới bạn chọn.
            </p>
          </div>
          <div className="flex shrink-0 items-center gap-2">
          <button
            type="button"
            onClick={applyQuickPreset}
            className="inline-flex shrink-0 items-center gap-1.5 rounded-xl border px-3 py-2 text-xs font-semibold text-white transition active:scale-95"
            style={{
              backgroundColor: `rgba(${genreConfig.tintRgb}, 0.16)`,
              borderColor: `rgba(${genreConfig.tintRgb}, 0.45)`,
            }}
          >
            <Dices className="h-3.5 w-3.5" style={{ color: genreConfig.tint }} />
            <span>Gợi ý nhanh</span>
          </button>
          <UserMenu />
          </div>
        </header>

        <form onSubmit={handleSubmit} className="mt-5 space-y-5">
          <section className="rounded-3xl border border-white/10 bg-[#11121a]/95 p-4">
            <div className="mb-3 flex items-center justify-between">
              <span className="text-xs font-bold uppercase tracking-wider text-zinc-300">
                1. Chọn Thế Giới
              </span>
              <span
                className="text-[11px] font-semibold"
                style={{ color: genreConfig.tint }}
              >
                {genreConfig.name}
              </span>
            </div>

            <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
              {ALL_GENRE_IDS.map((gid) => {
                const g = GENRES[gid];
                const active = gid === genre;
                return (
                  <button
                    key={gid}
                    type="button"
                    onClick={() => handleSelectGenre(gid)}
                    className="rounded-2xl border px-3 py-2.5 text-left transition active:scale-[0.98]"
                    style={
                      active
                        ? {
                            backgroundColor: `rgba(${g.tintRgb}, 0.18)`,
                            borderColor: `rgba(${g.tintRgb}, 0.65)`,
                          }
                        : {
                            backgroundColor: "rgba(255,255,255,0.02)",
                            borderColor: "rgba(255,255,255,0.08)",
                          }
                    }
                  >
                    <div className="flex items-center gap-1.5">
                      <span
                        className="h-2 w-2 rounded-full"
                        style={{ backgroundColor: g.tint }}
                      />
                      <span className="text-xs font-semibold text-white">
                        {g.shortName}
                      </span>
                    </div>
                  </button>
                );
              })}
            </div>

            <div className="mt-4 rounded-2xl border border-white/8 bg-black/30 p-3.5">
              <div className="mb-2.5 flex items-center justify-between">
                <span className="text-xs font-semibold text-zinc-300">
                  Bộ 3 chỉ số RPG
                </span>
                <span className="rounded-full bg-white/8 px-2.5 py-0.5 text-[11px] font-semibold text-zinc-200">
                  Còn{" "}
                  <span style={{ color: genreConfig.tint }}>
                    +{remainingBonus}
                  </span>{" "}
                  điểm thưởng
                </span>
              </div>

              <div className="space-y-2.5">
                {genreConfig.defaultStats.map((stat) => {
                  const bonus = bonusStats[stat.key] ?? 0;
                  const total = Math.min(stat.max, stat.value + bonus);
                  return (
                    <div key={stat.key} className="flex items-center gap-3">
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center justify-between text-xs">
                          <span className="flex items-center gap-1 font-medium text-zinc-200">
                            {stat.isKey && (
                              <Shield
                                className="h-3.5 w-3.5"
                                style={{ color: genreConfig.tint }}
                              />
                            )}
                            {stat.label}
                          </span>
                          <span className="font-bold text-white">
                            {total}
                            {bonus > 0 && (
                              <span
                                className="ml-1 text-[11px]"
                                style={{ color: genreConfig.tint }}
                              >
                                (+{bonus})
                              </span>
                            )}
                          </span>
                        </div>
                        <div className="mt-1 h-1.5 w-full overflow-hidden rounded-full bg-white/10">
                          <div
                            className="h-full rounded-full transition-all"
                            style={{
                              width: `${Math.round((total / stat.max) * 100)}%`,
                              backgroundColor: stat.isKey
                                ? genreConfig.tint
                                : "rgba(255,255,255,0.65)",
                            }}
                          />
                        </div>
                      </div>

                      <div className="flex items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() =>
                            adjustStat(stat.key, stat.max, stat.value, -5)
                          }
                          disabled={bonus <= 0}
                          aria-label={`Giảm ${stat.label}`}
                          className="flex h-7 w-7 items-center justify-center rounded-lg border border-white/10 bg-white/5 text-zinc-200 disabled:opacity-30"
                        >
                          <Minus className="h-3.5 w-3.5" />
                        </button>
                        <button
                          type="button"
                          onClick={() =>
                            adjustStat(stat.key, stat.max, stat.value, 5)
                          }
                          disabled={remainingBonus < 5 || total >= stat.max}
                          aria-label={`Tăng ${stat.label}`}
                          className="flex h-7 w-7 items-center justify-center rounded-lg border border-white/10 bg-white/5 text-zinc-200 disabled:opacity-30"
                        >
                          <Plus className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          </section>

          <section className="rounded-3xl border border-white/10 bg-[#11121a]/95 p-4 space-y-3.5">
            <div className="text-xs font-bold uppercase tracking-wider text-zinc-300">
              2. Hồ Sơ Nhân Vật
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-zinc-300">
                Tên câu chuyện
              </label>
              <input
                type="text"
                required
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="VD: Phòng Trực Bệnh Viện Cũ Số 7"
                className="w-full rounded-2xl border border-white/10 bg-black/35 px-3.5 py-2.5 text-sm text-white placeholder:text-zinc-500 focus:border-white/30 focus:outline-none"
              />
            </div>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label className="mb-1 block text-xs font-medium text-zinc-300">
                  Tên nhân vật
                </label>
                <input
                  type="text"
                  required
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="VD: Minh Khang"
                  className="w-full rounded-2xl border border-white/10 bg-black/35 px-3.5 py-2.5 text-sm text-white placeholder:text-zinc-500 focus:border-white/30 focus:outline-none"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium text-zinc-300">
                  Thân phận / Nghề nghiệp
                </label>
                <input
                  type="text"
                  required
                  value={role}
                  onChange={(e) => setRole(e.target.value)}
                  placeholder="VD: Bác sĩ trực đêm mới nhận việc"
                  className="w-full rounded-2xl border border-white/10 bg-black/35 px-3.5 py-2.5 text-sm text-white placeholder:text-zinc-500 focus:border-white/30 focus:outline-none"
                />
              </div>
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-zinc-300">
                Tính cách nổi bật
              </label>
              <input
                type="text"
                required
                value={personality}
                onChange={(e) => setPersonality(e.target.value)}
                placeholder="VD: Điềm tĩnh, quan sát sắc bén, không tin trùng hợp"
                className="w-full rounded-2xl border border-white/10 bg-black/35 px-3.5 py-2.5 text-sm text-white placeholder:text-zinc-500 focus:border-white/30 focus:outline-none"
              />
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-zinc-300">
                Khuyết điểm / Nỗi sợ
              </label>
              <input
                type="text"
                required
                value={flaw}
                onChange={(e) => setFlaw(e.target.value)}
                placeholder="VD: Dễ mất bình tĩnh khi nghe tiếng gọi tên mình trong bóng tối"
                className="w-full rounded-2xl border border-white/10 bg-black/35 px-3.5 py-2.5 text-sm text-white placeholder:text-zinc-500 focus:border-white/30 focus:outline-none"
              />
            </div>
          </section>

          <section className="rounded-3xl border border-white/10 bg-[#11121a]/95 p-4 space-y-3.5">
            <div className="text-xs font-bold uppercase tracking-wider text-zinc-300">
              3. Bối Cảnh Mở Màn &amp; Nhịp Đọc
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-zinc-300">
                Bối cảnh khởi đầu
              </label>
              <textarea
                required
                rows={3}
                value={worldSetting}
                onChange={(e) => setWorldSetting(e.target.value)}
                placeholder="Mô tả nơi câu chuyện bắt đầu, sự kiện bất ngờ vừa xảy ra…"
                className="w-full rounded-2xl border border-white/10 bg-black/35 px-3.5 py-2.5 text-sm text-white placeholder:text-zinc-500 focus:border-white/30 focus:outline-none"
              />
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium text-zinc-300">
                Mục tiêu sống còn / Đích đến
              </label>
              <input
                type="text"
                required
                value={goal}
                onChange={(e) => setGoal(e.target.value)}
                placeholder="VD: Sống sót đến 6 giờ sáng và giải mã bí mật tầng 4"
                className="w-full rounded-2xl border border-white/10 bg-black/35 px-3.5 py-2.5 text-sm text-white placeholder:text-zinc-500 focus:border-white/30 focus:outline-none"
              />
            </div>

            <div className="grid grid-cols-2 gap-2 rounded-2xl border border-white/8 bg-black/30 p-1">
              <button
                type="button"
                onClick={() => setReadingStyle("medium")}
                className={`flex items-center justify-center gap-1.5 rounded-xl px-3 py-2.5 text-xs font-semibold transition ${
                  readingStyle === "medium"
                    ? "bg-white/12 text-white"
                    : "text-zinc-400"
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
                    ? "bg-white/12 text-white"
                    : "text-zinc-400"
                }`}
              >
                <Zap className="h-3.5 w-3.5" />
                <span>Nhịp nhanh gọn</span>
              </button>
            </div>

            <div>
              <div className="mb-1 text-xs font-medium text-zinc-300">Độ dài truyện</div>
              <StoryLengthPicker
                value={storyLength}
                onChange={setStoryLength}
                disabled={submitting}
              />
            </div>
          </section>

          {error && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-red-500/35 bg-red-500/12 px-4 py-3 text-xs text-red-200">
              <span>{error}</span>
              {needsApiKey && (
                <button
                  type="button"
                  onClick={() => setAiModalOpen(true)}
                  className="inline-flex items-center gap-1 rounded-xl bg-amber-500/25 px-3 py-1.5 text-[11px] font-bold text-amber-200 hover:bg-amber-500/35"
                >
                  <KeyRound className="h-3.5 w-3.5" />
                  <span>Cài API Key ngay</span>
                </button>
              )}
            </div>
          )}

          <button
            type="submit"
            disabled={submitting}
            className="flex w-full items-center justify-center gap-2 rounded-2xl px-4 py-4 text-sm font-bold text-white shadow-lg transition active:scale-[0.98] disabled:opacity-60"
            style={{
              backgroundColor: genreConfig.tint,
              boxShadow: `0 12px 30px -8px rgba(${genreConfig.tintRgb}, 0.65)`,
            }}
          >
            {submitting ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" />
                <span>Đang dệt nên thế giới của bạn…</span>
              </>
            ) : (
              <>
                <Sparkles className="h-4 w-4" />
                <span>Khởi tạo câu chuyện</span>
              </>
            )}
          </button>
        </form>
      </main>

      <AiSettingsModal
        open={aiModalOpen}
        onClose={() => setAiModalOpen(false)}
        onUpdated={(next) => {
          if (next.aiMode !== "unconfigured") {
            setNeedsApiKey(false);
            setError(null);
          }
        }}
      />

      <BottomNav />
    </div>
  );
}
