import { useCallback, useEffect, useId, useMemo, useState } from "react";
import { api } from "../api/client";
import type { AvailableModelsOut, LLMConfig } from "../api/types";
import { useAuth } from "../contexts/AuthContext";
import { Badge } from "./Badge";
import { Button } from "./Button";
import { ConfirmActionDialog } from "./ConfirmActionDialog";
import { ModelSelectInput } from "./ModelSelectInput";
import { LLM_PRESETS, PersonalLLMConfigPanel } from "./PersonalLLMConfigPanel";
import { Skeleton } from "./Skeleton";
import { useToast } from "./Toast";

export function LLMConfigPanel({
  onSaved,
  section = "all",
}: {
  onSaved?: () => void;
  section?: "all" | "model" | "extensions";
}) {
  const toast = useToast();
  const { authEnabled, isAdmin } = useAuth();
  const fastModelId = useId();
  const fallbackHintId = useId();
  const [config, setConfig] = useState<LLMConfig | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadFailed, setLoadFailed] = useState(false);
  const [saving, setSaving] = useState(false);

  const [apiKey, setApiKey] = useState("");
  const [baseUrl, setBaseUrl] = useState("https://api.deepseek.com");
  const [model, setModel] = useState("deepseek-chat");
  const [fastModel, setFastModel] = useState("");
  const [visionModel, setVisionModel] = useState("");
  const [visionEnabled, setVisionEnabled] = useState(false);
  const [allowSharedFallback, setAllowSharedFallback] = useState(true);
  const [showAdvanced, setShowAdvanced] = useState(true);
  const [showBaseUrl, setShowBaseUrl] = useState(false);
  const [tavilyKey, setTavilyKey] = useState("");
  const [confirmClear, setConfirmClear] = useState<"api" | "tavily" | null>(null);
  const [probe, setProbe] = useState<AvailableModelsOut | null>(null);
  const [probingModels, setProbingModels] = useState(false);

  const loadAvailableModels = useCallback(async () => {
    setProbingModels(true);
    try {
      const avail = await api.getAvailableModels();
      setProbe(avail);
    } catch {
      // 静默降级
    } finally {
      setProbingModels(false);
    }
  }, []);

  const modelChoices = useMemo(() => {
    const raw = probe?.models ?? [];
    return Array.from(new Set([model, fastModel, visionModel, ...raw].map((m) => m.trim()).filter(Boolean)));
  }, [probe?.models, model, fastModel, visionModel]);

  const loadConfig = useCallback(async () => {
    setLoading(true);
    setLoadFailed(false);
    try {
      const data = await api.getLLMConfig();
      setConfig(data);
      setBaseUrl(data.base_url || "https://api.deepseek.com");
      setModel(data.model || "deepseek-chat");
      setFastModel(data.fast_model ?? "");
      setVisionModel(data.vision_model ?? "");
      setVisionEnabled(Boolean(data.vision_enabled));
      setAllowSharedFallback(data.allow_shared_llm_fallback ?? true);
    } catch (error) {
      setLoadFailed(true);
      toast(error);
    } finally {
      setLoading(false);
    }
  }, [toast]);

  useEffect(() => {
    void loadConfig();
    void loadAvailableModels();
  }, [loadConfig, loadAvailableModels]);

  async function handleSave(options?: { clearApiKey?: boolean; clearTavilyKey?: boolean }) {
    const nextBaseUrl = baseUrl.trim() || "https://api.deepseek.com";
    const baseUrlChanged = Boolean(config) && nextBaseUrl !== config?.base_url;
    if (!options?.clearApiKey && !options?.clearTavilyKey && baseUrlChanged && config?.configured && !apiKey.trim()) {
      toast("更改接口地址时，请填写新地址对应的主模型 API 密钥（留空不会沿用旧密钥）。", "error");
      return;
    }
    setSaving(true);
    try {
      const updated = await api.updateLLMConfig({
        api_key: options?.clearApiKey ? null : apiKey.trim() || null,
        clear_api_key: Boolean(options?.clearApiKey),
        base_url: nextBaseUrl,
        model: model.trim() || "deepseek-chat",
        fast_model: fastModel.trim(),
        vision_enabled: visionEnabled,
        vision_model: visionEnabled ? visionModel.trim() : "",
        allow_shared_llm_fallback: allowSharedFallback,
        tavily_api_key: options?.clearTavilyKey ? null : tavilyKey.trim() || null,
        clear_tavily_key: Boolean(options?.clearTavilyKey),
      });
      setConfig(updated);
      setApiKey("");
      setTavilyKey("");
      setBaseUrl(updated.base_url);
      setModel(updated.model);
      setFastModel(updated.fast_model ?? "");
      setVisionModel(updated.vision_model ?? "");
      setVisionEnabled(updated.vision_enabled);
      setAllowSharedFallback(updated.allow_shared_llm_fallback ?? allowSharedFallback);
      toast("模型与密钥配置已保存并立即生效。", "success");
      void loadAvailableModels();
      onSaved?.();
    } catch (error) {
      toast(error);
    } finally {
      setSaving(false);
    }
  }

  const isSiteShared = authEnabled && isAdmin;
  const showModel = section === "all" || section === "model";
  const showExtensions = section === "all" || section === "extensions";

  if (!loading && config && config.can_edit === false) {
    return <PersonalLLMConfigPanel onSaved={onSaved} />;
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-4">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-base font-semibold text-text">模型与 API 密钥</h2>
            <Badge tone="neutral">
              {isSiteShared ? "默认配置" : "本机配置"}
            </Badge>
          </div>
          <p className="mt-1 text-xs text-muted">
            填入你自己的 API 密钥与模型名称，保存后热生效；官方服务无需手动填写接口地址。
          </p>
        </div>
        <span
          className={`rounded-control px-2.5 py-1 text-xs font-medium ${
            config?.configured ? "bg-surface text-accent border border-accent/30" : "border border-line bg-surface text-muted"
          }`}
        >
          {config?.configured ? `已配置 (${config.api_key_masked})` : "未配置密钥"}
        </span>
      </div>

      {loading && !config ? (
        <Skeleton rows={3} />
      ) : loadFailed && !config ? (
        <div role="alert" className="flex flex-wrap items-center justify-between gap-3 rounded-row border border-negative/40 bg-surface p-4 text-sm text-negative">
          <span>模型配置读取失败，已禁用保存以避免覆盖原有配置。</span>
          <Button variant="secondary" className="min-h-11 sm:min-h-9" onClick={() => void loadConfig()}>
            重试
          </Button>
        </div>
      ) : (
        <>

      {showModel && (
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-xs text-muted">快速预设</span>
        {LLM_PRESETS.map((preset) => (
          <button
            key={preset.label}
            type="button"
            disabled={loading || saving}
            onClick={() => {
              setBaseUrl(preset.baseUrl);
              setModel(preset.model);
              setVisionEnabled(preset.vision);
              if (preset.label === "OpenAI 兼容") setShowBaseUrl(true);
            }}
            className="rounded-control border border-line bg-surface px-2.5 py-1 text-xs text-text transition-colors hover:border-accent"
          >
            {"adminLabel" in preset ? preset.adminLabel : preset.label}
          </button>
        ))}
      </div>
      )}

      <div className="divide-y divide-line border-t border-b border-line">
        {showModel && (
          <>
        <div className="grid gap-2 py-3.5 sm:grid-cols-[180px_1fr] sm:items-center">
          <div>
            <div className="text-sm font-medium text-text">主模型 API 密钥</div>
            <div className="text-xs text-muted">DeepSeek / OpenAI 兼容</div>
          </div>
          <input
            type="text"
            autoComplete="off"
            spellCheck={false}
            data-lpignore="true"
            data-1p-ignore="true"
            style={{ WebkitTextSecurity: "disc" } as React.CSSProperties}
            disabled={loading || saving}
            value={apiKey}
            onChange={(event) => setApiKey(event.target.value)}
            placeholder={
              config?.configured
                ? `已保存 ${config.api_key_masked}，留空保持不变`
                : "请输入 sk-... 密钥"
            }
            className="h-9 w-full text-sm"
          />
        </div>

        <div className="py-2.5">
          <button
            type="button"
            onClick={() => setShowBaseUrl((v) => !v)}
            className="text-xs font-medium text-accent hover:underline"
          >
            {showBaseUrl ? "收起自定义接口地址" : "自定义接口地址 / 中转端点（可选）"}
          </button>
          {showBaseUrl && (
            <div className="mt-2.5 grid gap-2 sm:grid-cols-[180px_1fr] sm:items-center">
              <div>
                <div className="text-sm font-medium text-text">接口地址 (Base URL)</div>
                <div className="text-xs text-muted">官方预设已自动匹配，中转站可在此修改</div>
              </div>
              <input
                type="url"
                disabled={loading || saving}
                value={baseUrl}
                onChange={(event) => setBaseUrl(event.target.value)}
                placeholder="https://api.deepseek.com"
                className="h-9 w-full text-sm"
              />
            </div>
          )}
        </div>

        <div className="grid gap-2 py-3.5 sm:grid-cols-[180px_1fr] sm:items-center">
          <div>
            <div className="text-sm font-medium text-text">模型名称 (Model)</div>
            <div className="text-xs text-muted">下拉选择或直接输入模型 ID</div>
          </div>
          <ModelSelectInput
            disabled={loading || saving}
            value={model}
            onChange={setModel}
            models={modelChoices}
            probeSource={probe?.source}
            probing={probingModels}
            onRefresh={() => void loadAvailableModels()}
            placeholder="deepseek-chat"
            roleHint="main"
          />
        </div>

        <div className="grid gap-2 py-3.5 sm:grid-cols-[180px_minmax(0,1fr)] sm:items-start">
          <label htmlFor={fastModelId} className="text-sm font-medium text-text sm:pt-2">
            轻量快模型（可选）
          </label>
          <div>
            <ModelSelectInput
              id={fastModelId}
              ariaDescribedBy={`${fastModelId}-hint`}
              disabled={loading || saving}
              value={fastModel}
              onChange={setFastModel}
              models={modelChoices}
              probeSource={probe?.source}
              probing={probingModels}
              onRefresh={() => void loadAvailableModels()}
              placeholder="留空则默认复用主模型"
              roleHint="fast"
            />
            <p id={`${fastModelId}-hint`} className="mt-1 text-sm text-muted">
              用于资料分类、联网改写与归档分段压缩提速；留空自动使用主模型
            </p>
          </div>
        </div>
          </>
        )}

        {showExtensions && (
          <>
        <div className="grid gap-2 py-3.5 sm:grid-cols-[180px_1fr] sm:items-start">
          <div className="text-sm font-medium text-text">单密钥多模态识图</div>
          <div className="space-y-2.5">
            <label className="flex items-start gap-2.5 text-sm">
              <input
                type="checkbox"
                className="mt-1"
                checked={visionEnabled}
                disabled={loading || saving}
                onChange={(event) => setVisionEnabled(event.target.checked)}
              />
              <span className="text-xs leading-5 text-muted">
                开启后复用上方同一个密钥进行拍照公式/图文转录（适合 DeepSeek V4、GPT-4o 等视觉模型）；关闭则使用本地离线 OCR。
              </span>
            </label>
            {visionEnabled && (
              <div className="space-y-1">
                <div className="text-xs font-medium text-text">视觉识图模型（Vision Model）</div>
                <ModelSelectInput
                  disabled={loading || saving}
                  value={visionModel}
                  onChange={setVisionModel}
                  models={modelChoices}
                  probeSource={probe?.source}
                  probing={probingModels}
                  onRefresh={() => void loadAvailableModels()}
                  placeholder="留空则复用主模型进行识图"
                  roleHint="vision"
                />
              </div>
            )}
          </div>
        </div>
        {isSiteShared && (
          <label className="flex items-start gap-2.5 py-3.5">
            <input
              type="checkbox"
              role="switch"
              className="mt-1"
              checked={allowSharedFallback}
              disabled={loading || saving}
              aria-describedby={fallbackHintId}
              onChange={(event) => setAllowSharedFallback(event.target.checked)}
            />
            <span>
              <span className="block text-sm font-medium text-text">允许普通成员使用站点共享体验额度</span>
              <span id={fallbackHintId} className="mt-1 block text-sm text-muted">
                关闭后，未配置个人密钥的普通成员将无法消耗你的共享额度
              </span>
            </span>
          </label>
        )}
          </>
        )}
      </div>

      {showExtensions && (
      <div>
        {section === "all" && (
          <button
            type="button"
            onClick={() => setShowAdvanced((prev) => !prev)}
            className="text-xs font-medium text-accent hover:underline"
          >
            {showAdvanced ? "收起可选扩展（联网搜索与存储目录）" : "展开可选扩展（联网搜索 Tavily 与存储目录）"}
          </button>
        )}

        {(showAdvanced || section === "extensions") && (
          <div className="mt-3 space-y-3 rounded-row border border-line bg-surface p-3.5 text-sm">
            <label className="block">
              <span className="mb-1 flex flex-wrap items-center justify-between gap-2 text-xs font-medium text-text">
                <span>
                  联网搜索 Tavily 密钥（可选 · {config?.tavily_configured ? `已配置 ${config.tavily_key_masked}` : "未配置"}）
                </span>
                <a
                  href="https://app.tavily.com/home"
                  target="_blank"
                  rel="noopener noreferrer"
                  className="font-medium text-accent hover:underline"
                >
                  前往 Tavily 免费获取 ↗
                </a>
              </span>
              <div className="flex flex-wrap gap-2">
                <input
                  type="text"
                  autoComplete="off"
                  spellCheck={false}
                  data-lpignore="true"
                  data-1p-ignore="true"
                  style={{ WebkitTextSecurity: "disc" } as React.CSSProperties}
                  disabled={loading || saving}
                  value={tavilyKey}
                  onChange={(event) => setTavilyKey(event.target.value)}
                  placeholder={config?.tavily_configured ? "留空保持不变" : "tvly-...（不填不影响本地资料教学）"}
                  className="h-9 min-w-[220px] flex-1 text-sm"
                />
                {config?.tavily_configured && (
                  <Button variant="secondary" busy={saving} onClick={() => setConfirmClear("tavily")}>
                    清除搜索密钥
                  </Button>
                )}
              </div>
            </label>
            <details className="rounded-control border border-line bg-ground px-3 py-2 text-xs leading-5 text-muted">
              <summary className="w-fit cursor-pointer font-medium text-text">1 分钟免费配置 Tavily 教程</summary>
              <ol className="mt-1.5 list-decimal space-y-1 pl-4">
                <li>点击上方「前往 Tavily 免费获取」，使用邮箱或 GitHub / Google 登录（每月免费 1,000 次检索）。</li>
                <li>在 API Keys 区域生成并复制 <code className="rounded bg-surface px-1 py-0.5 text-[11px] text-text">tvly-</code> 开头的密钥。</li>
                <li>粘贴到上方输入框后点击「保存配置」，全站联网检索即刻生效。</li>
              </ol>
            </details>
            {config?.data_dir && (
              <p className="text-xs text-muted">
                本地数据目录：<code className="rounded bg-ground px-1.5 py-0.5 text-text">{config.data_dir}</code>
              </p>
            )}
          </div>
        )}
      </div>
      )}

      <div className="flex flex-wrap items-center gap-3 pt-1">
        <Button busy={saving} disabled={loading || loadFailed || !config} className="min-h-11 sm:min-h-9" onClick={() => void handleSave()}>
          保存并立即生效
        </Button>
        {showModel && config?.configured && (
          <Button variant="secondary" busy={saving} disabled={loading || loadFailed} className="min-h-11 sm:min-h-9" onClick={() => setConfirmClear("api")}>
            清除已存密钥
          </Button>
        )}
      </div>
      {confirmClear && (
        <ConfirmActionDialog
          title={confirmClear === "api" ? "清除主模型密钥？" : "清除联网搜索密钥？"}
          confirmLabel="确认清除"
          description={
            confirmClear === "api"
              ? isSiteShared
                ? "清除后全站共享 AI 能力将暂停，未单独配置个人密钥的成员将无法继续对话和出题，直到重新填写站点密钥。"
                : "清除后本机 AI 教学、识图与记忆整理功能将无法调用模型，直到重新配置密钥。"
              : "清除后全站/本机 Tavily 联网检索将不可用，仅可使用本地资料库内容，不影响离线教学。"
          }
          onConfirm={() => handleSave(confirmClear === "api" ? { clearApiKey: true } : { clearTavilyKey: true })}
          onClose={() => setConfirmClear(null)}
        />
      )}
        </>
      )}
    </div>
  );
}
