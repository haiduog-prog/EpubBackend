import { useCallback, useEffect, useRef, useState } from "react";
import { Loader2, LogOut } from "lucide-react";
import { getCurrentUser, signOutAndRedirect, type CurrentUser } from "@/lib/auth";
import { useEscapeKey } from "@/lib/use-escape-key";

function initialsOf(user: CurrentUser): string {
  const source = user.displayName || user.email || "?";
  return source.trim().charAt(0).toUpperCase() || "?";
}

/** Nút avatar ở header: bấm để xem tài khoản đang đăng nhập và đăng xuất. */
export function UserMenu() {
  const [user, setUser] = useState<CurrentUser | null>(null);
  const [open, setOpen] = useState(false);
  const [signingOut, setSigningOut] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let cancelled = false;
    getCurrentUser()
      .then((value) => {
        if (!cancelled) setUser(value);
      })
      .catch(() => {
        if (!cancelled) setUser(null);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const close = useCallback(() => setOpen(false), []);
  useEscapeKey(open, close);

  useEffect(() => {
    if (!open) return;
    function handlePointerDown(event: PointerEvent) {
      if (rootRef.current && !rootRef.current.contains(event.target as Node)) {
        setOpen(false);
      }
    }
    document.addEventListener("pointerdown", handlePointerDown);
    return () => document.removeEventListener("pointerdown", handlePointerDown);
  }, [open]);

  if (!user) return null;

  async function handleSignOut() {
    setSigningOut(true);
    await signOutAndRedirect();
  }

  return (
    <div ref={rootRef} className="relative shrink-0">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={`Tài khoản: ${user.email || user.displayName}`}
        title={user.email || user.displayName}
        className="flex h-11 w-11 items-center justify-center overflow-hidden rounded-full border border-white/15 bg-white/[0.06] text-sm font-bold text-white transition hover:bg-white/12 active:scale-95 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-white/60"
      >
        {user.avatarUrl ? (
          <img
            src={user.avatarUrl}
            alt=""
            className="h-full w-full object-cover"
            referrerPolicy="no-referrer"
          />
        ) : (
          <span aria-hidden="true">{initialsOf(user)}</span>
        )}
      </button>

      {open && (
        <div
          role="menu"
          className="absolute right-0 top-14 z-50 w-64 rounded-2xl border border-white/10 bg-[#11121a]/98 p-3 shadow-2xl backdrop-blur-xl"
        >
          <p className="text-[11px] font-medium uppercase tracking-wide text-zinc-500">
            Đang đăng nhập
          </p>
          <p className="mt-1 truncate text-sm font-semibold text-white">
            {user.displayName}
          </p>
          {user.email && (
            <p className="truncate text-xs text-zinc-400">{user.email}</p>
          )}
          <button
            type="button"
            role="menuitem"
            onClick={handleSignOut}
            disabled={signingOut}
            className="mt-3 flex min-h-11 w-full items-center justify-center gap-1.5 rounded-xl border border-red-500/35 bg-red-500/10 px-3 text-xs font-semibold text-red-200 transition hover:bg-red-500/20 disabled:opacity-60"
          >
            {signingOut ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <LogOut className="h-3.5 w-3.5" />
            )}
            <span>Đăng xuất</span>
          </button>
        </div>
      )}
    </div>
  );
}
