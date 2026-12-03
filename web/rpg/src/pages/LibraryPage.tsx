import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  BookOpen,
  Clock,
  Loader2,
  Play,
  RotateCcw,
  Shield,
  Skull,
  Sparkles,
  Trash2,
  Trophy,
} from "lucide-react";
import { BottomNav } from "@/components/BottomNav";
import { UserMenu } from "@/components/UserMenu";
import { rpgFetch } from "@/lib/api";
import { getGenreConfig } from "@/lib/genres";
import type { GameStatus, PlaySessionDTO } from "@/lib/types";

type StatusFilter = "all" | GameStatus;

function formatRelativeTime(timestamp: number): string {
  const diffSec = Math.max(1, Math.floor((Date.now() - timestamp) / 1000));
  if (diffSec < 60) return "Vừa xong";
  const diffMin = Math.floor(diffSec / 60);
  if (diffMin < 60) return `${diffMin} phút trước`;
  const diffHour = Math.floor(diffMin / 60);
  if (diffHour < 24) return `${diffHour} giờ trước`;
  const diffDay = Math.floor(diffHour / 24);
  return `${diffDay} ngày trước`;
}

export function LibraryPage() {
  const navigate = useNavigate();
  const [sessions, setSessions] = useState<PlaySessionDTO[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState<StatusFilter>("all");
  const [busyId, setBusyId] = useState<string | null>(null);

  useEffect(() => {
    rpgFetch<{ sessions?: PlaySessionDTO[] }>("/sessions")
      .then((data) => {
        setSessions(Array.isArray(data.sessions) ? data.sessions : []);
      })
      .catch((err) => {
        setError(err instanceof Error ? err.message : "Không thể tải tủ truyện.");
      })
      .finally(() => setLoading(false));
  }, []);

  const filtered = useMemo(() => {
    if (filter === "all") return sessions;
    return sessions.filter((s) => s.status === filter);
  }, [sessions, filter]);

  async function handleDelete(sessionId: string) {
    setBusyId(sessionId);
    setError(null);
    try {
      await rpgFetch(`/sessions/${sessionId}`, { method: "DELETE" });
      setSessions((prev) => prev.filter((s) => s.id !== sessionId));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Không thể xóa phiên truyện.");
    } finally {
      setBusyId(null);
    }
  }

  async function handleReplay(session: PlaySessionDTO) {
    if (!session.templateId) return;
    setBusyId(session.id);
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
        err instanceof Error ? err.message : "Không thể chơi lại truyện này."
      );
    } finally {
      setBusyId(null);
    }
  }

  const tabs: { id: StatusFilter; label: string }[] = [
    { id: "all", label: `Tất cả (${sessions.length})` },
    {
      id: "ongoing",
      label: `Đang diễn ra (${sessions.filter((s) => s.status === "ongoing").length})`,
    },
    {
      id: "victory",
      label: `Hoàn thành (${sessions.filter((s) => s.status === "victory").length})`,
    },
    {
      id: "bad_ending",
      label: `Bi kịch (${sessions.filter((s) => s.status === "bad_ending").length})`,
    },
  ];

  return (
    <div className="genre-ambient min-h-dvh pb-28">
      <main className="mx-auto max-w-[720px] px-4 pt-5">
        <header className="flex items-start justify-between gap-3">
          <div>
            <h1 className="font-novel text-xl font-bold text-white">
              Tủ Truyện Của Bạn
            </h1>
            <p className="mt-1 text-xs text-zinc-400">
              Mọi tuyến nhập vai, chỉ số nhân vật và nhật ký hành trình đều được tự động lưu lại.
            </p>
          </div>
          <UserMenu />
        </header>

        <div className="no-scrollbar -mx-4 mt-4 flex gap-2 overflow-x-auto px-4 pb-1">
          {tabs.map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => setFilter(tab.id)}
              className={`shrink-0 rounded-full border px-3.5 py-1.5 text-xs font-semibold transition ${
                filter === tab.id
                  ? "border-emerald-400/50 bg-emerald-500/20 text-white"
                  : "border-white/10 bg-white/[0.03] text-zinc-400 hover:text-zinc-200"
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>

        {error && (
          <div className="mt-4 rounded-2xl border border-red-500/35 bg-red-500/12 px-4 py-3 text-xs text-red-200">
            {error}
          </div>
        )}

        <div className="mt-5 space-y-3.5">
          {loading ? (
            <div className="flex items-center justify-center py-16 text-zinc-400">
              <Loader2 className="h-5 w-5 animate-spin" />
            </div>
          ) : filtered.length === 0 ? (
            <div className="rounded-3xl border border-white/10 bg-[#11121a]/80 px-6 py-12 text-center">
              <BookOpen className="mx-auto h-9 w-9 text-zinc-500" />
              <p className="mt-3 text-sm font-semibold text-zinc-200">
                {sessions.length === 0
                  ? "Tủ truyện của bạn đang trống"
                  : "Chưa có tuyến truyện nào ở mục này"}
              </p>
              <p className="mt-1 text-xs text-zinc-400">
                Chọn một tác phẩm ở trang Khám phá hoặc tự tạo thế giới riêng để bắt đầu!
              </p>
              <div className="mt-4 flex items-center justify-center gap-2.5">
                <Link
                  to="/"
                  className="rounded-xl bg-emerald-500 px-4 py-2 text-xs font-bold text-white"
                >
                  Khám phá truyện
                </Link>
                <Link
                  to="/create"
                  className="inline-flex items-center gap-1 rounded-xl border border-white/15 bg-white/5 px-4 py-2 text-xs font-semibold text-zinc-200"
                >
                  <Sparkles className="h-3.5 w-3.5" />
                  <span>Tự tạo</span>
                </Link>
              </div>
            </div>
          ) : (
            filtered.map((session) => {
              const g = getGenreConfig(session.genre);
              const isBusy = busyId === session.id;
              return (
                <article
                  key={session.id}
                  className="rounded-3xl border border-white/10 bg-[#11121a]/95 p-4 transition hover:border-white/20"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span
                          className="rounded-full px-2.5 py-0.5 text-[10px] font-semibold"
                          style={{
                            backgroundColor: `rgba(${g.tintRgb}, 0.18)`,
                            color: g.tint,
                          }}
                        >
                          {g.shortName}
                        </span>
                        {session.status === "ongoing" && (
                          <span className="rounded-full bg-white/8 px-2 py-0.5 text-[10px] font-medium text-zinc-300">
                            Đang diễn ra · Lượt{" "}
                            {Math.min(session.turnCount, session.targetTurns)}/
                            {session.targetTurns}
                          </span>
                        )}
                        {session.status === "victory" && (
                          <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/20 px-2 py-0.5 text-[10px] font-semibold text-emerald-300">
                            <Trophy className="h-3 w-3" />
                            Hoàn thành
                          </span>
                        )}
                        {session.status === "bad_ending" && (
                          <span className="inline-flex items-center gap-1 rounded-full bg-red-500/20 px-2 py-0.5 text-[10px] font-semibold text-red-300">
                            <Skull className="h-3 w-3" />
                            Kết cục bi kịch
                          </span>
                        )}
                      </div>

                      <h2 className="font-novel mt-2 text-base font-bold text-white">
                        {session.title}
                      </h2>
                      <p className="mt-0.5 text-xs text-zinc-400">
                        {session.protagonist.name} · {session.protagonist.role}
                      </p>
                    </div>

                    <span className="inline-flex shrink-0 items-center gap-1 text-[11px] text-zinc-500">
                      <Clock className="h-3 w-3" />
                      {formatRelativeTime(session.updatedAt)}
                    </span>
                  </div>

                  <div className="mt-3 grid grid-cols-3 gap-2">
                    {session.stats.map((stat) => (
                      <div
                        key={stat.key}
                        className="rounded-xl border border-white/6 bg-black/30 px-2.5 py-1.5"
                      >
                        <div className="flex items-center justify-between text-[10px]">
                          <span className="flex items-center gap-1 truncate text-zinc-400">
                            {stat.isKey && (
                              <Shield
                                className="h-2.5 w-2.5 shrink-0"
                                style={{ color: g.tint }}
                              />
                            )}
                            {stat.label}
                          </span>
                          <span className="font-semibold text-zinc-200">
                            {stat.value}
                          </span>
                        </div>
                        <div className="mt-1 h-1 w-full overflow-hidden rounded-full bg-white/10">
                          <div
                            className="h-full rounded-full"
                            style={{
                              width: `${Math.round((stat.value / stat.max) * 100)}%`,
                              backgroundColor: stat.isKey
                                ? g.tint
                                : "rgba(255,255,255,0.6)",
                            }}
                          />
                        </div>
                      </div>
                    ))}
                  </div>

                  <div className="mt-3.5 flex items-center gap-2">
                    <Link
                      to={`/play/${session.id}`}
                      className="flex flex-1 items-center justify-center gap-1.5 rounded-xl px-3 py-2.5 text-xs font-bold text-white transition active:scale-[0.98]"
                      style={{ backgroundColor: g.tint }}
                    >
                      <Play className="h-3.5 w-3.5" />
                      <span>
                        {session.status === "ongoing"
                          ? "Chơi tiếp"
                          : "Đọc lại hành trình"}
                      </span>
                    </Link>

                    {session.templateId && (
                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={() => handleReplay(session)}
                        title="Chơi lại từ đầu"
                        className="inline-flex items-center justify-center gap-1 rounded-xl border border-white/10 bg-white/5 px-3 py-2.5 text-xs font-semibold text-zinc-200 transition hover:bg-white/10 disabled:opacity-50"
                      >
                        <RotateCcw className="h-3.5 w-3.5" />
                        <span className="hidden sm:inline">Chơi lại</span>
                      </button>
                    )}

                    <button
                      type="button"
                      disabled={isBusy}
                      onClick={() => handleDelete(session.id)}
                      title="Xóa tuyến truyện này"
                      aria-label={`Xóa ${session.title}`}
                      className="inline-flex items-center justify-center rounded-xl border border-white/10 bg-white/5 px-3 py-2.5 text-zinc-400 transition hover:border-red-500/40 hover:bg-red-500/15 hover:text-red-300 disabled:opacity-50"
                    >
                      {isBusy ? (
                        <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      ) : (
                        <Trash2 className="h-3.5 w-3.5" />
                      )}
                    </button>
                  </div>
                </article>
              );
            })
          )}
        </div>
      </main>

      <BottomNav />
    </div>
  );
}
