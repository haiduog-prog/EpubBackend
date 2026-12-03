import { useEffect, useRef, useState } from "react";
import {
  CheckCircle2,
  Cpu,
  ExternalLink,
  Eye,
  EyeOff,
  KeyRound,
  Loader2,
  Lock,
  RefreshCw,
  ShieldCheck,
  Trash2,
  X,
} from "lucide-react";
import { RpgApiError, rpgFetch } from "@/lib/api";
import type { AiProvider, PublicAiSettings } from "@/lib/types";
import { useEscapeKey } from "@/lib/use-escape-key";

interface DiscoveredModel {
  id: string;
  displayName: string;
}

interface AiSettingsModalProps {
  open: boolean;
  onClose: () => void;
  onUpdated?: (settings: PublicAiSettings) => void;
}

interface ProviderMeta {
  label: string;
  keyLabel: string;
  keyLinkHref: string;
  keyLinkText: string;
  placeholder: string;
  defaultModel: string;
  presets: DiscoveredModel[];
}

const PROVIDER_META: Record<AiProvider, ProviderMeta> = {
  gemini: {
    label: "Gemini",
    keyLabel: "Gemini API Key",
    keyLinkHref: "https://aistudio.google.com/apikey",
    keyLinkText: "Lấy key tại Google AI Studio",
    placeholder: "Dán API key bắt đầu bằng AIza...",
    defaultModel: "gemini-2.5-flash",
    presets: [
      { id: "gemini-2.5-flash", displayName: "Gemini 2.5 Flash" },
      { id: "gemini-2.5-flash-lite", displayName: "Gemini 2.5 Flash-Lite" },
      { id: "gemini-2.5-pro", displayName: "Gemini 2.5 Pro" },
    ],
  },
  deepseek: {
    label: "DeepSeek",
    keyLabel: "DeepSeek API Key",
    keyLinkHref: "https://platform.deepseek.com/api_keys",
    keyLinkText: "Lấy key tại DeepSeek Platform",
    placeholder: "Dán API key bắt đầu bằng sk-...",
    defaultModel: "deepseek-flash",
    presets: [
      { id: "deepseek-flash", displayName: "DeepSeek V4.1 Flash" },
      { id: "deepseek-v4-pro", displayName: "DeepSeek V4 Pro" },
    ],
  },
};

const PROVIDER_ORDER: AiProvider[] = ["gemini", "deepseek"];

type ProviderState = NonNullable<PublicAiSettings["providers"]>[AiProvider];

function pickProviderState(
  settings: PublicAiSettings | null,
  provider: AiProvider
): ProviderState | null {
  if (!settings) return null;
  const fromMap = settings.providers?.[provider];
  if (fromMap) return fromMap;
  if ((settings.provider ?? "gemini") === provider) {
    return {
      hasApiKey: settings.hasApiKey,
      maskedKey: settings.maskedKey,
      model: settings.model,
      source: settings.source,
    };
  }
  return null;
}

function toPublicSettings(data: PublicAiSettings): PublicAiSettings {
  return {
    aiMode: data.aiMode,
    provider: data.provider,
    providers: data.providers,
    hasApiKey: data.hasApiKey,
    maskedKey: data.maskedKey,
    model: data.model,
    source: data.source,
    requiresAdminToken: data.requiresAdminToken,
  };
}

export function AiSettingsModal({
  open,
  onClose,
  onUpdated,
}: AiSettingsModalProps) {
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [verifying, setVerifying] = useState(false);
  const [scanning, setScanning] = useState(false);
  const [clearing, setClearing] = useState(false);
  const [settings, setSettings] = useState<PublicAiSettings | null>(null);
  const [apiKeyInput, setApiKeyInput] = useState("");
  const [adminTokenInput, setAdminTokenInput] = useState("");
  const [showKey, setShowKey] = useState(false);
  const [provider, setProvider] = useState<AiProvider>("gemini");
  const [modelInput, setModelInput] = useState("gemini-2.5-flash");
  const [discoveredModels, setDiscoveredModels] = useState<DiscoveredModel[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);
  const [settingActive, setSettingActive] = useState(false);
  // Tab đang chọn tại thời điểm hiện tại, để bỏ qua phản hồi muộn của tab khác.
  const providerRef = useRef<AiProvider>("gemini");

  useEscapeKey(open, onClose);

  useEffect(() => {
    if (!open) return;
    setLoading(true);
    setError(null);
    setSuccessMsg(null);
    setApiKeyInput("");
    setDiscoveredModels([]);
    setShowKey(false);
    rpgFetch<PublicAiSettings>("/settings/ai", { timeoutMs: 10000 })
      .then((data) => {
        const active: AiProvider = data.provider ?? "gemini";
        setSettings(data);
        providerRef.current = active;
        setProvider(active);
        setModelInput(
          pickProviderState(data, active)?.model ||
            data.model ||
            PROVIDER_META[active].defaultModel
        );
      })
      .catch((err) => {
        setError(
          err instanceof Error ? err.message : "Không thể tải cấu hình AI hiện tại."
        );
      })
      .finally(() => setLoading(false));
  }, [open]);

  if (!open) return null;

  function buildAuthHeaders(extra?: Record<string, string>): Record<string, string> {
    const h: Record<string, string> = { ...extra };
    if (adminTokenInput.trim()) {
      h["X-Admin-Token"] = adminTokenInput.trim();
    }
    return h;
  }

  const meta = PROVIDER_META[provider];
  const providerState = pickProviderState(settings, provider);
  const activeProvider: AiProvider = settings?.provider ?? "gemini";
  const isConfigured = settings ? settings.aiMode !== "unconfigured" : false;
  const busy = saving || verifying || scanning || clearing || settingActive;
  const tabHasKey = Boolean(providerState?.hasApiKey);
  const tabRole: "primary" | "backup" | "none" = !tabHasKey
    ? "none"
    : activeProvider === provider
      ? "primary"
      : "backup";

  function switchProvider(next: AiProvider) {
    if (next === provider || busy) return;
    providerRef.current = next;
    setProvider(next);
    setApiKeyInput("");
    setShowKey(false);
    setDiscoveredModels([]);
    setError(null);
    setSuccessMsg(null);
    setModelInput(
      pickProviderState(settings, next)?.model || PROVIDER_META[next].defaultModel
    );
  }

  async function handleScanModels() {
    if (scanning) return;
    setError(null);
    setSuccessMsg(null);

    if (!apiKeyInput.trim() && !providerState?.hasApiKey) {
      setError(`Vui lòng dán ${meta.keyLabel} trước khi quét model khả dụng.`);
      return;
    }

    const reqProvider = provider;
    setScanning(true);
    try {
      const data = await rpgFetch<{
        models?: DiscoveredModel[];
        recommendedModel?: string;
      }>("/settings/ai", {
        method: "POST",
        timeoutMs: 12000,
        skipAuthRedirect: true,
        headers: buildAuthHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({
          action: "list_models",
          provider: reqProvider,
          apiKey: apiKeyInput.trim() || undefined,
        }),
      });
      if (providerRef.current !== reqProvider) return;
      const list = Array.isArray(data.models) ? data.models : [];
      setDiscoveredModels(list);
      if (data.recommendedModel) {
        setModelInput(data.recommendedModel);
      }
      setSuccessMsg(
        `Đã quét thấy ${list.length} model khả dụng cho key của bạn! Gợi ý tốt nhất: ${data.recommendedModel}.`
      );
    } catch (err) {
      if (providerRef.current !== reqProvider) return;
      setError(err instanceof Error ? err.message : "Đã có lỗi xảy ra.");
    } finally {
      setScanning(false);
    }
  }

  async function handleSave(verify: boolean) {
    if (saving || verifying) return;
    setError(null);
    setSuccessMsg(null);

    if (!apiKeyInput.trim() && !providerState?.hasApiKey) {
      setError(`Vui lòng dán ${meta.keyLabel} của bạn vào ô bên trên.`);
      return;
    }

    const reqProvider = provider;
    if (verify) setVerifying(true);
    else setSaving(true);

    try {
      const data = await rpgFetch<
        PublicAiSettings & {
          message?: string;
          availableModels?: DiscoveredModel[];
        }
      >("/settings/ai", {
        method: "POST",
        timeoutMs: 25000,
        skipAuthRedirect: true,
        headers: buildAuthHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({
          action: "save",
          provider: reqProvider,
          apiKey: apiKeyInput.trim() || undefined,
          model: modelInput.trim() || meta.defaultModel,
          verify,
          makeActive: false,
        }),
      });

      const nextSettings = toPublicSettings(data);
      setSettings(nextSettings);
      onUpdated?.(nextSettings);
      if (providerRef.current !== reqProvider) return;
      if (Array.isArray(data.availableModels) && data.availableModels.length > 0) {
        setDiscoveredModels(data.availableModels);
      }
      setModelInput(
        pickProviderState(nextSettings, reqProvider)?.model || meta.defaultModel
      );
      setApiKeyInput("");
      setSuccessMsg(data.message || "Đã lưu cấu hình AI!");
    } catch (err) {
      if (providerRef.current !== reqProvider) return;
      if (err instanceof RpgApiError && Array.isArray(err.payload?.availableModels)) {
        setDiscoveredModels(err.payload.availableModels as DiscoveredModel[]);
      }
      setError(err instanceof Error ? err.message : "Đã có lỗi xảy ra.");
    } finally {
      setSaving(false);
      setVerifying(false);
    }
  }

  async function handleSetActive() {
    if (busy || !tabHasKey) return;
    const reqProvider = provider;
    setSettingActive(true);
    setError(null);
    setSuccessMsg(null);
    try {
      const data = await rpgFetch<PublicAiSettings & { message?: string }>(
        "/settings/ai",
        {
          method: "POST",
          timeoutMs: 10000,
          skipAuthRedirect: true,
          headers: buildAuthHeaders({ "Content-Type": "application/json" }),
          body: JSON.stringify({ action: "set_active", provider: reqProvider }),
        }
      );
      const nextSettings = toPublicSettings(data);
      setSettings(nextSettings);
      onUpdated?.(nextSettings);
      setSuccessMsg(
        data.message || `Đã đặt ${PROVIDER_META[reqProvider].label} làm nguồn chính.`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Đã có lỗi xảy ra.");
    } finally {
      setSettingActive(false);
    }
  }

  async function handleClearKey() {
    if (clearing) return;
    const reqProvider = provider;
    setClearing(true);
    setError(null);
    setSuccessMsg(null);
    try {
      const data = await rpgFetch<PublicAiSettings & { message?: string }>(
        `/settings/ai?provider=${reqProvider}`,
        {
          method: "DELETE",
          timeoutMs: 10000,
          skipAuthRedirect: true,
          headers: buildAuthHeaders(),
        }
      );
      const nextSettings = toPublicSettings(data);
      setSettings(nextSettings);
      onUpdated?.(nextSettings);
      if (providerRef.current !== reqProvider) return;
      setDiscoveredModels([]);
      setSuccessMsg(data.message || "Đã xóa API Key lưu trên web.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Đã có lỗi xảy ra.");
    } finally {
      setClearing(false);
    }
  }

  const displayedModels =
    discoveredModels.length > 0 ? discoveredModels : meta.presets;

  return (
    <div
      className="fixed inset-0 z-50 flex items-end justify-center bg-black/75 backdrop-blur-sm sm:items-center"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Cấu hình AI sinh truyện"
        onClick={(e) => e.stopPropagation()}
        className="w-full max-w-[560px] max-h-[90dvh] overflow-y-auto rounded-t-3xl border border-white/12 bg-[#11121b] p-5 pb-[calc(1.25rem+env(safe-area-inset-bottom))] shadow-2xl sm:rounded-3xl"
      >
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl border border-emerald-500/35 bg-emerald-500/15 text-emerald-400">
              <KeyRound className="h-4.5 w-4.5" />
            </div>
            <div>
              <h2 className="text-base font-bold text-white">
                Cấu hình AI sinh truyện
              </h2>
              <p className="text-[11px] text-zinc-400">
                Tự động dò model khớp &amp; áp dụng ngay không cần restart server
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={onClose}
            aria-label="Đóng"
            className="flex h-8 w-8 items-center justify-center rounded-full bg-white/8 text-zinc-300 hover:bg-white/15 hover:text-white"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {loading ? (
          <div className="flex items-center justify-center py-10 text-zinc-400">
            <Loader2 className="h-5 w-5 animate-spin" />
          </div>
        ) : (
          <div className="mt-4 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-white/8 bg-black/30 px-3.5 py-2.5 text-xs">
              <div className="flex items-center gap-2">
                <span
                  className={`h-2 w-2 rounded-full ${
                    isConfigured
                      ? "bg-emerald-400"
                      : "bg-amber-400"
                  }`}
                />
                <span className="font-semibold text-white">
                  {isConfigured && settings
                    ? `Nguồn chính: ${PROVIDER_META[activeProvider].label} (${settings.model})`
                    : "Chưa cấu hình API Key"}
                </span>
              </div>
              {settings?.maskedKey && (
                <span className="rounded-lg bg-white/8 px-2 py-0.5 font-mono text-[11px] text-zinc-300">
                  {settings.maskedKey}
                </span>
              )}
            </div>

            <div
              role="group"
              aria-label="Nhà cung cấp AI"
              className="grid grid-cols-2 gap-1.5 rounded-2xl border border-white/8 bg-black/30 p-1"
            >
              {PROVIDER_ORDER.map((p) => {
                const selected = provider === p;
                const tabState = pickProviderState(settings, p);
                const hasKey = Boolean(tabState?.hasApiKey);
                const isPrimary = hasKey && activeProvider === p;
                return (
                  <button
                    key={p}
                    type="button"
                    aria-pressed={selected}
                    disabled={busy}
                    onClick={() => switchProvider(p)}
                    className={`flex min-h-11 items-center justify-center gap-1.5 rounded-xl px-3 text-xs font-semibold transition disabled:cursor-not-allowed disabled:opacity-60 ${
                      selected
                        ? "bg-emerald-500/20 text-white ring-1 ring-emerald-400/50"
                        : "text-zinc-400 hover:bg-white/5 hover:text-white"
                    }`}
                  >
                    <span>{PROVIDER_META[p].label}</span>
                    {hasKey && (
                      <span
                        className={`rounded-full px-1.5 py-0.5 text-[10px] font-medium ${
                          isPrimary
                            ? "bg-emerald-500/25 text-emerald-300"
                            : "bg-white/10 text-zinc-300"
                        }`}
                      >
                        {isPrimary ? "Nguồn chính" : "Dự phòng"}
                      </span>
                    )}
                  </button>
                );
              })}
            </div>
            <p className="-mt-2 px-1 text-[11px] leading-relaxed text-zinc-500">
              Nguồn chính chạy trước. Nếu nguồn chính lỗi (hết quota, quá tải, quá thời
              gian), hệ thống tự chạy lại bằng nguồn còn lại có key (dự phòng). Lưu key
              hoặc model không đổi nguồn chính, trừ khi chưa có nguồn chính nào dùng được.
            </p>

            {settings?.requiresAdminToken && (
              <div>
                <label
                  htmlFor="rpg-admin-token-input"
                  className="mb-1.5 flex items-center gap-1.5 text-xs font-semibold text-amber-300"
                >
                  <Lock className="h-3.5 w-3.5" />
                  <span>Admin Token (X-Admin-Token)</span>
                </label>
                <input
                  id="rpg-admin-token-input"
                  type="password"
                  value={adminTokenInput}
                  onChange={(e) => setAdminTokenInput(e.target.value)}
                  placeholder="Nhập RPG_SETTINGS_ADMIN_TOKEN của server…"
                  autoComplete="off"
                  className="w-full rounded-2xl border border-amber-500/30 bg-black/40 px-3.5 py-2.5 font-mono text-xs text-white placeholder:font-sans placeholder:text-zinc-500 focus:border-amber-400/60 focus:outline-none"
                />
              </div>
            )}

            <div>
              <div className="mb-1.5 flex items-center justify-between">
                <label
                  htmlFor="ai-api-key-input"
                  className="text-xs font-semibold text-zinc-200"
                >
                  {meta.keyLabel}
                </label>
                <a
                  href={meta.keyLinkHref}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 text-[11px] font-medium text-emerald-400 hover:underline"
                >
                  <span>{meta.keyLinkText}</span>
                  <ExternalLink className="h-3 w-3" />
                </a>
              </div>
              <div className="relative">
                <input
                  id="ai-api-key-input"
                  type={showKey ? "text" : "password"}
                  value={apiKeyInput}
                  onChange={(e) => setApiKeyInput(e.target.value)}
                  placeholder={
                    providerState?.hasApiKey
                      ? "Để trống để giữ nguyên key hiện tại, hoặc dán key mới…"
                      : meta.placeholder
                  }
                  autoComplete="off"
                  className="w-full rounded-2xl border border-white/12 bg-black/40 py-3 pl-3.5 pr-11 font-mono text-xs text-white placeholder:font-sans placeholder:text-zinc-500 focus:border-emerald-400/60 focus:outline-none"
                />
                <button
                  type="button"
                  onClick={() => setShowKey((v) => !v)}
                  aria-label={showKey ? "Ẩn API key" : "Hiện API key"}
                  className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded-lg p-1.5 text-zinc-400 hover:bg-white/10 hover:text-white"
                >
                  {showKey ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                </button>
              </div>
              <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-[11px] text-zinc-400">
                <p>
                  {tabHasKey ? (
                    <>
                      <span className="font-mono text-zinc-300">
                        {providerState?.maskedKey}
                      </span>
                      {" · "}
                      {providerState?.source === "env"
                        ? "từ biến môi trường"
                        : "lưu trên web"}
                      {" · "}
                      <span
                        className={
                          tabRole === "primary" ? "text-emerald-300" : "text-zinc-300"
                        }
                      >
                        {tabRole === "primary" ? "Nguồn chính" : "Dự phòng"}
                      </span>
                    </>
                  ) : (
                    "Chưa có key"
                  )}
                </p>
                {tabRole === "backup" && (
                  <button
                    type="button"
                    disabled={busy}
                    onClick={handleSetActive}
                    className="inline-flex min-h-11 items-center justify-center gap-1.5 rounded-xl border border-emerald-500/35 bg-emerald-500/12 px-3 text-[11px] font-semibold text-emerald-300 transition hover:bg-emerald-500/20 disabled:opacity-50"
                  >
                    {settingActive && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                    <span>Đặt làm nguồn chính</span>
                  </button>
                )}
              </div>
            </div>

            <div>
              <div className="mb-1.5 flex items-center justify-between gap-2">
                <label className="flex items-center gap-1.5 text-xs font-semibold text-zinc-200">
                  <Cpu className="h-3.5 w-3.5 text-emerald-400" />
                  <span>
                    {discoveredModels.length > 0
                      ? `Model khả dụng từ Key (${discoveredModels.length})`
                      : `Model ${meta.label}`}
                  </span>
                </label>

                <button
                  type="button"
                  disabled={scanning}
                  onClick={handleScanModels}
                  className="inline-flex items-center gap-1 rounded-lg border border-emerald-500/35 bg-emerald-500/12 px-2.5 py-1 text-[11px] font-semibold text-emerald-300 transition hover:bg-emerald-500/20 disabled:opacity-50"
                >
                  <RefreshCw className={`h-3 w-3 ${scanning ? "animate-spin" : ""}`} />
                  <span>{scanning ? "Đang quét…" : "Quét model từ Key"}</span>
                </button>
              </div>

              <div className="grid max-h-40 grid-cols-1 gap-1.5 overflow-y-auto pr-0.5 sm:grid-cols-2">
                {displayedModels.slice(0, 12).map((preset) => {
                  const selected = modelInput === preset.id;
                  return (
                    <button
                      key={preset.id}
                      type="button"
                      onClick={() => setModelInput(preset.id)}
                      className={`rounded-xl border px-3 py-2 text-left transition ${
                        selected
                          ? "border-emerald-400/65 bg-emerald-500/18 text-white"
                          : "border-white/10 bg-white/[0.02] text-zinc-300 hover:border-white/20"
                      }`}
                    >
                      <div className="truncate text-xs font-semibold">
                        {preset.displayName}
                      </div>
                      <div className="truncate font-mono text-[10px] text-zinc-400">
                        {preset.id}
                      </div>
                    </button>
                  );
                })}
              </div>

              <input
                type="text"
                value={modelInput}
                onChange={(e) => setModelInput(e.target.value)}
                placeholder="Hoặc nhập tên model tùy chỉnh…"
                className="mt-2 w-full rounded-xl border border-white/10 bg-black/35 px-3 py-2 font-mono text-xs text-zinc-200 focus:border-white/30 focus:outline-none"
              />
            </div>

            {error && (
              <div className="rounded-2xl border border-red-500/35 bg-red-500/12 px-3.5 py-2.5 text-xs leading-relaxed text-red-200">
                {error}
              </div>
            )}

            {successMsg && (
              <div className="flex items-start gap-2 rounded-2xl border border-emerald-500/35 bg-emerald-500/12 px-3.5 py-2.5 text-xs leading-relaxed text-emerald-200">
                <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />
                <span>{successMsg}</span>
              </div>
            )}

            <div className="flex flex-col gap-2 pt-1 sm:flex-row">
              <button
                type="button"
                disabled={verifying || saving}
                onClick={() => handleSave(true)}
                className="flex flex-1 items-center justify-center gap-1.5 rounded-2xl bg-emerald-500 px-4 py-3 text-xs font-bold text-white shadow-lg shadow-emerald-500/25 transition hover:bg-emerald-400 active:scale-[0.98] disabled:opacity-50"
              >
                {verifying ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <ShieldCheck className="h-4 w-4" />
                )}
                <span>Kiểm tra &amp; Tự chọn Model khớp</span>
              </button>

              <button
                type="button"
                disabled={verifying || saving}
                onClick={() => handleSave(false)}
                className="flex items-center justify-center gap-1.5 rounded-2xl border border-white/15 bg-white/8 px-4 py-3 text-xs font-semibold text-white transition hover:bg-white/12 disabled:opacity-50"
              >
                {saving && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                <span>Lưu nhanh</span>
              </button>
            </div>

            {providerState?.source === "ui" && (
              <button
                type="button"
                disabled={clearing}
                onClick={handleClearKey}
                className="flex w-full items-center justify-center gap-1.5 rounded-xl border border-red-500/25 bg-red-500/8 px-3 py-2 text-[11px] font-semibold text-red-300 transition hover:bg-red-500/15 disabled:opacity-50"
              >
                {clearing ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Trash2 className="h-3.5 w-3.5" />
                )}
                <span>Xóa API Key đang lưu</span>
              </button>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
