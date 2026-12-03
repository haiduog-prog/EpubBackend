export class RpgApiError extends Error {
  readonly status: number;
  readonly code?: string;
  readonly payload?: Record<string, unknown>;

  constructor(
    message: string,
    status: number,
    code?: string,
    payload?: Record<string, unknown>
  ) {
    super(message);
    this.name = "RpgApiError";
    this.status = status;
    this.code = code;
    this.payload = payload;
  }
}

export interface RpgFetchOptions extends RequestInit {
  timeoutMs?: number;
  skipAuthRedirect?: boolean;
}

const API_BASE = "/api/v1/rpg";

/**
 * Gọi API `/api/v1/rpg/*` dùng window.fetch đã được `/static/auth.js` bọc sẵn Bearer token.
 * - Luôn có AbortController + timeout để không treo UI.
 * - Kiểm tra content-type trước khi parse JSON để tránh SyntaxError khi gặp trang lỗi HTML.
 * - Nếu 401 trên route nghiệp vụ → tự chuyển về /login?next=/rpg...
 */
export async function rpgFetch<T>(
  path: string,
  options: RpgFetchOptions = {}
): Promise<T> {
  const { timeoutMs = 15000, skipAuthRedirect = false, headers, ...rest } = options;
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);

  const url = path.startsWith("http") || path.startsWith("/api/")
    ? path
    : `${API_BASE}${path.startsWith("/") ? path : `/${path}`}`;

  try {
    const res = await window.fetch(url, {
      ...rest,
      headers: {
        Accept: "application/json",
        ...headers,
      },
      signal: controller.signal,
    });

    const contentType = (res.headers.get("content-type") || "").toLowerCase();
    const isJson = contentType.includes("application/json");
    const data = isJson
      ? ((await res.json().catch(() => ({}))) as Record<string, unknown>)
      : {};

    if (res.status === 401 && !skipAuthRedirect) {
      const nextTarget = `${window.location.pathname}${window.location.search}`;
      window.location.assign(`/login?next=${encodeURIComponent(nextTarget)}`);
      throw new RpgApiError("Vui lòng đăng nhập để tiếp tục.", 401);
    }

    if (!res.ok) {
      const message =
        (typeof data.error === "string" && data.error) ||
        (typeof data.detail === "string" && data.detail) ||
        `Lỗi máy chủ (HTTP ${res.status}).`;
      const code = typeof data.code === "string" ? data.code : undefined;
      throw new RpgApiError(message, res.status, code, data);
    }

    if (!isJson) {
      throw new RpgApiError("Máy chủ trả về định dạng không phải JSON.", res.status);
    }

    return data as T;
  } catch (err) {
    if (err instanceof RpgApiError) throw err;
    if (err instanceof Error && err.name === "AbortError") {
      throw new RpgApiError(
        `Yêu cầu quá thời gian chờ (${Math.round(timeoutMs / 1000)} giây). Vui lòng thử lại.`,
        408
      );
    }
    throw new RpgApiError(
      err instanceof Error ? err.message : "Không thể kết nối máy chủ.",
      0
    );
  } finally {
    window.clearTimeout(timer);
  }
}
