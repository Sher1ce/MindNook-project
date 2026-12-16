import { useCallback, useEffect, useState } from "react";
import { ArrowRight, MessageSquare, PencilLine, RefreshCw, Sparkles, Target, TrendingUp, AlertCircle } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { api } from "../../api/client";
import type { LearnerPortrait } from "../../api/types";
import { Button } from "../Button";
import { Skeleton } from "../Skeleton";
import { useToast } from "../Toast";
import { ReportBarsCard, ReportPyramidCard } from "../chat/ReportVisualBlock";

export function LearnerPortraitPanel({ onInspectMemories }: { onInspectMemories?: () => void }) {
  const toast = useToast();
  const navigate = useNavigate();
  const [portrait, setPortrait] = useState<LearnerPortrait | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const data = await api.memoryPortrait();
      setPortrait(data);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "画像加载失败，请稍后重试。");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function handleRefresh() {
    if (refreshing) return;
    setRefreshing(true);
    try {
      const data = await api.refreshMemoryPortrait();
      setPortrait(data);
      toast("已基于最新记忆与学情刷新画像", "success");
    } catch (cause) {
      toast(cause instanceof Error ? cause.message : "刷新失败", "error");
    } finally {
      setRefreshing(false);
    }
  }

  function handleAskInChat() {
    navigate("/chat?prompt=" + encodeURIComponent("请结合智慧库记忆和最近学情，告诉我你对我的了解、性格与学习特点、目前存在的问题和下一步建议"));
  }

  if (loading) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-28 w-full rounded-panel" />
        <div className="grid gap-4 lg:grid-cols-2">
          <Skeleton className="h-64 w-full rounded-panel" />
          <Skeleton className="h-64 w-full rounded-panel" />
        </div>
      </div>
    );
  }

  if (error || !portrait) {
    return (
      <div className="rounded-panel border border-line bg-ground p-6 text-center">
        <p className="text-sm text-negative">{error || "暂无画像数据"}</p>
        <Button variant="secondary" className="mt-3" onClick={() => void load()}>
          重新加载
        </Button>
      </div>
    );
  }

  return (
    <div className="space-y-5">
      {/* 顶部总览横幅 */}
      <div className="rounded-panel border border-line bg-ground p-5 shadow-card">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="min-w-0 flex-1 space-y-1.5">
            <div className="inline-flex items-center gap-1.5 rounded-pill bg-accent/10 px-2.5 py-0.5 text-xs font-medium text-accent">
              <Sparkles size={12} aria-hidden="true" />
              AI 眼中的你 · 基于 {portrait.memory_count} 条活动记忆
            </div>
            <h2 className="text-base font-semibold leading-6 text-text">{portrait.headline}</h2>
            <p className="text-xs text-muted">
              更新于 {new Date(portrait.generated_at).toLocaleString()}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {onInspectMemories && (
              <Button variant="secondary" onClick={onInspectMemories}>
                <PencilLine size={14} aria-hidden="true" />
                查看与纠偏记忆
              </Button>
            )}
            <Button variant="secondary" busy={refreshing} onClick={() => void handleRefresh()}>
              <RefreshCw size={14} aria-hidden="true" />
              深度刷新画像
            </Button>
            <Button onClick={handleAskInChat}>
              <MessageSquare size={14} aria-hidden="true" />
              在对话中聊聊
            </Button>
          </div>
        </div>
      </div>

      {/* 主体两栏结构：左栏性格/特点/优劣势，右栏可视化条形图与层级架构 */}
      <div className="grid gap-5 lg:grid-cols-2">
        <div className="min-w-0 space-y-4">
          {/* 性格与学习风格对照表 */}
          <div className="overflow-hidden rounded-panel border border-line bg-ground shadow-card">
            <div className="border-b border-line bg-surface/55 px-4 py-2.5 text-xs font-semibold text-text">
              学习风格与特点对照
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-line bg-surface/25 text-muted">
                    <th className="w-28 px-4 py-2 font-medium">维度</th>
                    <th className="px-4 py-2 font-medium">观察与表现</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {portrait.traits.map((trait, idx) => (
                    <tr key={`${trait.dimension}-${idx}`}>
                      <td className="px-4 py-2.5 align-top font-medium text-text">{trait.dimension}</td>
                      <td className="px-4 py-2.5 leading-5 text-text/85">{trait.description}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {/* 优势与当前瓶颈 */}
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="rounded-panel border border-line bg-ground p-4 shadow-card">
              <div className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-positive">
                <TrendingUp size={14} aria-hidden="true" />
                你的优势与潜力
              </div>
              <ul className="space-y-1.5 text-xs leading-5 text-text/90">
                {portrait.strengths.map((item, i) => (
                  <li key={i} className="flex items-start gap-1.5">
                    <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-positive" aria-hidden="true" />
                    <span>{item}</span>
                  </li>
                ))}
              </ul>
            </div>

            <div className="rounded-panel border border-line bg-ground p-4 shadow-card">
              <div className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-warning">
                <AlertCircle size={14} aria-hidden="true" />
                当前存在的问题
              </div>
              <ul className="space-y-1.5 text-xs leading-5 text-text/90">
                {portrait.bottlenecks.map((item, i) => (
                  <li key={i} className="flex items-start gap-1.5">
                    <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-warning" aria-hidden="true" />
                    <span>{item}</span>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </div>

        <div className="min-w-0 space-y-4">
          <ReportBarsCard
            items={portrait.dimensions}
            title="学习状态与能力维度"
            subtitle="近 14 天记录"
            disclaimer={portrait.disclaimer}
          />
          <ReportPyramidCard items={portrait.value_layers} title="学习目标与实践层级" />
        </div>
      </div>

      {/* 下一步行动建议 */}
      <div className="rounded-panel border border-line bg-ground p-4 shadow-card">
        <div className="mb-2.5 flex items-center gap-1.5 text-xs font-semibold text-accent">
          <Target size={14} aria-hidden="true" />
          下一步可执行建议
        </div>
        <div className="grid gap-2 sm:grid-cols-2">
          {portrait.next_actions.map((act, i) => (
            <div key={i} className="flex items-start gap-2 rounded-card border border-line bg-surface/40 px-3 py-2 text-xs leading-5 text-text">
              <ArrowRight size={13} className="mt-1 shrink-0 text-accent" aria-hidden="true" />
              <span>{act}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
