import { Link, useLocation } from "react-router-dom";
import { BookOpen, Compass, Sparkles } from "lucide-react";

const NAV_ITEMS = [
  { href: "/", label: "Khám phá", icon: Compass },
  { href: "/create", label: "Tạo truyện", icon: Sparkles },
  { href: "/library", label: "Tủ truyện", icon: BookOpen },
];

export function BottomNav() {
  const { pathname } = useLocation();

  return (
    <nav
      aria-label="Điều hướng chính"
      className="fixed bottom-0 left-0 right-0 z-40 border-t border-white/10 bg-[#0b0c12]/90 backdrop-blur-xl"
    >
      <div className="mx-auto flex max-w-[720px] items-center justify-around px-3 py-2 pb-[calc(0.5rem+env(safe-area-inset-bottom))]">
        {NAV_ITEMS.map((item) => {
          const isActive =
            item.href === "/"
              ? pathname === "/" || pathname === ""
              : pathname.startsWith(item.href);
          const Icon = item.icon;
          return (
            <Link
              key={item.href}
              to={item.href}
              className={`group relative flex min-w-[84px] flex-col items-center gap-1 rounded-2xl px-4 py-1.5 text-xs font-medium transition-all ${
                isActive ? "text-white" : "text-zinc-400 hover:text-zinc-200"
              }`}
            >
              {isActive && (
                <span
                  className="absolute inset-0 -z-10 rounded-2xl border"
                  style={{
                    backgroundColor: "rgba(var(--tint-rgb), 0.14)",
                    borderColor: "rgba(var(--tint-rgb), 0.35)",
                  }}
                />
              )}
              <Icon
                className="h-5 w-5 transition-transform group-active:scale-90"
                style={isActive ? { color: "var(--tint)" } : undefined}
              />
              <span>{item.label}</span>
            </Link>
          );
        })}
      </div>
    </nav>
  );
}
