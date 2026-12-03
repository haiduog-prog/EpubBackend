import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  ArrowLeft,
  Backpack,
  BookMarked,
  BookOpen,
  KeyRound,
  PenLine,
  RotateCcw,
  Shield,
  Skull,
  Sparkles,
  Trophy,
  Users,
  X,
  Zap,
} from "lucide-react";
import { AiSettingsModal } from "@/components/AiSettingsModal";
import { RpgApiError, rpgFetch } from "@/lib/api";
import { getGenreConfig } from "@/lib/genres";
import type {
  AiStatusMode,
  PlaySessionDTO,
  ReadingStyle,
  StateDiff,
  StoryTurnDTO,
} from "@/lib/types";
import { CustomActionSheet } from "./CustomActionSheet";
import { NarrativeBlock } from "./NarrativeBlock";
import { NotebookSheet } from "./NotebookSheet";

interface ReaderClientProps {
  initialSession: PlaySessionDTO;
  initialTurns: StoryTurnDTO[];
  aiMode: AiStatusMode;
}

export function ReaderClient({
  initialSession,
  initialTurns,
  aiMode,
}: ReaderClientProps) {
  const navigate = useNavigate();
  const [session, setSession] = useState<PlaySessionDTO>(initialSession);
  const [turns, setTurns] = useState<StoryTurnDTO[]>(initialTurns);
  const [currentAiMode, setCurrentAiMode] = useState<AiStatusMode>(aiMode);
  const [aiModalOpen, setAiModalOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notebookOpen, setNotebookOpen] = useState(false);
  const [notebookBadge, setNotebookBadge] = useState(false);
  const [customOpen, setCustomOpen] = useState(false);
  const [floatingDiff, setFloatingDiff] = useState<StateDiff | null>(null);
  const [statFlashMap, setStatFlashMap] = useState<Record<string, number>>({});
  const [newlyAddedTurnId, setNewlyAddedTurnId] = useState<string | null>(null);
  const [updatingStyle, setUpdatingStyle] = useState(false);
  const [replaying, setReplaying] = useState(false);

  const latestTurnRef = useRef<HTMLDivElement | null>(null);
  const toastTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const genreConfig = getGenreConfig(session.genre);
  const latestTurn = turns[turns.length - 1];
  // Lượt dự phòng (vượt targetTurns) vẫn hiển thị như lượt cuối.
  const shownTurn = Math.min(session.turnCount, session.targetTurns);
  const progressPercent = Math.round((shownTurn / Math.max(1, session.targetTurns)) * 100);

  useEffect(() => {
    setSession(initialSession);
    setTurns(initialTurns);
    setCurrentAiMode(aiMode);
    setError(null);
    setFloatingDiff(null);
    setStatFlashMap({});
  }, [initialSession.id]);

  useEffect(() => {
    return () => {
      if (toastTimerRef.current) clearTimeout(toastTimerRef.current);
    };
  }, []);

  function triggerDiffFeedback(diff: StateDiff) {
    const hasAnything =
      diff.statDeltas.length > 0 ||
      diff.inventoryAdd.length > 0 ||
      diff.inventoryRemove.length > 0 ||
      diff.npcUpdates.length > 0;

    if (!hasAnything) return;

    setFloatingDiff(diff);

    if (
      diff.inventoryAdd.length > 0 ||
      diff.inventoryRemove.length > 0 ||
      diff.npcUpdates.length > 0
    ) {
      setNotebookBadge(true);
    }

    const flash: Record<string, number> = {};
    for (const sd of diff.statDeltas) {
      flash[sd.key] = sd.delta;
    }
    setStatFlashMap(flash);

    if (toastTimerRef.current) clearTimeout(toastTimerRef.current);
    toastTimerRef.current = setTimeout(() => {
      setFloatingDiff(null);
      setStatFlashMap({});
    }, 6500);
  }

  async function submitAction(payload: {
    choiceIndex?: number;
    customText?: string;
  }): Promise<boolean> {
    if (submitting || session.status !== "ongoing") return false;
    setSubmitting(true);
    setError(null);
    setCustomOpen(false);

    try {
      const data = await rpgFetch<{
        session: PlaySessionDTO;
        turn: StoryTurnDTO;
        stateDiff?: StateDiff;
        aiMode?: AiStatusMode;
      }>(`/sessions/${session.id}/turn`, {
        method: "POST",
        timeoutMs: 90000,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });

      setSession(data.session);
      setTurns((prev) => [...prev, data.turn]);
      if (data.aiMode === "gemini" || data.aiMode === "deepseek" || data.aiMode === "unconfigured") {
        setCurrentAiMode(data.aiMode);
      }
      setNewlyAddedTurnId(data.turn.id);
      setTimeout(() => setNewlyAddedTurnId(null), 2200);
      if (data.stateDiff) {
        triggerDiffFeedback(data.stateDiff);
      }

      requestAnimationFrame(() => {
        setTimeout(() => {
          latestTurnRef.current?.scrollIntoView({
            behavior: "smooth",
            block: "start",
          });
        }, 80);
      });
      return true;
    } catch (err) {
      if (err instanceof RpgApiError && err.code === "AI_KEY_REQUIRED") {
        setCurrentAiMode("unconfigured");
        setAiModalOpen(true);
      }
      setError(err instanceof Error ? err.message : "Đã có lỗi xảy ra.");
      return false;
    } finally {
      setSubmitting(false);
    }
  }

  async function toggleReadingStyle() {
    if (updatingStyle) return;
    const nextStyle: ReadingStyle =
      session.readingStyle === "medium" ? "brief" : "medium";
    setUpdatingStyle(true);
    setError(null);
    try {
      const data = await rpgFetch<{ session: PlaySessionDTO }>(
        `/sessions/${session.id}/style`,
        {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ readingStyle: nextStyle }),
        }
      );
      if (data.session) {
        setSession(data.session);
      }
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Không thể đổi nhịp đọc lúc này."
      );
    } finally {
      setUpdatingStyle(false);
    }
  }

  async function handleReplay() {
    if (!session.templateId || replaying) return;
    setReplaying(true);
    setError(null);
    try {
      const data = await rpgFetch<{ session: PlaySessionDTO }>("/sessions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          mode: "template",
          templateId: session.templateId,
          readingStyle: session.readingStyle,
        }),
      });
      if (data.session?.id) {
        navigate(`/play/${data.session.id}`);
      }
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Không thể tạo lại tuyến truyện mới."
      );
    } finally {
      setReplaying(false);
    }
  }

  return (
    <div
      className="genre-ambient min-h-dvh pb-10"
      style={
        {
          "--tint": genreConfig.tint,
          "--tint-rgb": genreConfig.tintRgb,
        } as React.CSSProperties
      }
    >
      <header className="sticky top-0 z-30 border-b border-white/10 bg-[#0a0b11]/92 backdrop-blur-xl">
        <div className="mx-auto max-w-[720px] px-3.5 py-2.5">
          <div className="flex items-center justify-between gap-2">
            <div className="flex min-w-0 items-center gap-2">
              <Link
                to="/"
                aria-label="Quay lại trang chủ"
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl border border-white/10 bg-white/5 text-zinc-300 transition hover:bg-white/10 hover:text-white"
              >
                <ArrowLeft className="h-4 w-4" />
              </Link>
              <div className="min-w-0">
                <h1 className="truncate text-xs font-bold text-white sm:text-sm">
                  {session.title}
                </h1>
                <div className="flex items-center gap-1.5 text-[10px] text-zinc-400">
                  <span style={{ color: genreConfig.tint }}>
                    {genreConfig.shortName}
                  </span>
                  <span>·</span>
                  <span className="whitespace-nowrap">
                    Lượt {shownTurn}/{session.targetTurns}
                  </span>
                  <span>·</span>
                  <button
                    type="button"
                    onClick={() => setAiModalOpen(true)}
                    className={`inline-flex items-center gap-1 rounded-full px-1.5 py-0.5 font-semibold transition ${
                      currentAiMode !== "unconfigured"
                        ? "bg-emerald-500/15 text-emerald-300 hover:bg-emerald-500/25"
                        : "bg-amber-500/15 text-amber-300 hover:bg-amber-500/25"
                    }`}
                    title="Bấm để cài đặt API Key cho AI"
                  >
                    <KeyRound className="h-2.5 w-2.5" />
                    <span>
                      {currentAiMode === "gemini"
                        ? "Gemini"
                        : currentAiMode === "deepseek"
                          ? "DeepSeek"
                          : "Cài API Key"}
                    </span>
                  </button>
                </div>
              </div>
            </div>

            <div className="flex shrink-0 items-center gap-1.5">
              <button
                type="button"
                disabled={updatingStyle}
                onClick={toggleReadingStyle}
                title="Đổi nhịp đọc AI (Chi tiết ↔ Nhanh)"
                className="inline-flex items-center gap-1 rounded-xl border border-white/10 bg-white/[0.04] px-2.5 py-1.5 text-[11px] font-semibold text-zinc-200 transition hover:bg-white/10"
              >
                {session.readingStyle === "brief" ? (
                  <>
                    <Zap className="h-3.5 w-3.5 text-amber-400" />
                    <span>Nhanh</span>
                  </>
                ) : (
                  <>
                    <BookOpen
                      className="h-3.5 w-3.5"
                      style={{ color: genreConfig.tint }}
                    />
                    <span>Chi tiết</span>
                  </>
                )}
              </button>

              <button
                type="button"
                onClick={() => {
                  setNotebookOpen(true);
                  setNotebookBadge(false);
                }}
                className="relative inline-flex items-center gap-1 rounded-xl border px-2.5 py-1.5 text-[11px] font-semibold text-white transition active:scale-95"
                style={{
                  backgroundColor: `rgba(${genreConfig.tintRgb}, 0.16)`,
                  borderColor: `rgba(${genreConfig.tintRgb}, 0.45)`,
                }}
              >
                <BookMarked
                  className="h-3.5 w-3.5"
                  style={{ color: genreConfig.tint }}
                />
                <span>Sổ tay</span>
                {notebookBadge && (
                  <span className="absolute -right-1 -top-1 h-2.5 w-2.5 rounded-full bg-amber-400 ring-2 ring-[#0a0b11]" />
                )}
              </button>
            </div>
          </div>

          <div className="mt-2.5 grid grid-cols-3 gap-2">
            {session.stats.map((stat) => {
              const pct = Math.round((stat.value / stat.max) * 100);
              const delta = statFlashMap[stat.key];
              const danger = stat.isKey && stat.value <= 25;
              return (
                <div
                  key={stat.key}
                  className="rounded-xl border border-white/8 bg-white/[0.03] px-2 py-1.5"
                >
                  <div className="flex items-center justify-between text-[10px]">
                    <span className="flex items-center gap-1 truncate font-medium text-zinc-300">
                      {stat.isKey && (
                        <Shield
                          className="h-2.5 w-2.5 shrink-0"
                          style={{
                            color: danger ? "#ef4444" : genreConfig.tint,
                          }}
                        />
                      )}
                      {stat.label}
                    </span>
                    <span className="flex items-center gap-1 font-bold text-white">
                      {delta !== undefined && delta !== 0 && (
                        <span
                          className={`animate-delta rounded px-1 text-[9px] font-bold ${
                            delta > 0
                              ? "bg-emerald-500/25 text-emerald-300"
                              : "bg-red-500/25 text-red-300"
                          }`}
                        >
                          {delta > 0 ? `+${delta}` : delta}
                        </span>
                      )}
                      <span className={danger ? "text-red-400" : ""}>
                        {stat.value}
                      </span>
                    </span>
                  </div>
                  <div className="mt-1 h-1.5 w-full overflow-hidden rounded-full bg-white/10">
                    <div
                      className="h-full rounded-full transition-all duration-500"
                      style={{
                        width: `${pct}%`,
                        backgroundColor: danger
                          ? "#ef4444"
                          : stat.isKey
                          ? genreConfig.tint
                          : "rgba(255,255,255,0.65)",
                      }}
                    />
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {floatingDiff && (
          <div className="mx-auto max-w-[720px] px-3.5 pb-2.5">
            <div className="animate-delta relative flex flex-wrap items-center gap-1.5 rounded-2xl border border-white/12 bg-[#141622]/95 px-3 py-2 pr-8 shadow-xl">
              {floatingDiff.statDeltas.map((sd, idx) => {
                const pos = sd.delta > 0;
                return (
                  <span
                    key={`toast-sd-${idx}`}
                    className={`inline-flex items-center gap-1 rounded-lg px-2 py-0.5 text-[11px] font-semibold ${
                      pos
                        ? "bg-emerald-500/18 text-emerald-300"
                        : "bg-red-500/18 text-red-300"
                    }`}
                  >
                    <span>
                      {sd.label || sd.key} {pos ? `+${sd.delta}` : sd.delta}
                    </span>
                    {sd.reason && (
                      <span className="font-normal opacity-85">· {sd.reason}</span>
                    )}
                  </span>
                );
              })}

              {floatingDiff.inventoryAdd.map((item, idx) => (
                <span
                  key={`toast-inv-${idx}`}
                  className="inline-flex items-center gap-1 rounded-lg bg-amber-500/18 px-2 py-0.5 text-[11px] font-semibold text-amber-200"
                >
                  <Backpack className="h-3 w-3" />
                  Túi đồ +1 {item}
                </span>
              ))}

              {floatingDiff.inventoryRemove.map((item, idx) => (
                <span
                  key={`toast-inv-rem-${idx}`}
                  className="inline-flex items-center gap-1 rounded-lg bg-rose-500/18 px-2 py-0.5 text-[11px] font-semibold text-rose-200"
                >
                  <Backpack className="h-3 w-3" />
                  Túi đồ -1 {item}
                </span>
              ))}

              {floatingDiff.npcUpdates.map((npc, idx) => (
                <span
                  key={`toast-npc-${idx}`}
                  className="inline-flex items-center gap-1 rounded-lg bg-sky-500/18 px-2 py-0.5 text-[11px] font-semibold text-sky-200"
                >
                  <Users className="h-3 w-3" />
                  {npc.name}{" "}
                  {npc.affinityDelta >= 0
                    ? `+${npc.affinityDelta}`
                    : npc.affinityDelta}
                </span>
              ))}

              <button
                type="button"
                onClick={() => setFloatingDiff(null)}
                aria-label="Đóng thông báo chỉ số"
                className="absolute right-2 top-2 rounded-full p-1 text-zinc-400 hover:bg-white/10 hover:text-white"
              >
                <X className="h-3 w-3" />
              </button>
            </div>
          </div>
        )}
        <div
          role="progressbar"
          aria-label="Tiến độ câu chuyện"
          aria-valuemin={0}
          aria-valuemax={session.targetTurns}
          aria-valuenow={shownTurn}
          className="h-0.5 w-full bg-white/5"
        >
          <div
            className="h-full transition-[width] duration-500 motion-reduce:transition-none"
            style={{
              width: `${progressPercent}%`,
              backgroundColor: genreConfig.tint,
            }}
          />
        </div>
      </header>

      <main className="mx-auto max-w-[720px] px-4 pt-6">
        <div className="space-y-7">
          {turns.map((turn, index) => {
            const isLatest = index === turns.length - 1;
            const isFresh = turn.id === newlyAddedTurnId;
            return (
              <div
                key={turn.id}
                ref={isLatest ? latestTurnRef : undefined}
                className={`scroll-mt-36 rounded-2xl transition-all duration-700 ${
                  isFresh ? "ring-1 ring-white/20 bg-white/[0.025] p-3 -mx-3" : ""
                }`}
              >
                <NarrativeBlock
                  turn={turn}
                  tint={genreConfig.tint}
                  tintRgb={genreConfig.tintRgb}
                  isLatest={isLatest}
                />
              </div>
            );
          })}
        </div>

        {submitting && (
          <div className="mt-7 rounded-3xl border border-white/10 bg-[#12131d]/90 p-5">
            <div className="flex items-center gap-2 text-xs font-semibold text-white">
              <Sparkles
                className="h-4 w-4 animate-spin"
                style={{ color: genreConfig.tint }}
              />
              <span>Định mệnh đang chuyển dời…</span>
            </div>
            <div className="mt-3 space-y-2.5">
              <div className="fate-shimmer h-3.5 w-full rounded-full" />
              <div className="fate-shimmer h-3.5 w-11/12 rounded-full" />
              <div className="fate-shimmer h-3.5 w-4/5 rounded-full" />
            </div>
          </div>
        )}

        {error && (
          <div className="mt-5 rounded-2xl border border-red-500/35 bg-red-500/12 px-4 py-3 text-xs text-red-200">
            {error}
          </div>
        )}

        <section className="mt-8 border-t border-white/10 pt-6 pb-[calc(1.5rem+env(safe-area-inset-bottom))]">
          {session.status === "ongoing" ? (
            <div className="space-y-2.5">
              <div className="mb-1 flex items-center justify-between">
                <span className="text-[11px] font-bold uppercase tracking-wider text-zinc-400">
                  Bước đi tiếp theo của bạn
                </span>
                <span className="text-[11px] text-zinc-500">
                  Chọn 1 hoặc tự viết
                </span>
              </div>

              {(latestTurn?.choices ?? []).map((choice, idx) => (
                <button
                  key={`${latestTurn?.id}-choice-${idx}`}
                  type="button"
                  disabled={submitting}
                  onClick={() => submitAction({ choiceIndex: idx })}
                  style={{ animationDelay: `${idx * 75}ms` }}
                  className="animate-choice group flex w-full items-start gap-3 rounded-2xl border border-white/10 bg-[#13141f]/95 p-3.5 text-left transition hover:border-white/25 hover:bg-[#191b29] active:scale-[0.985] disabled:opacity-50"
                >
                  <span
                    className="mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-lg text-xs font-bold text-white"
                    style={{
                      backgroundColor: `rgba(${genreConfig.tintRgb}, 0.22)`,
                      color: genreConfig.tint,
                      border: `1px solid rgba(${genreConfig.tintRgb}, 0.4)`,
                    }}
                  >
                    {idx + 1}
                  </span>
                  <span className="text-sm leading-relaxed text-zinc-100 group-hover:text-white">
                    {choice}
                  </span>
                </button>
              ))}

              <button
                type="button"
                disabled={submitting}
                onClick={() => setCustomOpen(true)}
                className="flex w-full items-center justify-center gap-2 rounded-2xl border border-dashed border-white/20 bg-white/[0.02] px-4 py-3.5 text-xs font-semibold text-zinc-300 transition hover:border-white/35 hover:bg-white/[0.05] hover:text-white active:scale-[0.985] disabled:opacity-50"
              >
                <PenLine
                  className="h-4 w-4"
                  style={{ color: genreConfig.tint }}
                />
                <span>Tự viết hành động hoặc lời thoại…</span>
              </button>
            </div>
          ) : (
            <div
              className={`rounded-3xl border p-5 text-center ${
                session.status === "victory"
                  ? "border-emerald-500/35 bg-emerald-500/10"
                  : "border-red-500/35 bg-red-500/10"
              }`}
            >
              <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-black/35">
                {session.status === "victory" ? (
                  <Trophy className="h-6 w-6 text-emerald-400" />
                ) : (
                  <Skull className="h-6 w-6 text-red-400" />
                )}
              </div>
              <h3 className="font-novel mt-3 text-lg font-bold text-white">
                {session.status === "victory"
                  ? "Khải Hoàn — Kết Cục Trọn Vẹn"
                  : "Bi Kịch — Màn Đêm Khép Lại"}
              </h3>
              <p className="mt-1 text-xs text-zinc-300">
                Hành trình của {session.protagonist.name} dừng lại sau{" "}
                {session.turnCount} lượt nhập vai.
              </p>

              <div className="mt-4 flex flex-wrap items-center justify-center gap-2.5">
                {session.templateId && (
                  <button
                    type="button"
                    disabled={replaying}
                    onClick={handleReplay}
                    className="inline-flex items-center gap-1.5 rounded-xl px-4 py-2.5 text-xs font-bold text-white"
                    style={{ backgroundColor: genreConfig.tint }}
                  >
                    <RotateCcw className="h-3.5 w-3.5" />
                    <span>Chơi lại nhánh mới</span>
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => setNotebookOpen(true)}
                  className="inline-flex items-center gap-1.5 rounded-xl border border-white/15 bg-white/8 px-4 py-2.5 text-xs font-semibold text-white"
                >
                  <BookMarked className="h-3.5 w-3.5" />
                  <span>Xem Sổ tay</span>
                </button>
                <Link
                  to="/"
                  className="inline-flex items-center gap-1.5 rounded-xl border border-white/15 bg-black/30 px-4 py-2.5 text-xs font-semibold text-zinc-200"
                >
                  <span>Về Khám phá</span>
                </Link>
              </div>
            </div>
          )}
        </section>
      </main>

      <NotebookSheet
        open={notebookOpen}
        session={session}
        onClose={() => setNotebookOpen(false)}
      />

      <CustomActionSheet
        open={customOpen}
        tint={genreConfig.tint}
        tintRgb={genreConfig.tintRgb}
        submitting={submitting}
        onClose={() => setCustomOpen(false)}
        onSubmit={(customText) => submitAction({ customText })}
      />

      <AiSettingsModal
        open={aiModalOpen}
        onClose={() => setAiModalOpen(false)}
        onUpdated={(next) => setCurrentAiMode(next.aiMode)}
      />
    </div>
  );
}
