/**
 * Cầu nối tới `window.EpubAuth` do `/static/auth.js` khởi tạo (Supabase hoặc chế độ local).
 * RPG SPA không tự quản lý phiên, chỉ đọc lại phiên mà trang đăng nhập chung đã tạo.
 */

interface EpubAuthUser {
  id?: string;
  email?: string | null;
  user_metadata?: Record<string, unknown> | null;
}

interface EpubAuthSession {
  user?: EpubAuthUser | null;
}

interface EpubAuthApi {
  ready: Promise<unknown>;
  getSession: () => Promise<EpubAuthSession | null>;
  signOut: () => Promise<void>;
}

declare global {
  interface Window {
    EpubAuth?: EpubAuthApi;
  }
}

export interface CurrentUser {
  id: string;
  email: string;
  displayName: string;
  avatarUrl: string | null;
}

function pickString(source: Record<string, unknown> | null | undefined, keys: string[]): string {
  if (!source) return "";
  for (const key of keys) {
    const value = source[key];
    if (typeof value === "string" && value.trim()) return value.trim();
  }
  return "";
}

export async function getCurrentUser(): Promise<CurrentUser | null> {
  const auth = window.EpubAuth;
  if (!auth) return null;
  await auth.ready;
  const session = await auth.getSession();
  const user = session?.user;
  if (!user) return null;

  const email = typeof user.email === "string" ? user.email : "";
  const metadata = user.user_metadata ?? null;
  const displayName =
    pickString(metadata, ["full_name", "name", "display_name", "user_name"]) ||
    (email ? email.split("@")[0] : "Người chơi");
  const rawAvatar = pickString(metadata, ["avatar_url", "picture"]);
  // Chỉ nhận ảnh https để tránh mixed content và scheme lạ (javascript:, data:, http:).
  const avatarUrl = rawAvatar.toLowerCase().startsWith("https:") ? rawAvatar : null;

  return { id: user.id ?? "", email, displayName, avatarUrl };
}

export async function signOutAndRedirect(): Promise<void> {
  try {
    await window.EpubAuth?.signOut();
  } finally {
    window.location.replace("/login?next=%2Frpg");
  }
}
