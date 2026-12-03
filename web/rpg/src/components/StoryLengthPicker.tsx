import type { StoryLength } from "@/lib/types";

const OPTIONS: { value: StoryLength; label: string; turns: number }[] = [
  { value: "short", label: "Ngắn", turns: 15 },
  { value: "medium", label: "Vừa", turns: 30 },
  { value: "long", label: "Dài", turns: 50 },
];

interface StoryLengthPickerProps {
  value: StoryLength;
  onChange: (value: StoryLength) => void;
  disabled?: boolean;
}

/** Chọn độ dài truyện: số lượt quyết định nhịp các hồi và lúc truyện phải kết. */
export function StoryLengthPicker({ value, onChange, disabled }: StoryLengthPickerProps) {
  return (
    <div
      role="radiogroup"
      aria-label="Độ dài truyện"
      className="grid grid-cols-3 gap-2 rounded-2xl border border-white/8 bg-black/30 p-1"
    >
      {OPTIONS.map((opt) => {
        const active = value === opt.value;
        return (
          <button
            key={opt.value}
            type="button"
            role="radio"
            aria-checked={active}
            disabled={disabled}
            onClick={() => onChange(opt.value)}
            className={`flex min-h-11 flex-col items-center justify-center rounded-xl px-2 py-2 text-xs font-semibold transition disabled:opacity-60 ${
              active ? "bg-white/12 text-white shadow-sm" : "text-zinc-400 hover:text-zinc-200"
            }`}
          >
            <span>{opt.label}</span>
            <span className="mt-0.5 text-[11px] font-normal text-zinc-400">{opt.turns} lượt</span>
          </button>
        );
      })}
    </div>
  );
}
