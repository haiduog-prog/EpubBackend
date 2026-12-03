import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { AlertCircle, ArrowLeft, Loader2 } from "lucide-react";
import { ReaderClient } from "@/components/reader/ReaderClient";
import { rpgFetch } from "@/lib/api";
import type { PlaySessionDetailDTO } from "@/lib/types";

export function PlayPage() {
  const { sessionId } = useParams<{ sessionId: string }>();
  const [data, setData] = useState<PlaySessionDetailDTO | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (!sessionId) return;
    let cancelled = false;
    setLoading(true);
    setError(null);

    rpgFetch<PlaySessionDetailDTO>(`/sessions/${sessionId}`)
      .then((detail) => {
        if (!cancelled) setData(detail);
      })
      .catch((err) => {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : "Đã có lỗi xảy ra.");
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [sessionId]);

  if (loading) {
    return (
      <div className="flex min-h-dvh flex-col items-center justify-center gap-3 bg-[#09090d] text-zinc-400">
        <Loader2 className="h-6 w-6 animate-spin text-emerald-400" />
        <p className="text-xs">Đang mở trang truyện…</p>
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="flex min-h-dvh flex-col items-center justify-center bg-[#09090d] px-6 text-center">
        <AlertCircle className="h-10 w-10 text-red-400" />
        <h1 className="mt-3 text-base font-bold text-white">
          Không thể mở phiên truyện
        </h1>
        <p className="mt-1 text-xs text-zinc-400">
          {error || "Phiên truyện không tồn tại hoặc đã bị xóa."}
        </p>
        <Link
          to="/"
          className="mt-5 inline-flex items-center gap-1.5 rounded-xl bg-white/10 px-4 py-2.5 text-xs font-semibold text-white hover:bg-white/15"
        >
          <ArrowLeft className="h-4 w-4" />
          <span>Quay về Khám phá</span>
        </Link>
      </div>
    );
  }

  return (
    <ReaderClient
      initialSession={data.session}
      initialTurns={data.turns}
      aiMode={data.aiMode}
    />
  );
}
