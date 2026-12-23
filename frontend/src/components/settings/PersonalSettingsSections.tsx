import { useCallback, useEffect, useState, type KeyboardEvent } from "react";
import { RefreshCw } from "lucide-react";
import { api } from "../../api/client";
import type { Health, QuoteCategoryFilter, QuotePreferences } from "../../api/types";
import { useAuth } from "../../contexts/AuthContext";
import { THEMES, resolveTheme, setTheme, type ThemeId } from "../../theme";
import { readWebUsage } from "../../utils/research";
import { getStartupMode, setStartupMode, type StartupMode } from "../../utils/startupResume";
import { Button } from "../Button";
import { EmptyState } from "../EmptyState";
import { Skeleton } from "../Skeleton";
import { useToast } from "../Toast";

const QUOTE_CATEGORIES: { value: QuoteCategoryFilter; label: string; hint: string }[] = [
  { value: "all", label: "全部", hint: "激励与反思交替出现" },
  { value: "inspiration", label: "只激励", hint: "适合需要一点推力的时候" },
  { value: "reflection", label: "只反思", hint: "适合复盘与慢下来的时候" },
];

export function QuotePreferencesPanel({ standalone = false }: { standalone?: boolean }) {
  const toast = useToast();
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [enabled, setEnabled] = useState(true);
  const [category, setCategory] = useState<QuoteCategoryFilter>("all");
  const [loadFailed, setLoadFailed] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const preferences: QuotePreferences = await api.quotePreferences();
      setEnabled(preferences.quote_enabled);
      setCategory(preferences.quote_categories);
      setLoadFailed(false);
    } catch {
      setLoadFailed(true);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function save() {
    setSaving(true);
    try {
      const preferences = await api.updateQuotePreferences({ quote_enabled: enabled, quote_categories: category });
      setEnabled(preferences.quote_enabled);
      setCategory(preferences.quote_categories);
      setLoadFailed(false);
      toast("名言设置已保存。", "success");
    } catch (error) {
      toast(error);
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className={standalone ? "" : "mt-6 border-t border-line pt-5"}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold text-text">每日名言</h3>
          <p className="mt-0.5 text-xs text-muted">保存至服务端当前账号配置。</p>
        </div>
        {loadFailed && (
          <div className="flex items-center gap-2">
            <span className="text-xs text-warning">读取失败，保存将使用当前选择</span>
            <Button variant="secondary" className="min-h-11 px-2.5 text-xs sm:min-h-8" onClick={() => void load()}>
              重试
            </Button>
          </div>
        )}
      </div>
      <label className="mt-3 flex min-h-11 cursor-pointer items-start gap-2.5 text-sm sm:min-h-0">
        <input
          type="checkbox"
          className="mt-1"
          checked={enabled}
          disabled={loading || saving}
          onChange={(event) => setEnabled(event.target.checked)}
        />
        <span>
          在首页问候区显示今日名言
          <span className="mt-0.5 block text-xs text-muted">每天固定一句；关闭后不显示卡片，收藏仍保留。</span>
        </span>
      </label>
      <fieldset className="mt-4" disabled={loading || saving}>
        <legend className="mb-2 text-xs font-medium text-muted">类别偏好</legend>
        <div className="flex flex-wrap gap-2">
          {QUOTE_CATEGORIES.map((option) => (
            <label
              key={option.value}
              title={option.hint}
              className={`flex min-h-11 cursor-pointer items-center gap-2 rounded-control border px-3 py-1.5 text-sm transition-colors sm:min-h-9 ${
                category === option.value ? "border-accent bg-surface font-medium" : "border-line bg-ground hover:border-control"
              }`}
            >
              <input
                type="radio"
                name="quote-category"
                value={option.value}
                checked={category === option.value}
                onChange={() => setCategory(option.value)}
              />
              {option.label}
            </label>
          ))}
        </div>
      </fieldset>
      <div className="mt-4">
        <Button busy={saving} disabled={loading} className="min-h-11 sm:min-h-9" onClick={() => void save()}>
          保存名言设置
        </Button>
      </div>
    </div>
  );
}

export function SkinPicker({ includeQuotes = true }: { includeQuotes?: boolean }) {
  const [current, setCurrent] = useState<ThemeId>(() => resolveTheme());
  const [statusText, setStatusText] = useState("");

  function selectTheme(id: ThemeId, name: string) {
    setTheme(id);
    setCurrent(id);
    setStatusText(`已切换为「${name}」`);
  }

  function handleKeyDown(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    const offset =
      event.key === "ArrowRight" || event.key === "ArrowDown"
        ? 1
        : event.key === "ArrowLeft" || event.key === "ArrowUp"
          ? -1
          : 0;
    if (!offset) return;
    event.preventDefault();
    const nextTheme = THEMES[(index + offset + THEMES.length) % THEMES.length];
    selectTheme(nextTheme.id, nextTheme.name);
    document.getElementById(`theme-radio-${nextTheme.id}`)?.focus();
  }

  return (
    <div>
      <div>
        <h2 className="text-base font-semibold text-text">外观与皮肤</h2>
        <p className="mt-1 text-xs text-muted">切换后仅保存在当前设备；名言等其余设置仍随账号保存。</p>
      </div>
      <div role="radiogroup" aria-label="皮肤选择" className="mt-4 grid max-w-lg grid-cols-2 gap-3">
        {THEMES.map((theme, index) => {
          const active = theme.id === current;
          return (
            <button
              key={theme.id}
              id={`theme-radio-${theme.id}`}
              type="button"
              role="radio"
              aria-checked={active}
              tabIndex={active || (!THEMES.some((item) => item.id === current) && index === 0) ? 0 : -1}
              onKeyDown={(event) => handleKeyDown(event, index)}
              onClick={() => selectTheme(theme.id, theme.name)}
              className={`mn-press flex min-h-11 min-w-0 flex-col gap-2 rounded-panel border p-2 text-left transition-colors sm:p-3 ${
                active ? "border-accent bg-surface" : "border-line bg-ground hover:border-control"
              }`}
            >
              <span
                aria-hidden="true"
                className="flex h-14 w-full overflow-hidden rounded-row border border-line"
                style={{ background: theme.swatch.canvas }}
              >
                <span className="w-1/4 shrink-0" style={{ background: theme.swatch.sidebar }} />
                <span className="m-1.5 flex min-w-0 flex-1 flex-col justify-center gap-1.5 rounded-row p-1.5" style={{ background: theme.swatch.ground }}>
                  <span className="h-1.5 w-3/5 rounded-sm" style={{ background: theme.swatch.text }} />
                  <span className="h-1.5 w-2/5 rounded-sm" style={{ background: theme.swatch.accent }} />
                </span>
              </span>
              <span className="flex items-center justify-between gap-1 text-sm font-medium text-text">
                <span>{theme.name}</span>
                {active && <span className="text-xs text-accent">使用中</span>}
              </span>
              <span className="text-xs leading-4 text-muted">{theme.description}</span>
            </button>
          );
        })}
      </div>
      {statusText && (
        <p role="status" className="mt-2.5 text-xs text-accent">
          {statusText}
        </p>
      )}
      {includeQuotes && <QuotePreferencesPanel />}
    </div>
  );
}

const STARTUP_MODE_OPTIONS: { value: StartupMode; label: string; hint: string }[] = [
  { value: "smart", label: "智能判断（推荐）", hint: "2 小时内重开直达上次对话，隔天回到今天学什么" },
  { value: "last_chat", label: "上次对话", hint: "总是续接上次遗留的对话框" },
  { value: "home", label: "今天学什么", hint: "总是打开学习首页" },
];

export function StartupModePicker() {
  const toast = useToast();
  const [mode, setMode] = useState<StartupMode>(() => getStartupMode());

  function selectMode(next: StartupMode) {
    setMode(next);
    setStartupMode(next);
    toast("启动偏好已保存", "success");
  }

  return (
    <div className="mt-6 border-t border-line pt-5">
      <div>
        <h3 className="text-sm font-semibold text-text">启动时打开</h3>
        <p className="mt-0.5 text-xs text-muted">仅保存在当前设备，决定下次打开 MindNook 时的默认落点。</p>
      </div>
      <div role="radiogroup" aria-label="启动时打开" className="mt-3 space-y-2">
        {STARTUP_MODE_OPTIONS.map((option) => {
          const active = mode === option.value;
          return (
            <label
              key={option.value}
              className={`mn-press flex cursor-pointer items-start gap-2.5 rounded-row border px-3 py-2.5 text-sm transition-colors ${
                active
                  ? "border-accent bg-surface"
                  : "border-line bg-ground hover:border-control"
              }`}
            >
              <input
                type="radio"
                name="startup-mode"
                value={option.value}
                checked={active}
                onChange={() => selectMode(option.value)}
                className="mt-1 shrink-0"
              />
              <span className="min-w-0">
                <span className="block font-medium text-text">{option.label}</span>
                <span className="mt-0.5 block text-xs text-muted">{option.hint}</span>
              </span>
            </label>
          );
        })}
      </div>
    </div>
  );
}

export function AssistantSettingsSection() {
  const toast = useToast();
  const [enabled, setEnabled] = useState(true);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [loadFailed, setLoadFailed] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const settings = await api.assistantSettings();
      setEnabled(Boolean(settings.ai_proactive_hints));
      setLoadFailed(false);
    } catch {
      setLoadFailed(true);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function persist(next: boolean) {
    setEnabled(next);
    setSaving(true);
    try {
      const saved = await api.saveAssistantSettings({ ai_proactive_hints: next });
      setEnabled(Boolean(saved.ai_proactive_hints));
      setLoadFailed(false);
      toast(next ? "已开启 AI 主动提醒" : "已关闭 AI 主动提醒", "success");
    } catch (cause) {
      setEnabled(!next);
      toast(cause, "error");
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="border-t border-line pt-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-semibold text-text">AI 主动提醒</h3>
        {loadFailed && (
          <Button variant="secondary" className="min-h-11 px-2.5 text-xs sm:min-h-8" onClick={() => void load()}>
            重试读取
          </Button>
        )}
      </div>
      <label className="mt-3 flex min-h-11 cursor-pointer items-start gap-2.5 text-sm sm:min-h-0">
        <input
          type="checkbox"
          className="mt-1"
          checked={enabled}
          disabled={loading || saving || loadFailed}
          onChange={(event) => void persist(event.target.checked)}
        />
        <span>
          打开首页时评估学习提醒（每天最多 3 条，不后台推送）
          <span className="mt-0.5 block text-xs text-muted">关闭后首页不显示「待你处理」卡片，对话问答仍正常可用。</span>
        </span>
      </label>
    </div>
  );
}

export function ServiceStatusSection() {
  const toast = useToast();
  const { authEnabled, quota } = useAuth();
  const [health, setHealth] = useState<Health | null>(null);
  const [usage] = useState(() => readWebUsage());
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const next = await api.health();
      setHealth(next);
    } catch (cause) {
      const message = cause instanceof Error && cause.message.trim() ? cause.message : "暂时无法连接后端";
      setError(message);
      toast(cause);
    } finally {
      setLoading(false);
    }
  }, [toast]);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <div>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-base font-semibold text-text">服务状态</h2>
          <p className="mt-0.5 text-xs text-muted">显示当前连接服务端的模型、检索与后端运行状态。</p>
        </div>
        <Button variant="secondary" busy={loading} className="min-h-11 sm:min-h-9" onClick={() => void load()}>
          <RefreshCw size={14} aria-hidden="true" />
          刷新状态
        </Button>
      </div>

      {health && error && (
        <div role="alert" className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-row border border-negative/40 bg-surface px-3.5 py-2.5 text-sm text-negative">
          <span>刷新失败，保留上次状态：{error}</span>
          <Button variant="secondary" className="min-h-11 sm:min-h-8" onClick={() => void load()}>
            重试
          </Button>
        </div>
      )}

      {loading && !health ? (
        <div className="mt-3"><Skeleton rows={2} /></div>
      ) : health ? (
        <dl className="mt-3 max-w-xl divide-y divide-line border-t border-b border-line text-sm">
          {[
            ["语言模型", `${health.llm.configured ? "已配置" : "未配置"} · ${health.llm.model || "未指定"}`],
            ["资料检索", `${health.embeddings.mode === "hybrid" ? "混合检索" : "全文检索"} · ${health.embeddings.model}`],
            ["联网搜索", `${health.search.tavily_configured ? "已配置" : "未配置"}（今日已用 ${authEnabled && quota ? `${quota.daily_web_used}/${quota.daily_web_limit ?? "不限"}` : `${usage.used}/${usage.limit}`}）`],
            ["后端服务", health.status === "ok" ? `运行正常 · ${health.version}` : health.status],
          ].map(([label, value]) => (
            <div key={label} className="flex flex-wrap items-center justify-between gap-3 py-2.5">
              <dt className="font-medium text-text">{label}</dt>
              <dd className="num tabular-nums text-muted">{value}</dd>
            </div>
          ))}
        </dl>
      ) : (
        <div className="mt-3">
          <EmptyState
            title="暂时无法连接后端"
            description={error || "请检查本地服务状态"}
            action={<Button onClick={() => void load()}>重试</Button>}
          />
        </div>
      )}
    </div>
  );
}
