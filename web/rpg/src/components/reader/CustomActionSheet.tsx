"use client";

import { useEffect, useRef, useState } from "react";
import { Loader2, Send, Sparkles, X } from "lucide-react";
import { useEscapeKey } from "@/lib/use-escape-key";

interface CustomActionSheetProps {
  open: boolean;
  tint: string;
  tintRgb: string;
  submitting: boolean;
  onClose: () => void;
  onSubmit: (text: string) => Promise<boolean>;
}

const MAX_CHARS = 500;

export function CustomActionSheet({
  open,
  tint,
  tintRgb,
  submitting,
  onClose,
  onSubmit,
}: CustomActionSheetProps) {
  const [text, setText] = useState("");
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);

  useEscapeKey(open, onClose);

  useEffect(() => {
    if (open) {
      setTimeout(() => textareaRef.current?.focus(), 60);
    }
  }, [open]);

  if (!open) return null;

  const trimmed = text.trim();
  const canSend = trimmed.length > 0 && !submitting;

  async function handleSend() {
    if (!canSend) return;
    const ok = await onSubmit(trimmed);
    if (ok) {
      setText("");
    }
  }

  function handleKeyDown(e: React.KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-end justify-center bg-black/75 backdrop-blur-sm sm:items-center"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Tự viết hành động hoặc lời thoại"
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-[640px] rounded-t-3xl border border-white/12 bg-[#11121a] p-5 pb-[calc(1.25rem+env(safe-area-inset-bottom))] shadow-2xl sm:rounded-3xl"
      >
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Sparkles className="h-4 w-4" style={{ color: tint }} />
            <h2 className="text-sm font-bold text-white">
              Tự viết hành động hoặc lời thoại
            </h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Đóng"
            className="flex h-8 w-8 items-center justify-center rounded-full bg-white/8 text-zinc-300 hover:bg-white/15"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <p className="mt-1.5 text-xs text-zinc-400">
          Bạn có thể kết hợp hành động, dùng vật phẩm trong túi đồ hoặc nói thẳng câu thoại trong dấu ngoặc kép.
        </p>

        <textarea
          ref={textareaRef}
          rows={4}
          maxLength={MAX_CHARS}
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={handleKeyDown}
          placeholder='VD: Tôi rút vật trong túi ra giơ lên và nói nhỏ: “Tôi biết bí mật mà anh đang giấu…”'
          className="mt-3 w-full resize-none rounded-2xl border border-white/12 bg-black/40 p-3.5 text-sm leading-relaxed text-white placeholder:text-zinc-500 focus:border-white/30 focus:outline-none"
        />

        <div className="mt-2.5 flex items-center justify-between">
          <span className="text-[11px] text-zinc-400">
            Nhấn <kbd className="rounded bg-white/10 px-1.5 py-0.5 text-[10px]">Enter</kbd> để gửi ·{" "}
            <span className={text.length > 450 ? "text-amber-300" : ""}>
              {text.length}/{MAX_CHARS}
            </span>
          </span>

          <button
            type="button"
            onClick={handleSend}
            disabled={!canSend}
            className="inline-flex items-center gap-1.5 rounded-xl px-4 py-2.5 text-xs font-bold text-white transition active:scale-95 disabled:opacity-45"
            style={{
              backgroundColor: tint,
              boxShadow: `0 8px 22px -6px rgba(${tintRgb}, 0.6)`,
            }}
          >
            {submitting ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Send className="h-3.5 w-3.5" />
            )}
            <span>Thực hiện</span>
          </button>
        </div>
      </div>
    </div>
  );
}
