import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client";
import type { Health } from "../api/types";
import { Card } from "../components/Card";
import { Button } from "../components/Button";
import { Spinner } from "../components/Spinner";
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
      <div className="page-heading">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">设置</h1>
          <p className="mt-2 text-sm text-slate-500">查看服务状态与本地配置指引</p>
        </div>
        <Button variant="secondary" busy={loading} onClick={() => void load()}>
          刷新状态
        </Button>
      </div>
      {loading ? (
        <Spinner />
      ) : health ? (
        <div className="mb-6 grid grid-cols-2 gap-4">
          <Card>
            <p className="mb-3 text-sm text-slate-500">语言模型</p>
            <p className="font-medium">{health.llm.configured ? "已配置" : "未配置"}</p>
            <p className="mt-2 text-sm text-slate-500">{health.llm.model || "未指定模型"}</p>
          </Card>
          <Card>
            <p className="mb-3 text-sm text-slate-500">资料检索</p>
            <p className="font-medium">{health.embeddings.mode === "hybrid" ? "hybrid · 混合检索" : "fts · 全文检索"}</p>
            <p className="mt-2 break-words text-sm text-slate-500">{health.embeddings.model}</p>
          </Card>
          <Card>
            <p className="mb-3 text-sm text-slate-500">联网搜索 · Tavily</p>
            <p className="font-medium">{health.search.tavily_configured ? "已配置" : "未配置"}</p>
          </Card>
          <Card>
            <p className="mb-3 text-sm text-slate-500">后端服务</p>
            <p className="font-medium">{health.status === "ok" ? "运行正常" : health.status}</p>
            <p className="mt-2 text-sm text-slate-500">版本 {health.version}</p>
          </Card>
        </div>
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
        <p className="mb-4 text-sm leading-7 text-slate-500">
          在项目根目录参考 .env.example 创建 .env，填写模型服务和搜索密钥。以下变量与项目的 .env.example
          一致。保存后重启后端服务，本页面仅展示状态。
        </p>
        <pre className="overflow-x-auto rounded-lg bg-slate-900 p-5 text-sm leading-7 text-slate-100">
          <code>
            {
              "# 模型服务（兼容 OpenAI API）\nDEEPSEEK_API_KEY=你的模型服务密钥\nDEEPSEEK_BASE_URL=https://api.deepseek.com\nDEEPSEEK_MODEL=deepseek-chat\n\n# 联网搜索（可选）\nTAVILY_API_KEY=你的 Tavily 密钥"
            }
          </code>
        </pre>
        <p className="mt-4 text-sm text-slate-500">
          搜索密钥可在{" "}
          <a className="text-indigo-600 underline" href="https://tavily.com" target="_blank" rel="noreferrer">
            Tavily 官网
          </a>{" "}
          申请。
        </p>
      </Card>
      <Card>
        <h2 className="mb-3 font-semibold">关于 AI-learner</h2>
        <p className="text-sm text-slate-500">前端版本 Beta 1.2 · 本地学习与知识管理</p>
        <p className="mt-3 text-sm">
          <a className="text-indigo-600 underline" href="https://github.com/your-org/study-agent" target="_blank" rel="noreferrer">
            项目 GitHub（占位链接，待配置）
          </a>
        </p>
      </Card>
    </>
  );
}
