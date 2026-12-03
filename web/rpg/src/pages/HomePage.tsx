import { useEffect, useState } from "react";
import { AlertCircle, Loader2, RefreshCw } from "lucide-react";
import { DiscoverClient } from "@/components/DiscoverClient";
import { rpgFetch } from "@/lib/api";
import type { AiStatusMode, StoryTemplateDTO } from "@/lib/types";

export function HomePage() {
  const [stories, setStories] = useState<StoryTemplateDTO[] | null>(null);
  const [aiMode, setAiMode] = useState<AiStatusMode>("unconfigured");
  const [error, setError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    let cancelled = false;
    setError(null);
    rpgFetch<{ stories: StoryTemplateDTO[]; aiMode: AiStatusMode }>(
      "/stories?sort=popular"
    )
      .then((data) => {
        if (!cancelled) {
          setStories(Array.isArray(data.stories) ? data.stories : []);
          setAiMode(
            data.aiMode === "gemini" || data.aiMode === "deepseek"
              ? data.aiMode
              : "unconfigured"
          );
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setError(
            err instanceof Error ? err.message : "Không thể tải danh sách truyện."
          );
        }
      });
    return () => {
      cancelled = true;
    };
  }, [reloadKey]);

  if (error) {
    return (
      <div className="flex min-h-dvh flex-col items-center justify-center bg-[#09090d] px-6 text-center">
        <AlertCircle className="h-9 w-9 text-red-400" />
        <p className="mt-3 text-sm font-semibold text-white">
          Không thể tải kho truyện
        </p>
        <p className="mt-1 text-xs text-zinc-400">{error}</p>
        <button
          type="button"
          onClick={() => setReloadKey((k) => k + 1)}
          className="mt-4 inline-flex items-center gap-1.5 rounded-xl bg-white/10 px-4 py-2 text-xs font-semibold text-white hover:bg-white/15"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          <span>Thử lại</span>
        </button>
      </div>
    );
  }

  if (stories === null) {
    return (
      <div className="flex min-h-dvh flex-col items-center justify-center gap-3 bg-[#09090d] text-zinc-400">
        <Loader2 className="h-6 w-6 animate-spin text-emerald-400" />
        <p className="text-xs">Đang tải kho truyện nhập vai…</p>
      </div>
    );
  }

  return <DiscoverClient initialStories={stories} initialAiMode={aiMode} />;
}
