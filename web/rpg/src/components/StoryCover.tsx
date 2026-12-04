"use client";

import { useState } from "react";
import { Eye } from "lucide-react";
import { getGenreConfig } from "@/lib/genres";
import type { CoverStyle, GenreId } from "@/lib/types";

interface StoryCoverProps {
  title: string;
  genre: GenreId;
  coverStyle: CoverStyle;
  readCount?: number;
  compact?: boolean;
  className?: string;
}

function MotifSvg({
  motif,
  accent,
}: {
  motif: CoverStyle["motif"];
  accent: string;
}) {
  switch (motif) {
    case "lantern":
      return (
        <svg viewBox="0 0 120 120" className="h-24 w-24 opacity-30" fill="none">
          <line x1="60" y1="6" x2="60" y2="24" stroke={accent} strokeWidth="2" />
          <rect
            x="38"
            y="24"
            width="44"
            height="62"
            rx="18"
            stroke={accent}
            strokeWidth="2"
            fill={accent}
            fillOpacity="0.12"
          />
          <line x1="60" y1="24" x2="60" y2="86" stroke={accent} strokeWidth="1.2" />
          <line x1="42" y1="55" x2="78" y2="55" stroke={accent} strokeWidth="1.2" />
          <line x1="54" y1="86" x2="54" y2="108" stroke={accent} strokeWidth="1.5" />
          <line x1="60" y1="86" x2="60" y2="112" stroke={accent} strokeWidth="1.5" />
          <line x1="66" y1="86" x2="66" y2="108" stroke={accent} strokeWidth="1.5" />
        </svg>
      );
    case "blood_moon":
      return (
        <svg viewBox="0 0 120 120" className="h-24 w-24 opacity-35" fill="none">
          <circle cx="62" cy="48" r="28" fill={accent} fillOpacity="0.22" stroke={accent} strokeWidth="2" />
          <path d="M12 96 Q40 72 68 86 T112 78" stroke={accent} strokeWidth="2" />
          <path d="M18 104 Q50 86 84 96 T114 92" stroke={accent} strokeWidth="1.2" opacity="0.6" />
        </svg>
      );
    case "mirror":
      return (
        <svg viewBox="0 0 120 120" className="h-24 w-24 opacity-35" fill="none">
          <ellipse cx="60" cy="54" rx="28" ry="38" stroke={accent} strokeWidth="2" fill={accent} fillOpacity="0.1" />
          <ellipse cx="60" cy="54" rx="21" ry="30" stroke={accent} strokeWidth="1" strokeDasharray="3 3" />
          <path d="M46 38 L74 68" stroke={accent} strokeWidth="1.6" />
          <rect x="44" y="94" width="32" height="8" rx="3" stroke={accent} strokeWidth="1.8" />
        </svg>
      );
    case "sword":
      return (
        <svg viewBox="0 0 120 120" className="h-24 w-24 opacity-35" fill="none">
          <path d="M60 10 L66 76 L60 84 L54 76 Z" fill={accent} fillOpacity="0.18" stroke={accent} strokeWidth="1.8" />
          <line x1="40" y1="82" x2="80" y2="82" stroke={accent} strokeWidth="2.5" />
          <line x1="60" y1="82" x2="60" y2="108" stroke={accent} strokeWidth="3" />
          <circle cx="60" cy="110" r="4" fill={accent} />
        </svg>
      );
    case "ring":
      return (
        <svg viewBox="0 0 120 120" className="h-24 w-24 opacity-35" fill="none">
          <circle cx="60" cy="60" r="30" stroke={accent} strokeWidth="3" />
          <circle cx="60" cy="60" r="22" stroke={accent} strokeWidth="1.2" strokeDasharray="4 4" />
          <polygon points="60,22 68,32 60,40 52,32" fill={accent} fillOpacity="0.3" stroke={accent} strokeWidth="1.5" />
        </svg>
      );
    case "lotus":
      return (
        <svg viewBox="0 0 120 120" className="h-24 w-24 opacity-35" fill="none">
          <path d="M60 24 C74 44 74 70 60 86 C46 70 46 44 60 24 Z" fill={accent} fillOpacity="0.2" stroke={accent} strokeWidth="1.8" />
          <path d="M60 86 C34 78 24 58 28 38 C44 46 54 64 60 86 Z" stroke={accent} strokeWidth="1.6" />
          <path d="M60 86 C86 78 96 58 92 38 C76 46 66 64 60 86 Z" stroke={accent} strokeWidth="1.6" />
        </svg>
      );
    case "crown":
      return (
        <svg viewBox="0 0 120 120" className="h-24 w-24 opacity-35" fill="none">
          <path d="M22 82 L30 42 L48 60 L60 32 L72 60 L90 42 L98 82 Z" fill={accent} fillOpacity="0.18" stroke={accent} strokeWidth="2" />
          <rect x="22" y="84" width="76" height="8" rx="3" stroke={accent} strokeWidth="1.8" />
          <circle cx="60" cy="26" r="3.5" fill={accent} />
        </svg>
      );
    case "fan":
      return (
        <svg viewBox="0 0 120 120" className="h-24 w-24 opacity-35" fill="none">
          <path d="M60 92 L18 52 A56 56 0 0 1 102 52 Z" fill={accent} fillOpacity="0.16" stroke={accent} strokeWidth="2" />
          <line x1="60" y1="92" x2="40" y2="38" stroke={accent} strokeWidth="1.2" />
          <line x1="60" y1="92" x2="60" y2="34" stroke={accent} strokeWidth="1.2" />
          <line x1="60" y1="92" x2="80" y2="38" stroke={accent} strokeWidth="1.2" />
        </svg>
      );
    case "seal":
      return (
        <svg viewBox="0 0 120 120" className="h-24 w-24 opacity-35" fill="none">
          <rect x="30" y="30" width="60" height="60" rx="8" stroke={accent} strokeWidth="2.2" fill={accent} fillOpacity="0.14" />
          <rect x="40" y="40" width="40" height="40" rx="4" stroke={accent} strokeWidth="1.2" />
          <path d="M48 60 H72 M60 48 V72" stroke={accent} strokeWidth="2" />
        </svg>
      );
    case "spotlight":
      return (
        <svg viewBox="0 0 120 120" className="h-24 w-24 opacity-35" fill="none">
          <polygon points="60,18 20,104 100,104" fill={accent} fillOpacity="0.14" stroke={accent} strokeWidth="1.5" />
          <circle cx="60" cy="22" r="7" fill={accent} fillOpacity="0.45" />
        </svg>
      );
    case "skyline":
    case "city":
      return (
        <svg viewBox="0 0 120 120" className="h-24 w-24 opacity-35" fill="none">
          <rect x="18" y="54" width="18" height="48" stroke={accent} strokeWidth="1.8" fill={accent} fillOpacity="0.12" />
          <rect x="42" y="28" width="24" height="74" stroke={accent} strokeWidth="2" fill={accent} fillOpacity="0.18" />
          <rect x="72" y="44" width="26" height="58" stroke={accent} strokeWidth="1.8" fill={accent} fillOpacity="0.12" />
          <circle cx="88" cy="24" r="8" fill={accent} fillOpacity="0.3" />
        </svg>
      );
    default:
      return (
        <svg viewBox="0 0 120 120" className="h-24 w-24 opacity-35" fill="none">
          <circle cx="60" cy="60" r="32" stroke={accent} strokeWidth="1.8" strokeDasharray="5 4" />
          <polygon points="60,26 68,52 94,60 68,68 60,94 52,68 26,60 52,52" fill={accent} fillOpacity="0.2" stroke={accent} strokeWidth="1.5" />
        </svg>
      );
  }
}

export function StoryCover({
  title,
  genre,
  coverStyle,
  readCount,
  compact = false,
  className = "",
}: StoryCoverProps) {
  const genreConfig = getGenreConfig(genre);
  const [failedUrl, setFailedUrl] = useState<string | null>(null);
  const imageUrl = coverStyle.imageUrl ?? null;
  const showImage = Boolean(imageUrl) && failedUrl !== imageUrl;

  return (
    <div
      className={`relative aspect-[3/4] w-full overflow-hidden rounded-2xl border border-white/10 shadow-lg ${className}`}
      style={{
        background: `linear-gradient(155deg, ${coverStyle.gradientFrom} 0%, ${coverStyle.gradientVia} 48%, ${coverStyle.gradientTo} 100%)`,
      }}
    >
      {showImage && imageUrl ? (
        <>
          <img
            src={imageUrl}
            alt={`Ảnh bìa ${title}`}
            loading="lazy"
            onError={() => setFailedUrl(imageUrl)}
            className="absolute inset-0 h-full w-full object-cover object-center transition-transform duration-500 group-hover:scale-105"
          />
          {/* Vignette nhẹ phía trên để badge thể loại và lượt đọc luôn rõ */}
          <div className="pointer-events-none absolute inset-x-0 top-0 h-16 bg-gradient-to-b from-black/60 to-transparent" />
        </>
      ) : (
        <>
          {/* Viền khung nghệ thuật bên trong */}
          <div
            className="pointer-events-none absolute inset-2 rounded-xl border opacity-30"
            style={{ borderColor: coverStyle.accent }}
          />

          {/* Ánh sáng điểm nhấn phía trên */}
          <div
            className="pointer-events-none absolute -top-10 left-1/2 h-32 w-32 -translate-x-1/2 rounded-full blur-2xl opacity-35"
            style={{ backgroundColor: coverStyle.accent }}
          />

          {/* Motif trung tâm */}
          <div className="pointer-events-none absolute inset-0 flex items-center justify-center -translate-y-4">
            <MotifSvg motif={coverStyle.motif} accent={coverStyle.accent} />
          </div>
        </>
      )}

      {/* Lớp phủ tối phía dưới để chữ luôn sắc nét */}
      <div
        className={`pointer-events-none absolute inset-x-0 bottom-0 bg-gradient-to-t from-black/95 via-black/65 to-transparent ${
          showImage ? "h-2/3" : "h-3/5"
        }`}
      />

      {/* Nhãn thể loại + motif badge */}
      <div className="relative z-10 flex items-start justify-between p-2.5">
        <span
          className="inline-flex items-center rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide backdrop-blur-md"
          style={{
            backgroundColor: `rgba(${genreConfig.tintRgb}, 0.22)`,
            color: "#ffffff",
            border: `1px solid rgba(${genreConfig.tintRgb}, 0.45)`,
          }}
        >
          {genreConfig.shortName}
        </span>

        {!compact && readCount !== undefined && (
          <span className="inline-flex items-center gap-1 rounded-full bg-black/55 px-2 py-0.5 text-[10px] font-medium text-zinc-300 backdrop-blur-md">
            <Eye className="h-2.5 w-2.5" />
            {readCount >= 1000
              ? `${(readCount / 1000).toFixed(1)}k`
              : readCount}
          </span>
        )}
      </div>

      {/* Tiêu đề bìa */}
      <div className="absolute inset-x-0 bottom-0 z-10 p-3">
        {!compact && (
          <p
            className="mb-1 text-[10px] font-medium uppercase tracking-wider opacity-90"
            style={{ color: coverStyle.accent }}
          >
            {coverStyle.badge}
          </p>
        )}
        <h3
          className={`font-novel font-bold leading-snug text-white drop-shadow-sm ${
            compact ? "line-clamp-3 text-xs" : "line-clamp-3 text-sm sm:text-[15px]"
          }`}
        >
          {title}
        </h3>
      </div>
    </div>
  );
}
