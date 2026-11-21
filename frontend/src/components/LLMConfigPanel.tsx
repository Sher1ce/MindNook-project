import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { LLMConfig } from "../api/types";
import { Button } from "./Button";
import { Card } from "./Card";
import { useToast } from "./Toast";

const PRESETS = [
  { label: "DeepSeek 默认", baseUrl: "https://api.deepseek.com", model: "deepseek-chat", vision: true },
  { label: "DeepSeek 推理", baseUrl: "https://api.deepseek.com", model: "deepseek-reasoner", vision: false },
  { label: "OpenAI 兼容", baseUrl: "https://api.openai.com/v1", model: "gpt-4o", vision: true },
] as const;

export function LLMConfigPanel({ onSaved }: { onSaved?: () => void }) {
  const toast = useToast();
  const [config, setConfig] = useState<LLMConfig | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  const [apiKey, setApiKey] = useState("");
  const [baseUrl, setBaseUrl] = useState("https://api.deepseek.com");
  const [model, setModel] = useState("deepseek-chat");
  const [visionEnabled, setVisionEnabled] = useState(false);
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [tavilyKey, setTavilyKey] = useState("");

  useEffect(() => {
    let live = true;
    void api.getLLMConfig()
      .then((data) => {
        if (!live) return;
        setConfig(data);
        setBaseUrl(data.base_url || "https://api.deepseek.com");
        setModel(data.model || "deepseek-chat");
        setVisionEnabled(Boolean(data.vision_enabled));
      })
      .catch((error) => {
        if (live) toast(error);
      })
      .finally(() => {
        if (live) setLoading(false);
      });
    return () => {
      live = false;
    };
  }, [toast]);

  async function handleSave(options?: { clearApiKey?: boolean; clearTavilyKey?: boolean }) {
    setSaving(true);
    try {
      const updated = await api.updateLLMConfig({
        api_key: options?.clearApiKey ? null : apiKey.trim() || null,
        clear_api_key: Boolean(options?.clearApiKey),
        base_url: baseUrl.trim() || "https://api.deepseek.com",
        model: model.trim() || "deepseek-chat",
        vision_enabled: visionEnabled,
        tavily_api_key: options?.clearTavilyKey ? null : tavilyKey.trim() || null,
        clear_tavily_key: Boolean(options?.clearTavilyKey),
      });
      setConfig(updated);
      setApiKey("");
      setTavilyKey("");
      setBaseUrl(updated.base_url);
      setModel(updated.model);
      setVisionEnabled(updated.vision_enabled);
      toast("模型与密钥配置已保存并立即生效，无需重启服务。", "success");
      onSaved?.();
    } catch (error) {
      toast(error);
    } finally {
      setSaving(false);
    }
  }

  return (
    <Card className="mb-6">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <h2 className="font-semibold">模型与 API 密钥配置</h2>
          <p className="mt-1 text-sm leading-7 text-muted">
            只需填写一个主模型 API 密钥即可驱动全流程教学与工具链；保存后即时生效，无需手动编辑 .env 或重启程序。
          </p>
        </div>
        <span
          className={`rounded-control px-2.5 py-1 text-xs font-medium ${
            config?.configured ? "bg-accent text-accent-ink" : "border border-line bg-surface text-muted"
          }`}
        >
          {config?.configured ? `已配置密钥 (${config.api_key_masked})` : "尚未配置密钥"}
        </span>
      </div>

      <div className="mt-4 flex flex-wrap items-center gap-2">
        <span className="text-xs text-muted">常用预设：</span>
        {PRESETS.map((preset) => (
          <button
            key={preset.label}
            type="button"
            disabled={loading || saving}
            onClick={() => {
              setBaseUrl(preset.baseUrl);
              setModel(preset.model);
              setVisionEnabled(preset.vision);
            }}
            className="rounded-control border border-line bg-ground px-2.5 py-1 text-xs text-text transition-colors hover:border-accent"
          >
            {preset.label}
          </button>
        ))}
      </div>

      <div className="mt-4 grid gap-4 sm:grid-cols-2">
        <label className="block sm:col-span-2">
          <span className="mb-1.5 block text-sm font-medium">
            主模型 API 密钥 <span className="text-xs font-normal text-muted">（必填，如 DeepSeek / OpenAI 兼容 Key）</span>
          </span>
          <input
            type="password"
            autoComplete="off"
            disabled={loading || saving}
            value={apiKey}
            onChange={(event) => setApiKey(event.target.value)}
            placeholder={
              config?.configured
                ? `当前已保存 ${config.api_key_masked}，留空则保持不变，输入新密钥可覆盖`
                : "请输入 sk-... 密钥"
            }
            className="w-full rounded-control border border-control bg-ground px-3 py-2 text-sm text-text focus:border-accent focus:outline-none"
          />
        </label>

        <label className="block">
          <span className="mb-1.5 block text-sm font-medium">接口地址 (Base URL)</span>
          <input
            type="url"
            disabled={loading || saving}
            value={baseUrl}
            onChange={(event) => setBaseUrl(event.target.value)}
            placeholder="https://api.deepseek.com"
            className="w-full rounded-control border border-control bg-ground px-3 py-2 text-sm text-text focus:border-accent focus:outline-none"
          />
        </label>

        <label className="block">
          <span className="mb-1.5 block text-sm font-medium">模型名称 (Model)</span>
          <input
            type="text"
            disabled={loading || saving}
            value={model}
            onChange={(event) => setModel(event.target.value)}
            placeholder="deepseek-chat"
            className="w-full rounded-control border border-control bg-ground px-3 py-2 text-sm text-text focus:border-accent focus:outline-none"
          />
        </label>
      </div>

      <label className="mt-4 flex items-start gap-2 text-sm">
        <input
          type="checkbox"
          className="mt-1"
          checked={visionEnabled}
          disabled={loading || saving}
          onChange={(event) => setVisionEnabled(event.target.checked)}
        />
        <span>
          启用单密钥多模态识图
          <span className="mt-0.5 block text-[13px] text-muted">
            开启后直接复用上方同一个 API 密钥与模型进行拍照公式/图文转录（适合 DeepSeek V4、GPT-4o 等支持视觉的模型）；关闭则仅使用本地离线 OCR。
          </span>
        </span>
      </label>

      <div className="mt-4 border-t border-line pt-3">
        <button
          type="button"
          onClick={() => setShowAdvanced((prev) => !prev)}
          className="text-xs font-medium text-accent hover:underline"
        >
          {showAdvanced ? "收起可选扩展配置（联网搜索与存储路径）" : "展开可选扩展配置（联网搜索 Tavily 与本地数据目录）"}
        </button>

        {showAdvanced && (
          <div className="mt-3 space-y-3 rounded-panel border border-line bg-surface p-3.5 text-sm">
            <label className="block">
              <span className="mb-1 block text-sm font-medium">
                联网搜索 Tavily API 密钥{" "}
                <span className="text-xs font-normal text-muted">
                  （可选，{config?.tavily_configured ? `已配置 ${config.tavily_key_masked}` : "未配置"}）
                </span>
              </span>
              <div className="flex flex-wrap gap-2">
                <input
                  type="password"
                  autoComplete="off"
                  disabled={loading || saving}
                  value={tavilyKey}
                  onChange={(event) => setTavilyKey(event.target.value)}
                  placeholder={config?.tavily_configured ? "留空保持不变，输入新密钥可更新" : "tvly-...（不填不影响本地资料教学）"}
                  className="min-w-[240px] flex-1 rounded-control border border-control bg-ground px-3 py-1.5 text-sm text-text focus:border-accent focus:outline-none"
                />
                {config?.tavily_configured && (
                  <Button
                    variant="secondary"
                    busy={saving}
                    onClick={() => void handleSave({ clearTavilyKey: true })}
                  >
                    清除搜索密钥
                  </Button>
                )}
              </div>
            </label>
            {config?.data_dir && (
              <p className="text-xs text-muted">
                当前本地数据目录：<code className="rounded bg-ground px-1.5 py-0.5 text-text">{config.data_dir}</code>
              </p>
            )}
          </div>
        )}
      </div>

      <div className="mt-5 flex flex-wrap items-center gap-3">
        <Button busy={saving} disabled={loading} onClick={() => void handleSave()}>
          保存并立即生效
        </Button>
        {config?.configured && (
          <Button
            variant="secondary"
            busy={saving}
            disabled={loading}
            onClick={() => void handleSave({ clearApiKey: true })}
          >
            清除已存密钥
          </Button>
        )}
      </div>
    </Card>
  );
}
