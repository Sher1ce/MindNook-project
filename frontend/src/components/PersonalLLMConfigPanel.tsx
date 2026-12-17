import { useCallback, useEffect, useId, useMemo, useState, type FormEvent } from "react";
import { api } from "../api/client";
import type { AvailableModelsOut, LLMEffectiveSource, UserLLMConfig, UserLLMConfigUpdate } from "../api/types";
import { Badge } from "./Badge";
import { Button } from "./Button";
import { ModelSelectInput } from "./ModelSelectInput";
import { Skeleton } from "./Skeleton";
import { useToast } from "./Toast";

export const LLM_PRESETS = [
  { label: "DeepSeek 默认", baseUrl: "https://api.deepseek.com", model: "deepseek-chat", vision: true },
  { label: "DeepSeek 推理", baseUrl: "https://api.deepseek.com", model: "deepseek-reasoner", vision: false },
  {
    label: "智谱免费", adminLabel: "智谱免费 (GLM-4-Flash)",
    baseUrl: "https://open.bigmodel.cn/api/paas/v4", model: "glm-4-flash", vision: false,
  },
  { label: "OpenAI 兼容", baseUrl: "https://api.openai.com/v1", model: "gpt-4o", vision: true },
] as const;

const SOURCE_LABELS: Record<LLMEffectiveSource, string> = {
  personal: "当前使用：个人密钥（不限次）",
  shared: "当前使用：站点体验额度",
  none: "未配置密钥",
};

const SEARCH_SOURCE_LABELS: Record<LLMEffectiveSource, string> = {
  personal: "当前使用个人检索密钥。",
  shared: "当前使用站点检索额度。",
  none: "联网检索尚未配置密钥。",
};

function configFields(config: UserLLMConfig) {
  return {
    baseUrl: config.base_url,
    model: config.model,
    fastModel: config.fast_model,
    visionModel: config.vision_model ?? "",
    visionEnabled: config.vision_enabled,
    apiKey: "",
    tavilyKey: "",
  };
}

export function PersonalLLMConfigPanel({ onSaved }: { onSaved?: () => void }) {
  const toast = useToast();
  const baseUrlHintId = useId();
  const [config, setConfig] = useState<UserLLMConfig>();
  const [showBaseUrl, setShowBaseUrl] = useState(false);
  const [fields, setFields] = useState<ReturnType<typeof configFields>>();
  const [attempt, setAttempt] = useState(0);
  const [loadFailed, setLoadFailed] = useState(false);
  const [pending, setPending] = useState<"save" | "clear" | "reset" | null>(null);
  const [probe, setProbe] = useState<AvailableModelsOut | null>(null);
  const [probingModels, setProbingModels] = useState(false);

  const loadAvailableModels = useCallback(async () => {
    setProbingModels(true);
    try {
      const avail = await api.getAvailableModels();
      setProbe(avail);
    } catch {
      // 静默降级：保留已有候选并支持手动输入
    } finally {
      setProbingModels(false);
    }
  }, []);

  useEffect(() => {
    void loadAvailableModels();
  }, [loadAvailableModels]);

  const modelChoices = useMemo(() => {
    const raw = probe?.models ?? [];
    return Array.from(new Set([
      fields?.model ?? "",
      fields?.fastModel ?? "",
      fields?.visionModel ?? "",
      ...raw,
    ].map((m) => m.trim()).filter(Boolean)));
  }, [probe?.models, fields?.model, fields?.fastModel, fields?.visionModel]);

  useEffect(() => {
    let live = true;
    void api.getMyLLMConfig()
      .then((data) => {
        if (!live) return;
        setConfig(data);
        setFields(configFields(data));
      })
      .catch(() => {
        if (live) setLoadFailed(true);
      });
    return () => {
      live = false;
    };
  }, [attempt]);

  async function mutate(action: NonNullable<typeof pending>, body?: UserLLMConfigUpdate) {
    setPending(action);
    try {
      const updated = action === "reset"
        ? await api.deleteMyLLMConfig()
        : await api.updateMyLLMConfig(body ?? { clear_api_key: true });
      setConfig(updated);
      setFields(configFields(updated));
      toast({
        save: "个人配置已保存。",
        clear: "个人主密钥已清空。",
        reset: "已恢复站点默认配置。",
      }[action], "success");
      void loadAvailableModels();
      onSaved?.();
    } catch (error) {
      toast(error);
    } finally {
      setPending(null);
    }
  }

  function handleSave(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!config || !fields || pending) return;
    const baseUrl = fields.baseUrl.trim();
    const apiKey = fields.apiKey.trim();
    const model = fields.model.trim();
    const fastModel = fields.fastModel.trim();
    const visionModel = fields.visionModel.trim();
    const baseUrlChanged = baseUrl !== config.base_url;
    const modelChanged = model !== config.model;
    const visionModelChanged = visionModel !== (config.vision_model ?? "");
    if (baseUrlChanged && baseUrl && !/^https:\/\//i.test(baseUrl)) {
      toast("云端自定义接口地址必须使用 https://。");
      return;
    }
    if (baseUrlChanged && config.configured && !apiKey) {
      toast("更改接口地址时，请填写该地址对应的主模型 API 密钥。");
      return;
    }
    void mutate("save", {
      api_key: apiKey || undefined,
      base_url: baseUrlChanged ? baseUrl : undefined,
      model: modelChanged ? model : undefined,
      fast_model: fastModel !== config.fast_model ? fastModel : undefined,
      vision_model: fields.visionEnabled
        ? (visionModelChanged ? visionModel : undefined)
        : (config.vision_model ? "" : undefined),
      vision_enabled: fields.visionEnabled !== config.vision_enabled ||
        (fields.visionEnabled && (modelChanged || visionModelChanged || (apiKey && !config.configured)))
        ? fields.visionEnabled : undefined,
      tavily_api_key: fields.tavilyKey.trim() || undefined,
    });
  }

  return (
    <div className="space-y-5">
      <header className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-4">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-base font-semibold text-text">我的模型与 API 密钥</h2>
            <Badge tone="positive">个人密钥</Badge>
          </div>
          {config && (
            <p className="mt-1 text-sm text-muted">
              仅对当前账号生效 · {config.allow_shared_llm_fallback
                ? "个人密钥优先，站点体验额度可用时自动补充。"
                : "站点体验额度已关闭，请配置自己的 API 密钥。"}
            </p>
          )}
        </div>
        {config && (
          <span role="status" className="rounded-control border border-line bg-surface px-2.5 py-1 text-xs font-medium text-accent">
            {SOURCE_LABELS[config.effective_source]}
          </span>
        )}
      </header>
      {loadFailed && (
        <div className="flex flex-wrap items-center gap-3">
          <p role="alert" className="text-sm text-negative">个人配置加载失败，请重试。</p>
          <Button variant="secondary" onClick={() => { setLoadFailed(false); setAttempt(attempt + 1); }}>重试</Button>
        </div>
      )}
      {!config && !loadFailed && <Skeleton rows={3} rowClassName="h-9" label="正在加载个人模型配置" />}
      {config && fields && (
        <form onSubmit={handleSave}>
          <fieldset disabled={pending !== null} className="min-w-0 space-y-5">
            <legend className="sr-only">个人模型配置</legend>
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs text-muted">快速预设</span>
              {LLM_PRESETS.map(({ label, baseUrl, model, vision }) => (
                <Button
                  key={label}
                  variant="secondary"
                  onClick={() => {
                    setFields({ ...fields, baseUrl, model, visionEnabled: vision });
                    if (label === "OpenAI 兼容") setShowBaseUrl(true);
                  }}
                >
                  {label}
                </Button>
              ))}
            </div>
            <div className="divide-y divide-line border-y border-line">
              <label className="grid gap-2 py-3.5 sm:grid-cols-[180px_minmax(0,1fr)] sm:items-center">
                <span className="text-sm font-medium text-text">主模型 API 密钥</span>
                <input
                  type="text"
                  autoComplete="off"
                  spellCheck={false}
                  data-lpignore="true"
                  data-1p-ignore="true"
                  style={{ WebkitTextSecurity: "disc" } as React.CSSProperties}
                  maxLength={300}
                  value={fields.apiKey}
                  onChange={(event) => setFields({ ...fields, apiKey: event.target.value })}
                  placeholder={config.configured ? `已保存 ${config.api_key_masked}，留空保留` : "请输入个人密钥"}
                  className="h-9 w-full min-w-0 text-sm"
                />
              </label>
              <div className="py-2.5">
                <button
                  type="button"
                  onClick={() => setShowBaseUrl((v) => !v)}
                  className="text-xs font-medium text-accent hover:underline"
                >
                  {showBaseUrl ? "收起自定义接口地址" : "自定义接口地址 / 中转端点（可选）"}
                </button>
                {showBaseUrl && (
                  <label className="mt-2.5 grid gap-2 sm:grid-cols-[180px_minmax(0,1fr)] sm:items-center">
                    <span>
                      <span className="block text-sm font-medium text-text">接口地址 (Base URL)</span>
                      <span id={baseUrlHintId} className="mt-1 block text-sm text-muted">云端自定义地址须使用 https://</span>
                    </span>
                    <input
                      type="url"
                      aria-describedby={baseUrlHintId}
                      maxLength={300}
                      value={fields.baseUrl}
                      onChange={(event) => setFields({ ...fields, baseUrl: event.target.value })}
                      placeholder="https://api.deepseek.com"
                      className="h-9 w-full min-w-0 text-sm"
                    />
                  </label>
                )}
              </div>
              <div className="grid gap-2 py-3.5 sm:grid-cols-[180px_minmax(0,1fr)] sm:items-center">
                <span className="text-sm font-medium text-text">主模型名称</span>
                <ModelSelectInput
                  value={fields.model}
                  onChange={(next) => setFields({ ...fields, model: next })}
                  models={modelChoices}
                  probeSource={probe?.source}
                  probing={probingModels}
                  onRefresh={() => void loadAvailableModels()}
                  placeholder="deepseek-chat"
                  roleHint="main"
                />
              </div>
            </div>
            <details open>
              <summary className="w-fit cursor-pointer text-sm font-medium text-accent">高级设置（含快模型、视觉模型与 Tavily 联网）</summary>
              <div className="mt-3 space-y-3 rounded-control border border-line bg-surface p-3.5">
                <div className="space-y-1">
                  <span className="block text-sm font-medium text-text">轻量快模型</span>
                  <ModelSelectInput
                    value={fields.fastModel}
                    onChange={(next) => setFields({ ...fields, fastModel: next })}
                    models={modelChoices}
                    probeSource={probe?.source}
                    probing={probingModels}
                    onRefresh={() => void loadAvailableModels()}
                    placeholder="可选，留空自动复用主模型"
                    roleHint="fast"
                  />
                </div>
                <label className="flex items-center gap-2.5 text-sm font-medium text-text">
                  <input
                    type="checkbox"
                    role="switch"
                    checked={fields.visionEnabled}
                    onChange={(event) => setFields({ ...fields, visionEnabled: event.target.checked })}
                  />
                  多模态识图开关
                </label>
                {fields.visionEnabled && (
                  <div className="space-y-1">
                    <span className="block text-sm font-medium text-text">视觉识图模型（Vision Model）</span>
                    <ModelSelectInput
                      value={fields.visionModel}
                      onChange={(next) => setFields({ ...fields, visionModel: next })}
                      models={modelChoices}
                      probeSource={probe?.source}
                      probing={probingModels}
                      onRefresh={() => void loadAvailableModels()}
                      placeholder="可选，留空复用主模型进行拍照识图"
                      roleHint="vision"
                    />
                  </div>
                )}
                <label className="block space-y-1">
                  <span className="flex flex-wrap items-center justify-between gap-2 text-sm font-medium text-text">
                    <span>Tavily 联网检索密钥</span>
                    <a
                      href="https://app.tavily.com/home"
                      target="_blank"
                      rel="noopener noreferrer"
                      className="text-xs font-medium text-accent hover:underline"
                    >
                      前往 Tavily 免费获取 ↗
                    </a>
                  </span>
                  <span className="block text-sm text-muted">{SEARCH_SOURCE_LABELS[config.tavily_effective_source]}</span>
                  <input
                    type="text"
                    autoComplete="off"
                    spellCheck={false}
                    data-lpignore="true"
                    data-1p-ignore="true"
                    style={{ WebkitTextSecurity: "disc" } as React.CSSProperties}
                    maxLength={300}
                    value={fields.tavilyKey}
                    onChange={(event) => setFields({ ...fields, tavilyKey: event.target.value })}
                    placeholder={config.tavily_configured ? `已保存 ${config.tavily_key_masked}，留空保留` : "tvly-...（可选，不填不影响本地资料教学）"}
                    className="h-9 w-full min-w-0 text-sm"
                  />
                </label>
                <details className="rounded-control border border-line bg-ground px-3 py-2 text-xs leading-5 text-muted">
                  <summary className="w-fit cursor-pointer font-medium text-text">1 分钟免费配置 Tavily 教程</summary>
                  <ol className="mt-1.5 list-decimal space-y-1 pl-4">
                    <li>点击上方「前往 Tavily 免费获取」，使用邮箱或 GitHub / Google 账号登录（每月赠送 1,000 次免费搜索，无需绑卡）。</li>
                    <li>在控制台 API Keys 页面点击复制 <code className="rounded bg-surface px-1 py-0.5 text-[11px] text-text">tvly-</code> 开头的密钥。</li>
                    <li>粘贴到上方输入框并点击「保存个人配置」，即可开启个人联网检索且不消耗站点共享额度。</li>
                  </ol>
                </details>
              </div>
            </details>
            <div className="flex flex-wrap items-center gap-3">
              <Button type="submit" busy={pending === "save"}>保存个人配置</Button>
              {config.configured && (
                <Button variant="secondary" busy={pending === "clear"} onClick={() => void mutate("clear")}>
                  清空个人主密钥
                </Button>
              )}
              {(config.configured || config.tavily_configured) && (
                <Button variant="secondary" busy={pending === "reset"} onClick={() => void mutate("reset")}>
                  恢复站点默认
                </Button>
              )}
            </div>
          </fieldset>
        </form>
      )}
    </div>
  );
}
