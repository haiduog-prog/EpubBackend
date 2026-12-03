"use client";

import { useState } from "react";
import {
  Backpack,
  Brain,
  HeartHandshake,
  Shield,
  User,
  X,
} from "lucide-react";
import { getGenreConfig } from "@/lib/genres";
import { useEscapeKey } from "@/lib/use-escape-key";
import type { PlaySessionDTO } from "@/lib/types";

interface NotebookSheetProps {
  open: boolean;
  session: PlaySessionDTO;
  onClose: () => void;
}

type NotebookTab = "stats" | "inventory" | "npcs" | "memory";

function getAffinityMeta(affinity: number): { label: string; color: string } {
  if (affinity >= 50) return { label: "Tin cậy sâu sắc", color: "#10b981" };
  if (affinity >= 20) return { label: "Thiện cảm", color: "#34d399" };
  if (affinity > -15) return { label: "Trung lập", color: "#a1a4b5" };
  if (affinity > -45) return { label: "Dè chừng / Bất mãn", color: "#f59e0b" };
  return { label: "Thù địch", color: "#ef4444" };
}

export function NotebookSheet({ open, session, onClose }: NotebookSheetProps) {
  const [tab, setTab] = useState<NotebookTab>("stats");

  useEscapeKey(open, onClose);

  if (!open) return null;

  const genreConfig = getGenreConfig(session.genre);

  const tabs: { id: NotebookTab; label: string; icon: typeof User; count?: number }[] = [
    { id: "stats", label: "Chỉ số", icon: User },
    { id: "inventory", label: "Túi đồ", icon: Backpack, count: session.inventory.length },
    { id: "npcs", label: "NPC", icon: HeartHandshake, count: session.npcs.length },
    { id: "memory", label: "Ký ức", icon: Brain },
  ];

  return (
    <div
      className="fixed inset-0 z-50 flex items-end justify-center bg-black/75 backdrop-blur-sm sm:items-center"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Sổ tay nhân vật"
        onClick={(e) => e.stopPropagation()}
        className="flex max-h-[86dvh] w-full max-w-[640px] flex-col overflow-hidden rounded-t-3xl border border-white/12 bg-[#10111a] shadow-2xl sm:rounded-3xl"
      >
        {/* Header */}
        <div className="flex items-center justify-between border-b border-white/8 px-5 py-4">
          <div>
            <h2 className="text-base font-bold text-white">Sổ Tay Nhân Vật</h2>
            <p className="text-[11px] text-zinc-400">
              {session.protagonist.name} · Lượt {session.turnCount}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Đóng sổ tay"
            className="flex h-9 w-9 items-center justify-center rounded-full bg-white/8 text-zinc-300 hover:bg-white/15 hover:text-white"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {/* 4 Tabs */}
        <div className="grid grid-cols-4 gap-1 border-b border-white/8 bg-black/25 p-1.5">
          {tabs.map((item) => {
            const Icon = item.icon;
            const active = tab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => setTab(item.id)}
                className={`flex flex-col items-center justify-center gap-1 rounded-xl py-2 text-[11px] font-semibold transition ${
                  active ? "text-white" : "text-zinc-400 hover:text-zinc-200"
                }`}
                style={
                  active
                    ? {
                        backgroundColor: `rgba(${genreConfig.tintRgb}, 0.18)`,
                        border: `1px solid rgba(${genreConfig.tintRgb}, 0.45)`,
                      }
                    : { border: "1px solid transparent" }
                }
              >
                <Icon
                  className="h-4 w-4"
                  style={active ? { color: genreConfig.tint } : undefined}
                />
                <span>
                  {item.label}
                  {item.count !== undefined ? ` (${item.count})` : ""}
                </span>
              </button>
            );
          })}
        </div>

        {/* Nội dung Tab */}
        <div className="flex-1 overflow-y-auto p-5 pb-[calc(1.5rem+env(safe-area-inset-bottom))]">
          {tab === "stats" && (
            <div className="space-y-4">
              {/* 3 thanh chỉ số */}
              <div className="space-y-3">
                {session.stats.map((stat) => {
                  const pct = Math.round((stat.value / stat.max) * 100);
                  const danger = stat.isKey && stat.value <= 25;
                  return (
                    <div
                      key={stat.key}
                      className="rounded-2xl border border-white/8 bg-white/[0.03] p-3.5"
                    >
                      <div className="flex items-center justify-between text-xs">
                        <span className="flex items-center gap-1.5 font-semibold text-white">
                          {stat.isKey && (
                            <Shield
                              className="h-3.5 w-3.5"
                              style={{
                                color: danger ? "#ef4444" : genreConfig.tint,
                              }}
                            />
                          )}
                          {stat.label}
                          {stat.isKey && (
                            <span className="rounded-full bg-white/10 px-1.5 py-0.5 text-[10px] font-normal text-zinc-300">
                              Sinh tử
                            </span>
                          )}
                        </span>
                        <span
                          className={`font-bold ${
                            danger ? "text-red-400" : "text-white"
                          }`}
                        >
                          {stat.value} / {stat.max}
                        </span>
                      </div>
                      <div className="mt-2 h-2 w-full overflow-hidden rounded-full bg-white/10">
                        <div
                          className="h-full rounded-full transition-all duration-500"
                          style={{
                            width: `${pct}%`,
                            backgroundColor: danger
                              ? "#ef4444"
                              : stat.isKey
                              ? genreConfig.tint
                              : "rgba(255,255,255,0.75)",
                          }}
                        />
                      </div>
                    </div>
                  );
                })}
              </div>

              {/* Hồ sơ nhân vật */}
              <div className="rounded-2xl border border-white/8 bg-white/[0.02] p-4 space-y-2 text-xs">
                <div className="text-[11px] font-bold uppercase tracking-wider text-zinc-400">
                  Hồ Sơ Nhân Vật
                </div>
                <p className="text-zinc-200">
                  <span className="text-zinc-500">Họ tên:</span>{" "}
                  <strong className="text-white">{session.protagonist.name}</strong>
                </p>
                <p className="text-zinc-200">
                  <span className="text-zinc-500">Thân phận:</span>{" "}
                  {session.protagonist.role}
                </p>
                <p className="text-zinc-200">
                  <span className="text-zinc-500">Tính cách:</span>{" "}
                  {session.protagonist.personality}
                </p>
                <p className="text-zinc-200">
                  <span className="text-zinc-500">Điểm yếu:</span>{" "}
                  <span className="text-amber-200/90">{session.protagonist.flaw}</span>
                </p>
              </div>
            </div>
          )}

          {tab === "inventory" && (
            <div className="space-y-2.5">
              {session.inventory.length === 0 ? (
                <p className="py-8 text-center text-xs text-zinc-400">
                  Túi đồ của bạn hiện đang trống.
                </p>
              ) : (
                session.inventory.map((item, idx) => (
                  <div
                    key={`${item}-${idx}`}
                    className="flex items-center gap-3 rounded-2xl border border-white/8 bg-white/[0.03] px-4 py-3"
                  >
                    <div
                      className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl"
                      style={{
                        backgroundColor: `rgba(${genreConfig.tintRgb}, 0.16)`,
                        color: genreConfig.tint,
                      }}
                    >
                      <Backpack className="h-4 w-4" />
                    </div>
                    <span className="text-sm font-medium text-zinc-100">
                      {item}
                    </span>
                  </div>
                ))
              )}
            </div>
          )}

          {tab === "npcs" && (
            <div className="space-y-3">
              {session.npcs.length === 0 ? (
                <p className="py-8 text-center text-xs text-zinc-400">
                  Bạn chưa ghi nhận mối quan hệ nổi bật nào.
                </p>
              ) : (
                session.npcs.map((npc) => {
                  const meta = getAffinityMeta(npc.affinity);
                  const normalizedBar = Math.round(((npc.affinity + 100) / 200) * 100);
                  return (
                    <div
                      key={npc.name}
                      className="rounded-2xl border border-white/8 bg-white/[0.03] p-4"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <h3 className="text-sm font-bold text-white">
                            {npc.name}
                          </h3>
                          <p className="text-[11px] text-zinc-400">{npc.role}</p>
                        </div>
                        <span
                          className="rounded-full px-2.5 py-0.5 text-[10px] font-semibold"
                          style={{
                            backgroundColor: `${meta.color}22`,
                            color: meta.color,
                          }}
                        >
                          {meta.label} ({npc.affinity > 0 ? `+${npc.affinity}` : npc.affinity})
                        </span>
                      </div>

                      <div className="mt-2.5 h-1.5 w-full overflow-hidden rounded-full bg-white/10">
                        <div
                          className="h-full rounded-full transition-all"
                          style={{
                            width: `${normalizedBar}%`,
                            backgroundColor: meta.color,
                          }}
                        />
                      </div>

                      {npc.statusNote && (
                        <p className="mt-2.5 text-xs leading-relaxed text-zinc-300">
                          {npc.statusNote}
                        </p>
                      )}
                    </div>
                  );
                })
              )}
            </div>
          )}

          {tab === "memory" && (
            <div className="space-y-4">
              <div className="rounded-2xl border border-white/8 bg-white/[0.03] p-4">
                <div className="mb-2 flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-zinc-400">
                  <Brain
                    className="h-3.5 w-3.5"
                    style={{ color: genreConfig.tint }}
                  />
                  <span>Tóm Tắt Ký Ức Cốt Truyện</span>
                </div>
                <p className="font-novel whitespace-pre-line text-sm leading-relaxed text-zinc-200">
                  {session.memorySummary ||
                    "Câu chuyện vừa mới mở màn, chưa có sự kiện dài hạn nào được ghi chép."}
                </p>
              </div>
              <p className="text-[11px] leading-relaxed text-zinc-500">
                Ký ức này tự động được AI nén lại sau mỗi lượt chơi để giữ mạch truyện nhất quán ngay cả khi bạn chơi đến hàng chục chương.
              </p>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
