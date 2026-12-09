import { PageHeader } from "../components/PageHeader";
import { LearnerProfilePanel } from "../components/LearnerProfilePanel";
import { DataManagementPanel } from "../components/DataManagementPanel";
import { LLMConfigPanel } from "../components/LLMConfigPanel";
import { AccountSecurityPanel } from "../components/AccountSecurityPanel";
import { AdminCloudPanel } from "../components/AdminCloudPanel";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useAuth } from "../contexts/AuthContext";
import { api } from "../api/client";
import type { Health, QuoteCategoryFilter, QuotePreferences } from "../api/types";
import { Button } from "../components/Button";
import { Skeleton } from "../components/Skeleton";
import { EmptyState } from "../components/EmptyState";
import { useToast } from "../components/Toast";
import { readWebUsage } from "../utils/research";
import { THEMES, resolveTheme, setTheme, type ThemeId } from "../theme";

type SettingsSection = "cloud-admin" | "account" | "llm" | "learning" | "appearance" | "data";

const BASE_SECTIONS: { id: SettingsSection; label: string; desc: string }[] = [
  { id: "llm", label: "模型与密钥", desc: "API Key 与识图" },
  { id: "learning", label: "学习与助手", desc: "档案与主动提醒" },
  { id: "appearance", label: "外观与名言", desc: "主题皮肤与名言" },
  { id: "data", label: "数据与状态", desc: "备份导入与服务" },
];

const QUOTE_CATEGORIES: { value: QuoteCategoryFilter; label: string; hint: string }[] = [
  { value: "all", label: "全部", hint: "激励与反思交替出现" },
  { value: "inspiration", label: "只激励", hint: "适合需要一点推力的时候" },
  { value: "reflection", label: "只反思", hint: "适合复盘与慢下来的时候" },
];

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
      toast("名言设置已保存。", "success");
    } catch (error) {
      toast(error);
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="mt-6 border-t border-line pt-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="text-sm font-semibold text-text">每日名言</h3>
        {loadFailed && <span className="text-xs text-warning">读取失败，保存将使用当前选择</span>}
      </div>
      <label className="mt-3 flex items-start gap-2.5 text-sm">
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
              className={`flex cursor-pointer items-center gap-2 rounded-control border px-3 py-1.5 text-sm transition-colors ${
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
        <Button busy={saving} disabled={loading} onClick={() => void save()}>保存名言设置</Button>
      </div>
    </div>
  );
}

function AssistantSettingsSection() {
  const toast = useToast();
  const [enabled, setEnabled] = useState(true);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    let live = true;
    void api.assistantSettings()
      .then((settings) => { if (live) setEnabled(Boolean(settings.ai_proactive_hints)); })
      .catch(() => undefined)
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
    <div className="border-t border-line pt-5">
      <h3 className="text-sm font-semibold text-text">AI 主动提醒</h3>
      <label className="mt-3 flex items-start gap-2.5 text-sm">
        <input
          type="checkbox"
          className="mt-1"
          checked={enabled}
          disabled={loading || saving}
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

function SkinPicker() {
  const [current, setCurrent] = useState<ThemeId>(() => resolveTheme());
  return (
    <div>
      <h2 className="text-base font-semibold text-text">外观与皮肤</h2>
      <p className="mt-1 text-xs text-muted">切换后即时生效并保存到本地。</p>
      <div role="radiogroup" aria-label="皮肤选择" className="mt-4 grid grid-cols-3 gap-2 sm:gap-3">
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
              className={`flex min-w-0 flex-col gap-2 rounded-panel border p-2 text-left transition-colors sm:p-3 ${
                active ? "border-accent bg-surface" : "border-line bg-ground hover:border-control"
              }`}
            >
              <span
                aria-hidden="true"
                className="flex h-14 overflow-hidden rounded-row border border-line"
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
      <QuotePreferencesPanel />
    </div>
  );
}

export function SettingsPage() {
  const toast = useToast();
  const { authEnabled, isAdmin, quota } = useAuth();
  const sections = useMemo(() => {
    const list: { id: SettingsSection; label: string; desc: string }[] = [];
    if (authEnabled && isAdmin) {
      list.push({ id: "cloud-admin", label: "云端后台管理", desc: "用户、邀请码与数据" });
    }
    if (authEnabled) {
      list.push({ id: "account", label: "账号与配额", desc: "密码与今日用量" });
    }
    for (const item of BASE_SECTIONS) {
      if (item.id === "data" && authEnabled && !isAdmin) {
        list.push({ id: "data", label: "服务状态", desc: "模型与检索运行状态" });
      } else {
        list.push(item);
      }
    }
    return list;
  }, [authEnabled, isAdmin]);
  const [section, setSection] = useState<SettingsSection>(() => (authEnabled && isAdmin ? "cloud-admin" : "llm"));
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
      <PageHeader
        title="设置"
        overflowActions={
          <Button variant="secondary" busy={loading} onClick={() => void load()}>
            刷新状态
          </Button>
        }
      />

      <div className="grid gap-5 lg:grid-cols-[200px_minmax(0,1fr)]">
        <nav aria-label="设置分类" className="flex gap-1.5 overflow-x-auto lg:flex-col">
          {sections.map((item) => {
            const active = section === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => setSection(item.id)}
                className={`shrink-0 rounded-row border px-3 py-2.5 text-left transition-colors ${
                  active
                    ? "border-accent/40 bg-surface text-text"
                    : "border-transparent text-muted hover:bg-ground hover:text-text"
                }`}
              >
                <div className={`text-sm ${active ? "font-semibold text-text" : "font-medium"}`}>{item.label}</div>
                <div className="mt-0.5 hidden text-xs text-muted lg:block">{item.desc}</div>
              </button>
            );
          })}
        </nav>

        <div className="min-w-0 rounded-panel border border-line bg-ground p-5 sm:p-6">
          {section === "cloud-admin" && authEnabled && isAdmin && <AdminCloudPanel />}

          {section === "account" && authEnabled && <AccountSecurityPanel />}

          {section === "llm" && <LLMConfigPanel onSaved={() => void load()} />}

          {section === "learning" && (
            <div className="space-y-6">
              <LearnerProfilePanel />
              <AssistantSettingsSection />
            </div>
          )}

          {section === "appearance" && <SkinPicker />}

          {section === "data" && (
            <div className="space-y-6">
              <div>
                <h2 className="text-base font-semibold text-text">运行状态</h2>
                {loading ? (
                  <div className="mt-3"><Skeleton rows={2} /></div>
                ) : health ? (
                  <dl className="mt-3 divide-y divide-line border-t border-b border-line text-sm">
                    {[
                      ["语言模型", `${health.llm.configured ? "已配置" : "未配置"} · ${health.llm.model || "未指定"}`],
                      ["资料检索", `${health.embeddings.mode === "hybrid" ? "混合检索" : "全文检索"} · ${health.embeddings.model}`],
                      ["联网搜索", `${health.search.tavily_configured ? "已配置" : "未配置"}（今日已用 ${authEnabled && quota ? `${quota.daily_web_used}/${quota.daily_web_limit ?? "不限"}` : `${usage.used}/${usage.limit}`}）`],
                      ["后端服务", health.status === "ok" ? `运行正常 · ${health.version}` : health.status],
                    ].map(([label, value]) => (
                      <div key={label} className="flex flex-wrap items-center justify-between gap-3 py-2.5">
                        <dt className="font-medium text-text">{label}</dt>
                        <dd className="text-muted">{value}</dd>
                      </div>
                    ))}
                  </dl>
                ) : (
                  <div className="mt-3">
                    <EmptyState title="暂时无法连接后端" description="请检查本地服务状态" action={<Button onClick={() => void load()}>重试</Button>} />
                  </div>
                )}
              </div>
              {(!authEnabled || isAdmin) && <DataManagementPanel />}
            </div>
          )}
        </div>
      </div>
    </>
  );
}
