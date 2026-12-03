"use client";

import React from "react";
import { Backpack, Footprints, Users } from "lucide-react";
import type { StoryTurnDTO } from "@/lib/types";

interface NarrativeBlockProps {
  turn: StoryTurnDTO;
  tint: string;
  tintRgb: string;
  isLatest: boolean;
}

function renderParagraphWithSpeech(paragraph: string): React.ReactNode[] {
  // Tách lời thoại trong dấu ngoặc kép cong “...” hoặc ngoặc kép thẳng "..."
  const parts = paragraph.split(/(“[^”]+”|"[^"]+")/g);
  return parts.map((part, idx) => {
    if (
      (part.startsWith("“") && part.endsWith("”")) ||
      (part.startsWith('"') && part.endsWith('"'))
    ) {
      return (
        <span key={idx} className="speech">
          {part}
        </span>
      );
    }
    return <React.Fragment key={idx}>{part}</React.Fragment>;
  });
}

export function NarrativeBlock({
  turn,
  tint,
  tintRgb,
  isLatest,
}: NarrativeBlockProps) {
  const paragraphs = turn.narrative
    .split(/\n{2,}/)
    .map((p) => p.trim())
    .filter(Boolean);

  const hasDiff =
    turn.stateDiff &&
    (turn.stateDiff.statDeltas.length > 0 ||
      turn.stateDiff.inventoryAdd.length > 0 ||
      turn.stateDiff.inventoryRemove.length > 0 ||
      turn.stateDiff.npcUpdates.length > 0);

  return (
    <article
      className={`scroll-mt-32 ${
        turn.turnNumber > 1 ? "border-t border-white/8 pt-6" : ""
      }`}
    >
      {/* Nhật ký hành động người chơi đã chọn ở lượt này */}
      {turn.userAction && (
        <div
          className="mb-5 rounded-2xl border px-3.5 py-2.5 text-xs leading-relaxed"
          style={{
            backgroundColor: `rgba(${tintRgb}, 0.09)`,
            borderColor: `rgba(${tintRgb}, 0.28)`,
          }}
        >
          <div className="mb-1 flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-wider opacity-85" style={{ color: tint }}>
            <Footprints className="h-3 w-3" />
            <span>Hành động của bạn · Lượt {turn.turnNumber}</span>
          </div>
          <p className="text-zinc-100">{turn.userAction}</p>
        </div>
      )}

      {/* Tiêu đề chương nếu chuyển cảnh */}
      {turn.chapterTitle && (
        <div className="mb-4 flex items-center gap-3">
          <div
            className="h-px flex-1"
            style={{
              background: `linear-gradient(to right, transparent, rgba(${tintRgb}, 0.5))`,
            }}
          />
          <h2
            className="font-novel text-center text-sm font-bold uppercase tracking-wider"
            style={{ color: tint }}
          >
            {turn.chapterTitle}
          </h2>
          <div
            className="h-px flex-1"
            style={{
              background: `linear-gradient(to left, transparent, rgba(${tintRgb}, 0.5))`,
            }}
          />
        </div>
      )}

      {/* Nội dung văn bản truyện */}
      <div
        className={`font-novel space-y-4 text-[16px] leading-[1.85] sm:text-[17px] ${
          isLatest ? "text-zinc-100" : "text-zinc-300/90"
        }`}
      >
        {paragraphs.map((para, idx) => (
          <p key={idx}>{renderParagraphWithSpeech(para)}</p>
        ))}
      </div>

      {/* Ghi nhận thay đổi chỉ số / vật phẩm / NPC của lượt */}
      {hasDiff && turn.stateDiff && (
        <div className="mt-4 flex flex-wrap gap-1.5">
          {turn.stateDiff.statDeltas.map((sd, idx) => {
            const positive = sd.delta > 0;
            return (
              <span
                key={`sd-${idx}`}
                className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${
                  positive
                    ? "border-emerald-500/30 bg-emerald-500/12 text-emerald-300"
                    : "border-red-500/30 bg-red-500/12 text-red-300"
                }`}
              >
                <span>
                  {sd.label || sd.key} {positive ? `+${sd.delta}` : sd.delta}
                </span>
              </span>
            );
          })}
          {turn.stateDiff.inventoryAdd.map((item, idx) => (
            <span
              key={`inv-add-${idx}`}
              className="inline-flex items-center gap-1 rounded-full border border-amber-500/30 bg-amber-500/12 px-2.5 py-0.5 text-[11px] font-medium text-amber-200"
            >
              <Backpack className="h-3 w-3" />+{item}
            </span>
          ))}
          {turn.stateDiff.inventoryRemove.map((item, idx) => (
            <span
              key={`inv-rem-${idx}`}
              className="inline-flex items-center gap-1 rounded-full border border-rose-500/30 bg-rose-500/12 px-2.5 py-0.5 text-[11px] font-medium text-rose-200"
            >
              <Backpack className="h-3 w-3" />-{item}
            </span>
          ))}
          {turn.stateDiff.npcUpdates.map((npc, idx) => (
            <span
              key={`npc-${idx}`}
              className="inline-flex items-center gap-1 rounded-full border border-sky-500/30 bg-sky-500/10 px-2.5 py-0.5 text-[11px] font-medium text-sky-200"
            >
              <Users className="h-3 w-3" />
              {npc.name}{" "}
              {npc.affinityDelta >= 0
                ? `+${npc.affinityDelta}`
                : npc.affinityDelta}
            </span>
          ))}
        </div>
      )}
    </article>
  );
}
