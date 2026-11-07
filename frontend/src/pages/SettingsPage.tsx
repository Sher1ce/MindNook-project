import { PageHeader } from "../components/PageHeader";
import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client";
import type { Health } from "../api/types";
import { Card } from "../components/Card";
import { Button } from "../components/Button";
import { Skeleton } from "../components/Skeleton";
import { EmptyState } from "../components/EmptyState";
import { useToast } from "../components/Toast";
export function SettingsPage() {
  const toast = useToast();
  const [health, setHealth] = useState<Health | null>(null);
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
      <PageHeader title="设置" description={`前端 Beta 1.7 · ${health ? `后端 ${health.version} · ` : ""}查看服务状态与本地配置指引`} actions={<>
<Button variant="secondary" busy={loading} onClick={() => void load()}>
          刷新状态
        </Button>
      </>} />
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
