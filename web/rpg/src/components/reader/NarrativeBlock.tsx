"use client";

import React, { useState } from "react";
import { Backpack, Footprints, Info, Users } from "lucide-react";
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

  // Chip đang mở lý do (mỗi lượt chỉ mở một chip một lúc).
  const [openChip, setOpenChip] = useState<string | null>(null);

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
        <div className="mt-4 flex flex-wrap gap-x-1.5 gap-y-3">
          {turn.stateDiff.statDeltas.map((sd, idx) => {
            const positive = sd.delta > 0;
            const chipId = `sd-${idx}`;
            const label = `${sd.label || sd.key} ${positive ? `+${sd.delta}` : sd.delta}`;
            return (
              <DiffChip
                key={chipId}
                chipId={chipId}
                panelId={`${turn.id}-why`}
                detail={sd.reason}
                openChip={openChip}
                onToggle={setOpenChip}
                className={
                  positive
                    ? "border-emerald-500/30 bg-emerald-500/12 text-emerald-300 hover:bg-emerald-500/20"
                    : "border-red-500/30 bg-red-500/12 text-red-300 hover:bg-red-500/20"
                }
                fontClass="font-semibold"
              >
                <span>{label}</span>
              </DiffChip>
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
          {turn.stateDiff.npcUpdates.map((npc, idx) => {
            const chipId = `npc-${idx}`;
            return (
              <DiffChip
                key={chipId}
                chipId={chipId}
                panelId={`${turn.id}-why`}
                detail={npc.statusNote}
                hint="Bấm để xem trạng thái NPC"
                openChip={openChip}
                onToggle={setOpenChip}
                className="border-sky-500/30 bg-sky-500/10 text-sky-200 hover:bg-sky-500/18"
                fontClass="font-medium"
              >
                <Users className="h-3 w-3" />
                <span>
                  {npc.name}{" "}
                  {npc.affinityDelta >= 0
                    ? `+${npc.affinityDelta}`
                    : npc.affinityDelta}
                </span>
              </DiffChip>
            );
          })}
        </div>
      )}

      {hasDiff && turn.stateDiff && openChip && (
        <DiffReason
          id={`${turn.id}-why`}
          text={resolveChipDetail(turn.stateDiff, openChip)}
        />
      )}
    </article>
  );
}

function resolveChipDetail(
  diff: NonNullable<StoryTurnDTO["stateDiff"]>,
  chipId: string
): { title: string; body: string } | null {
  const [kind, rawIdx] = chipId.split("-");
  const idx = Number(rawIdx);
  if (kind === "sd") {
    const sd = diff.statDeltas[idx];
    if (!sd || !sd.reason) return null;
    const delta = sd.delta > 0 ? `+${sd.delta}` : `${sd.delta}`;
    const range =
      sd.previousValue != null && sd.newValue != null
        ? ` (${sd.previousValue} → ${sd.newValue})`
        : "";
    return { title: `${sd.label || sd.key} ${delta}${range}`, body: sd.reason };
  }
  if (kind === "npc") {
    const npc = diff.npcUpdates[idx];
    if (!npc || !npc.statusNote) return null;
    const delta = npc.affinityDelta >= 0 ? `+${npc.affinityDelta}` : `${npc.affinityDelta}`;
    return { title: `${npc.name} · hảo cảm ${delta} — trạng thái`, body: npc.statusNote };
  }
  return null;
}

interface DiffChipProps {
  chipId: string;
  panelId: string;
  detail: string | undefined;
  /** Gợi ý (title) của nút; mặc định nói về lý do thay đổi chỉ số. */
  hint?: string;
  openChip: string | null;
  onToggle: (next: string | null) => void;
  className: string;
  fontClass: string;
  children: React.ReactNode;
}

/** Chip thay đổi chỉ số / hảo cảm. Có lý do thì bấm được để xem, không có thì chỉ hiển thị. */
function DiffChip({
  chipId,
  panelId,
  detail,
  hint = "Bấm để xem lý do",
  openChip,
  onToggle,
  className,
  fontClass,
  children,
}: DiffChipProps) {
  const base = `inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] ${fontClass} ${className}`;
  if (!detail || !detail.trim()) {
    return <span className={base}>{children}</span>;
  }
  const open = openChip === chipId;
  return (
    <button
      type="button"
      onClick={() => onToggle(open ? null : chipId)}
      aria-expanded={open}
      aria-controls={panelId}
      title={hint}
      className={`${base} relative cursor-pointer transition-colors duration-150 motion-reduce:transition-none before:absolute before:-inset-y-[11px] before:inset-x-0 before:content-[''] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-white/60 ${
        open ? "ring-1 ring-white/40" : ""
      }`}
    >
      {children}
      <Info className="h-3 w-3 opacity-70" aria-hidden="true" />
    </button>
  );
}

function DiffReason({
  id,
  text,
}: {
  id: string;
  text: { title: string; body: string } | null;
}) {
  if (!text) return null;
  return (
    <div
      id={id}
      role="note"
      className="mt-3 rounded-xl border border-white/10 bg-white/[0.04] px-3 py-2 text-xs leading-relaxed text-zinc-300"
    >
      <span className="font-semibold text-white">{text.title}:</span> {text.body}
    </div>
  );
}
