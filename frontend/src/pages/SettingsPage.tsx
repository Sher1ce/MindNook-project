import { PageHeader } from "../components/PageHeader";
import { LearnerProfilePanel } from "../components/LearnerProfilePanel";
import { DataManagementPanel } from "../components/DataManagementPanel";
import { LLMConfigPanel } from "../components/LLMConfigPanel";
import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client";
import type { Health, QuoteCategoryFilter, QuotePreferences } from "../api/types";
import { Card } from "../components/Card";
import { Button } from "../components/Button";
import { Skeleton } from "../components/Skeleton";
import { EmptyState } from "../components/EmptyState";
import { useToast } from "../components/Toast";
import { readWebUsage } from "../utils/research";
import { THEMES, resolveTheme, setTheme, type ThemeId } from "../theme";

const QUOTE_CATEGORIES: { value: QuoteCategoryFilter; label: string; hint: string }[] = [
  { value: "all", label: "全部", hint: "激励与反思交替出现" },
  { value: "inspiration", label: "只激励", hint: "适合需要一点推力的时候" },
  { value: "reflection", label: "只反思", hint: "适合复盘与慢下来的时候" },
];

/** 外观区块里的「每日名言」设置：开关、类别偏好、显式保存。 */
function QuotePreferencesPanel() {
  const toast = useToast();
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [enabled, setEnabled] = useState(true);
  const [category, setCategory] = useState<QuoteCategoryFilter>("all");
  const [loadFailed, setLoadFailed] = useState(false);

  useEffect(() => {
    let live = true;
    void api.quotePreferences()
      .then((preferences: QuotePreferences) => {
        if (!live) return;
        setEnabled(preferences.quote_enabled);
        setCategory(preferences.quote_categories);
      })
      .catch(() => { if (live) setLoadFailed(true); })
      .finally(() => { if (live) setLoading(false); });
    return () => { live = false; };
  }, []);

  async function save() {
    setSaving(true);
    try {
      const preferences = await api.updateQuotePreferences({ quote_enabled: enabled, quote_categories: category });
      setEnabled(preferences.quote_enabled);
      setCategory(preferences.quote_categories);
      setLoadFailed(false);
      toast("名言设置已保存，资料库页头会按新设置展示。", "success");
    } catch (error) {
      toast(error);
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="mt-6 border-t border-line pt-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="font-semibold">每日名言</h3>
        {loadFailed && <span className="text-[13px] text-warning">读取失败，保存将使用当前选择</span>}
      </div>
      <p className="mt-2 text-sm leading-7 text-muted">
        资料库页头每天展示同一句名言，同一天不会随机更换；点击引文可收藏，「换一句」在激励与反思之间切换。
      </p>
      <label className="mt-4 flex items-start gap-2 text-sm">
        <input
          type="checkbox"
          className="mt-1"
          checked={enabled}
          disabled={loading || saving}
          onChange={(event) => setEnabled(event.target.checked)}
        />
        <span>
          在资料库显示今日名言
          <span className="mt-0.5 block text-[13px] text-muted">关闭后页头不再显示名言卡片，收藏与偏好仍会保留。</span>
        </span>
      </label>
      <fieldset className="mt-4" disabled={loading || saving}>
        <legend className="mb-2 text-sm font-medium">类别偏好</legend>
        <div className="flex flex-wrap gap-2">
          {QUOTE_CATEGORIES.map((option) => (
            <label
              key={option.value}
              title={option.hint}
              className={`flex cursor-pointer items-center gap-2 rounded-control border px-3 py-2 text-sm transition-[border-color,background-color] duration-150 ${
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
        <p className="mt-2 text-[13px] text-muted">{QUOTE_CATEGORIES.find((option) => option.value === category)?.hint}</p>
      </fieldset>
      <div className="mt-4 flex flex-wrap items-center gap-3">
        <Button busy={saving} disabled={loading} onClick={() => void save()}>保存名言设置</Button>
        {loading && <span className="text-[13px] text-muted">正在读取当前设置…</span>}
      </div>
    </div>
  );
}

/** AI 主动提醒开关（Q9）：关闭后首页不再请求 /assistant/hints。</summary> */
function AssistantSettingsCard() {
  const toast = useToast();
  const [enabled, setEnabled] = useState(true);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let live = true;
    void api.assistantSettings()
      .then((settings) => { if (live) setEnabled(Boolean(settings.ai_proactive_hints)); })
      .catch(() => { if (live) setFailed(true); })
      .finally(() => { if (live) setLoading(false); });
    return () => { live = false; };
  }, []);

  async function persist(next: boolean) {
    setEnabled(next);
    setSaving(true);
    try {
      const saved = await api.saveAssistantSettings({ ai_proactive_hints: next });
      setEnabled(Boolean(saved.ai_proactive_hints));
      toast(next ? "已开启 AI 主动提醒" : "已关闭 AI 主动提醒", "success");
    } catch (cause) {
      setEnabled(!next);
      toast(cause, "error");
    } finally { setSaving(false); }
  }

  return (
    <Card className="mb-6">
      <h2 className="mb-3 font-semibold">AI 助手</h2>
      <p className="mb-4 text-sm leading-7 text-muted">
        首页的主动提醒只在打开首页时评估一次，每天最多 3 条，不会定时推送。
      </p>
      <label className="flex items-start gap-2 text-sm">
        <input
          type="checkbox"
          className="mt-1"
          checked={enabled}
          disabled={loading || saving}
          onChange={(event) => void persist(event.target.checked)}
        />
        <span>
          AI 主动提醒
          <span className="mt-0.5 block text-[13px] text-muted">
            关闭后首页不再请求提醒，也不显示「待你处理」卡片；问答仍可用。
          </span>
        </span>
      </label>
      {failed && <p role="status" className="mt-2 text-[13px] text-warning">读取设置失败，保存后会覆盖为当前选择。</p>}
    </Card>
  );
}

function SkinPicker() {
  const [current, setCurrent] = useState<ThemeId>(() => resolveTheme());
  return (
    <Card className="mb-6">
      <h2 className="mb-3 font-semibold">外观 · 皮肤</h2>
      <p className="mb-4 text-sm leading-7 text-muted">切换后即时生效，并保存到本机浏览器。</p>
      <div role="radiogroup" aria-label="皮肤选择" className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {THEMES.map((theme) => {
          const active = theme.id === current;
          return (
            <button
              key={theme.id}
              type="button"
              role="radio"
              aria-checked={active}
              onClick={() => {
                setTheme(theme.id);
                setCurrent(theme.id);
              }}
              className={`flex flex-col gap-2 rounded-panel border p-3 text-left transition-[border-color,background-color] duration-150 ${
                active ? "border-accent bg-surface" : "border-line bg-ground hover:border-control"
              }`}
            >
              <span
                aria-hidden="true"
                className="flex h-12 overflow-hidden rounded-row border border-line"
                style={{ background: theme.swatch.canvas }}
              >
                <span className="w-1/4 shrink-0" style={{ background: theme.swatch.sidebar }} />
                <span className="flex flex-1 flex-col justify-center gap-1.5 p-2">
                  <span className="h-1.5 w-3/5 rounded-sm" style={{ background: theme.swatch.text }} />
                  <span className="h-1.5 w-2/5 rounded-sm" style={{ background: theme.swatch.accent }} />
                </span>
              </span>
              <span className="flex items-center justify-between gap-1">
                <span className="font-medium text-text">{theme.name}</span>
                {active && (
                  <span className="rounded-control bg-accent px-1.5 py-0.5 text-[11px] font-medium text-accent-ink">
                    使用中
                  </span>
                )}
              </span>
              <span className="text-[13px] leading-5 text-muted">{theme.description}</span>
            </button>
          );
        })}
      </div>
      <QuotePreferencesPanel />
    </Card>
  );
}

export function SettingsPage() {
  const toast = useToast();
  const [health, setHealth] = useState<Health | null>(null);
  const [usage] = useState(() => readWebUsage());
  const [loading, setLoading] = useState(true);
  const load = useCallback(async () => {
    setLoading(true);
    try {
      setHealth(await api.health());
    } catch (error) {
      setHealth(null);
      toast(error);
    } finally {
      setLoading(false);
    }
  }, [toast]);
  useEffect(() => {
    void load();
  }, [load]);
  return (
    <>
      <PageHeader title="设置" description={`前端 Beta 1.22 · ${health ? `后端 ${health.version} · ` : ""}查看服务状态与本地配置指引`} overflowActions={<>
<Button variant="secondary" busy={loading} onClick={() => void load()}>
          刷新状态
        </Button>
      </>} />
      <LLMConfigPanel onSaved={() => void load()} />
      <LearnerProfilePanel />
      <SkinPicker />
      {loading ? (
        <Skeleton />
      ) : health ? (
        <dl className="stagger-list mb-6">
          {[
            ["语言模型", `${health.llm.configured ? "已配置" : "未配置"} · ${health.llm.model || "未指定模型"}`],
            ["资料检索", `${health.embeddings.mode === "hybrid" ? "hybrid · 混合检索" : "fts · 全文检索"} · ${health.embeddings.model}`],
            ["联网搜索 · Tavily", health.search.tavily_configured ? "已配置" : "未配置"],
            ["后端服务", health.status === "ok" ? "运行正常" : health.status],
          ].map(([label, value]) => <div key={label} className="flex flex-wrap items-baseline justify-between gap-3 border-b border-line py-4">
            <dt className="font-medium">{label}</dt><dd className="min-w-0 break-words text-muted sm:max-w-[70%] sm:text-right">{value}</dd>
          </div>)}
        </dl>
      ) : (
        <div className="mb-6">
          <EmptyState
            title="暂时无法连接后端"
            description="请确认本地 8000 端口的服务已启动"
            action={<Button onClick={() => void load()}>重新检测</Button>}
          />
        </div>
      )}
      <AssistantSettingsCard />
      <DataManagementPanel />
      <Card className="mb-6">
        <div className="flex flex-wrap items-baseline justify-between gap-3">
          <h2 className="font-semibold">今日联网用量</h2>
          <span className={`num text-lg ${usage.used >= usage.limit ? "text-warning" : "text-text"}`}>
            {usage.used}/{usage.limit}
          </span>
        </div>
        <p className="mt-2 text-[13px] text-muted">
          今日研究助理已使用的联网额度，随每次研究回答更新；每日额度由后端 WEB_USAGE_DAILY_LIMIT 控制。
        </p>
        <div
          role="progressbar"
          aria-label="今日联网额度使用情况"
          aria-valuemin={0}
          aria-valuemax={usage.limit}
          aria-valuenow={Math.min(usage.used, usage.limit)}
          className="mt-3 h-1.5 overflow-hidden rounded-control bg-surface"
        >
          <div
            className="h-full rounded-control bg-accent transition-[width] duration-300 ease-out"
            style={{ width: `${usage.limit > 0 ? Math.min(100, Math.round((usage.used / usage.limit) * 100)) : 0}%` }}
          />
        </div>
      </Card>
      <Card className="mb-6">
        <h2 className="mb-3 font-semibold">.env 配置指引</h2>
        <p className="mb-4 text-sm leading-7 text-muted">
          在项目根目录参考 .env.example 创建 .env，填写模型服务和搜索密钥。以下变量与项目的 .env.example
          一致。保存后重启后端服务，本页面仅展示状态。
        </p>
        <pre className="overflow-x-auto rounded-lg bg-text p-5 text-sm leading-7 text-ground">
          <code>
            {
              "# 模型服务（兼容 OpenAI API）\nDEEPSEEK_API_KEY=你的模型服务密钥\nDEEPSEEK_BASE_URL=https://api.deepseek.com\nDEEPSEEK_MODEL=deepseek-chat\n\n# 联网搜索（可选）\nTAVILY_API_KEY=你的 Tavily 密钥"
            }
          </code>
        </pre>
        <p className="mt-4 text-sm text-muted">
          搜索密钥可在{" "}
          <a className="text-accent underline" href="https://tavily.com" target="_blank" rel="noreferrer">
            Tavily 官网
          </a>{" "}
          申请。
        </p>
      </Card>
      <Card>
        <h2 className="mb-3 font-semibold">关于 AI-learner</h2>
        <p className="text-sm text-muted">本地学习与知识管理</p>
        <p className="mt-3 text-sm">
          <a className="text-accent underline" href="https://github.com/your-org/study-agent" target="_blank" rel="noreferrer">
            项目 GitHub（占位链接，待配置）
          </a>
        </p>
      </Card>
    </>
  );
}
