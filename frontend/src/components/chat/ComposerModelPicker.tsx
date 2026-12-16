import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Check, ChevronDown, Cpu, RefreshCw, Search, Settings2 } from "lucide-react";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { api } from "../../api/client";
import type { AvailableModelsOut, ThoughtDetail, UserLLMConfig } from "../../api/types";
import { useAuth } from "../../contexts/AuthContext";
import { useToast } from "../Toast";
import { uiSpring } from "./motion";

interface ModelOption {
  id: string;
  label: string;
  tag?: string;
}

function modelTag(id: string, currentModel: string, fastModel: string): string | undefined {
  if (id === currentModel) return "当前";
  if (id === fastModel) return "快模型";
  if (id.includes("reasoner") || id.includes("r1")) return "深度推理";
  if (id.includes("flash") || id.includes("mini")) return "轻量";
  return undefined;
}

function formatPillLabel(model: string, source: string): string {
  if (!model && source === "none") return "未配置模型";
  return model || "默认模型";
}

export function ComposerModelPicker({
  disabled,
  thoughtDetail,
  thoughtOptions,
  onThoughtDetailChange,
}: {
  disabled: boolean;
  thoughtDetail: ThoughtDetail;
  thoughtOptions: readonly { value: ThoughtDetail; label: string }[];
  onThoughtDetailChange: (value: ThoughtDetail) => void;
}) {
  const { user } = useAuth();
  const toast = useToast();
  const reduceMotion = useReducedMotion();
  const [open, setOpen] = useState(false);
  const [saving, setSaving] = useState(false);
  const [probing, setProbing] = useState(false);
  const [query, setQuery] = useState("");
  const [config, setConfig] = useState<UserLLMConfig | null>(null);
  const [probe, setProbe] = useState<AvailableModelsOut | null>(null);
  const rootRef = useRef<HTMLDivElement>(null);

  const loadModels = useCallback(async () => {
    setProbing(true);
    try {
      const [cfg, avail] = await Promise.all([
        api.getMyLLMConfig().catch(() => null),
        api.getAvailableModels().catch(() => null),
      ]);
      if (cfg) setConfig(cfg);
      if (avail) setProbe(avail);
    } finally {
      setProbing(false);
    }
  }, []);

  useEffect(() => {
    void loadModels();
  }, [loadModels]);

  useEffect(() => {
    if (!open) return;
    const onOutside = (event: PointerEvent) => {
      if (event.target instanceof Node && !rootRef.current?.contains(event.target)) {
        setOpen(false);
      }
    };
    document.addEventListener("pointerdown", onOutside);
    return () => document.removeEventListener("pointerdown", onOutside);
  }, [open]);

  const currentModel = config?.model || probe?.current_model || "";
  const fastModel = config?.fast_model || "";
  const source = config?.effective_source || "none";
  const options = useMemo<ModelOption[]>(() => {
    const rawIds = probe?.models?.length
      ? probe.models
      : [currentModel, fastModel].filter(Boolean);
    const unique = Array.from(new Set([currentModel, fastModel, ...rawIds].filter(Boolean)));
    return unique.map((id) => ({
      id,
      label: id,
      tag: modelTag(id, currentModel, fastModel),
    }));
  }, [probe?.models, currentModel, fastModel]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return options;
    return options.filter((p) => p.id.toLowerCase().includes(q));
  }, [options, query]);

  async function selectModel(nextModel: string) {
    const trimmed = nextModel.trim();
    if (!trimmed || saving) return;
    setSaving(true);
    try {
      if (!config?.configured && user?.role === "admin") {
        const shared = await api.getLLMConfig();
        const updated = await api.updateLLMConfig({
          base_url: shared.base_url,
          model: trimmed,
          fast_model: shared.fast_model ?? "",
          vision_enabled: shared.vision_enabled,
        });
        setConfig((prev) => (prev ? { ...prev, model: updated.model } : prev));
      } else {
        const updated = await api.updateMyLLMConfig({ model: trimmed });
        setConfig(updated);
      }
      setProbe((prev) => (prev ? { ...prev, current_model: trimmed } : prev));
      toast(`已切换模型为 ${trimmed}`, "success");
      setQuery("");
      setOpen(false);
    } catch (err) {
      toast(err instanceof Error ? err.message : "切换模型失败，请检查模型设置", "error");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div ref={rootRef} className="relative min-w-0">
      <button
        type="button"
        disabled={disabled || saving}
        onClick={() => setOpen((v) => !v)}
        aria-expanded={open}
        title={currentModel ? `当前模型：${currentModel}` : "选择或切换对话模型"}
        className="editorial-press inline-flex h-7 max-w-[180px] items-center gap-1 rounded-[6px] border border-line/80 bg-surface/75 px-2 text-[11.5px] font-medium text-text transition-colors hover:border-accent/40 hover:bg-[var(--sidebar-active)] hover:text-[var(--sidebar-active-text)] disabled:opacity-50"
      >
        <Cpu size={12} aria-hidden="true" className="shrink-0 text-accent" />
        <span className="truncate">{formatPillLabel(currentModel, source)}</span>
        <ChevronDown size={11} aria-hidden="true" className="shrink-0 opacity-70" />
      </button>

      <AnimatePresence>
        {open && (
          <motion.div
            initial={{ opacity: 0, y: reduceMotion ? 0 : 4 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: reduceMotion ? 0 : 4, pointerEvents: "none" }}
            transition={uiSpring}
            className="absolute bottom-full right-0 z-40 mb-2 w-[310px] max-w-[calc(100vw-2rem)] rounded-panel border border-line bg-ground p-2.5 text-text shadow-float"
          >
            <div className="mb-2 flex items-center gap-1.5 border-b border-line pb-2">
              <Search size={13} className="shrink-0 text-muted" aria-hidden="true" />
              <input
                type="text"
                value={query}
                autoComplete="off"
                placeholder="搜索或输入模型 ID，回车切换…"
                onChange={(e) => setQuery(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && query.trim()) {
                    e.preventDefault();
                    void selectModel(query);
                  } else if (e.key === "Escape") {
                    setOpen(false);
                  }
                }}
                className="min-w-0 flex-1 bg-transparent text-[12px] text-text placeholder:text-muted focus:outline-none"
              />
              <button
                type="button"
                disabled={probing}
                onClick={() => void loadModels()}
                title="使用当前密钥重新拉取可用模型"
                aria-label="刷新可用模型"
                className="rounded p-1 text-muted hover:bg-surface hover:text-text disabled:opacity-40"
              >
                <RefreshCw size={12} className={probing ? "animate-spin" : ""} />
              </button>
            </div>

            <div className="max-h-52 space-y-0.5 overflow-y-auto">
              {filtered.length === 0 && !query.trim() && (
                <p className="px-2 py-3 text-center text-[11.5px] text-muted">
                  暂未检测到模型，请先在设置中配置个人密钥，或直接输入模型 ID 回车。
                </p>
              )}
              {filtered.map((item) => {
                const active = item.id === currentModel;
                return (
                  <button
                    key={item.id}
                    type="button"
                    disabled={saving}
                    onClick={() => void selectModel(item.id)}
                    className={`flex w-full items-center justify-between rounded-[7px] px-2 py-1.5 text-left text-[12px] transition-colors ${
                      active
                        ? "bg-[var(--sidebar-active)] font-semibold text-[var(--sidebar-active-text)]"
                        : "text-text hover:bg-surface"
                    }`}
                  >
                    <span className="flex min-w-0 items-center gap-1.5">
                      <span className="truncate">{item.label}</span>
                      {active && <Check size={12} className="shrink-0 text-accent" />}
                    </span>
                    {item.tag && (
                      <span className="ml-2 shrink-0 rounded bg-surface px-1.5 py-0.5 text-[10px] text-muted">
                        {item.tag}
                      </span>
                    )}
                  </button>
                );
              })}
              {query.trim() && !filtered.some((p) => p.id.toLowerCase() === query.trim().toLowerCase()) && (
                <button
                  type="button"
                  disabled={saving}
                  onClick={() => void selectModel(query)}
                  className="flex w-full items-center justify-between rounded-[7px] px-2 py-1.5 text-left text-[12px] font-medium text-accent hover:bg-surface"
                >
                  <span className="truncate">使用自定义模型：{query.trim()}</span>
                </button>
              )}
            </div>

            <div className="mt-2 border-t border-line pt-2">
              <div className="mb-1 flex items-center justify-between text-[11px] text-muted">
                <span>思考过程深度</span>
                <span>{probe?.source === "key_probe" ? "已从 Key 拉取" : config?.configured ? "个人密钥" : "未配置"}</span>
              </div>
              <div className="flex gap-1 rounded-control bg-surface p-0.5">
                {thoughtOptions.map((opt) => (
                  <button
                    key={opt.value}
                    type="button"
                    onClick={() => onThoughtDetailChange(opt.value)}
                    className={`flex-1 rounded-[5px] py-1 text-[11px] font-medium transition-colors ${
                      thoughtDetail === opt.value
                        ? "bg-ground text-accent shadow-xs font-semibold"
                        : "text-muted hover:text-text"
                    }`}
                  >
                    {opt.label}
                  </button>
                ))}
              </div>
            </div>

            <div className="mt-2 flex items-center justify-between border-t border-line pt-2 text-[11.5px]">
              <Link to="/settings?tab=llm" className="inline-flex items-center gap-1 font-medium text-accent hover:underline">
                <Settings2 size={12} aria-hidden="true" />
                模型与 API 设置
              </Link>
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
