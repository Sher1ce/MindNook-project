import { PageHeader } from "../components/PageHeader";
import { LearnerProfilePanel } from "../components/LearnerProfilePanel";
import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client";
import type { Health } from "../api/types";
import { Card } from "../components/Card";
import { Button } from "../components/Button";
import { Skeleton } from "../components/Skeleton";
import { EmptyState } from "../components/EmptyState";
import { useToast } from "../components/Toast";
import { readWebUsage } from "../utils/research";
import { THEMES, resolveTheme, setTheme, type ThemeId } from "../theme";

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
      <PageHeader title="设置" description={`前端 Beta 1.10 · ${health ? `后端 ${health.version} · ` : ""}查看服务状态与本地配置指引`} actions={<>
<Button variant="secondary" busy={loading} onClick={() => void load()}>
          刷新状态
        </Button>
      </>} />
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
