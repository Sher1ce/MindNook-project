import { useCallback, useEffect, useRef, useState } from "react";
import { ArrowRight, RefreshCw } from "lucide-react";
import { api } from "../../api/client";
import type { AdminOverview } from "../../api/types";
import { Badge } from "../Badge";
import { Button } from "../Button";
import { EmptyState } from "../EmptyState";
import { Skeleton } from "../Skeleton";
import { errorMessage, formatBytes, isForbiddenError, useLatestRequest } from "./useAdminGuard";

interface AdminOverviewViewProps {
  onNavigate: (tab: "members" | "invites" | "feedback") => void;
  onForbidden: () => void;
}

export function AdminOverviewView({ onNavigate, onForbidden }: AdminOverviewViewProps) {
  const [overview, setOverview] = useState<AdminOverview | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const { nextSeq, isCurrent } = useLatestRequest();
  const onForbiddenRef = useRef(onForbidden);
  onForbiddenRef.current = onForbidden;

  const load = useCallback(async () => {
    const seq = nextSeq();
    setLoading(true);
    setError("");
    try {
      const data = await api.authAdminOverview();
      if (!isCurrent(seq)) return;
      setOverview(data);
    } catch (cause) {
      if (!isCurrent(seq)) return;
      if (isForbiddenError(cause)) {
        setOverview(null);
        onForbiddenRef.current();
        return;
      }
      setError(errorMessage(cause, "站点概览加载失败，请重试。"));
    } finally {
      if (isCurrent(seq)) setLoading(false);
    }
  }, [isCurrent, nextSeq]);

  useEffect(() => {
    void load();
  }, [load]);

  const totals = overview?.totals;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line pb-4">
        <div className="min-w-0">
          <h2 className="text-base font-semibold text-text">站点概览</h2>
          <p className="mt-1 text-xs text-muted">查看账号、邀请码与存储资源摘要，以及成员当前生效的每日配额。</p>
        </div>
        <Button variant="secondary" busy={loading} className="min-h-11 sm:min-h-9" onClick={() => void load()}>
          <RefreshCw size={14} aria-hidden="true" />
          刷新
        </Button>
      </div>

      {overview && error && (
        <div role="alert" className="flex flex-wrap items-center justify-between gap-2 rounded-row border border-negative/40 bg-surface px-3.5 py-2.5 text-sm text-negative">
          <span>刷新失败，当前保留上次读取结果：{error}</span>
          <Button variant="secondary" className="min-h-11 sm:min-h-8" onClick={() => void load()}>
            重试
          </Button>
        </div>
      )}

      {loading && !overview ? (
        <Skeleton rows={3} />
      ) : !overview ? (
        <EmptyState
          title="站点概览加载失败"
          description={error || "请检查服务状态后重试。"}
          action={<Button onClick={() => void load()}>重试</Button>}
        />
      ) : totals ? (
        <>
          <div className="grid gap-3 md:grid-cols-3">
            <section className="flex flex-col justify-between gap-3 rounded-row border border-line bg-surface p-4">
              <div>
                <div className="text-xs font-medium text-muted">账号</div>
                <div className="num mt-1.5 text-xl font-semibold text-text">
                  {totals.active_users} / {totals.users}
                </div>
                <p className="mt-1 text-xs text-muted">
                  活跃 / 总账号 · {totals.chat_sessions} 会话 · {totals.chat_messages} 消息
                </p>
              </div>
              <div>
                <Button
                  variant="secondary"
                  className="min-h-11 w-full justify-between sm:min-h-9"
                  onClick={() => onNavigate("members")}
                >
                  <span>查看成员</span>
                  <ArrowRight size={14} aria-hidden="true" />
                </Button>
              </div>
            </section>

            <section className="flex flex-col justify-between gap-3 rounded-row border border-line bg-surface p-4">
              <div>
                <div className="text-xs font-medium text-muted">邀请</div>
                <div className="num mt-1.5 text-xl font-semibold text-text">{totals.invites_active}</div>
                <p className="mt-1 text-xs text-muted">当前有效且未过期的可用邀请码</p>
              </div>
              <div>
                <Button
                  variant="secondary"
                  className="min-h-11 w-full justify-between sm:min-h-9"
                  onClick={() => onNavigate("invites")}
                >
                  <span>管理邀请码</span>
                  <ArrowRight size={14} aria-hidden="true" />
                </Button>
              </div>
            </section>

            <section className="flex flex-col justify-between gap-3 rounded-row border border-line bg-surface p-4">
              <div>
                <div className="text-xs font-medium text-muted">资源</div>
                <div className="num mt-1.5 text-xl font-semibold text-text">{formatBytes(totals.db_bytes)}</div>
                <p className="mt-1 text-xs text-muted">
                  数据库 · 上传 {formatBytes(totals.uploads_bytes)} · {totals.documents} 文档 · {totals.knowledge_points} 知识点
                </p>
              </div>
              <div className="text-xs text-muted">数据与备份请在个人设置「数据与状态」操作</div>
            </section>
          </div>

          <section className="space-y-2.5 border-t border-line pt-4">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <h3 className="text-sm font-semibold text-text">生效用量上限</h3>
              <span className="text-xs text-muted">展示站点默认与自定义覆盖后的实际每日上限</span>
            </div>
            {overview.users.length === 0 ? (
              <p className="py-3 text-sm text-muted">暂无成员记录。</p>
            ) : (
              <ul className="divide-y divide-line rounded-row border border-line">
                {overview.users.map((row) => (
                  <li key={row.user_id} className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5 text-xs">
                    <div className="flex min-w-0 flex-wrap items-center gap-2">
                      <span className="font-medium text-text">{row.display_name || row.username}</span>
                      <span className="text-muted">@{row.username}</span>
                      <Badge tone={row.role === "admin" ? "positive" : "neutral"}>
                        {row.role === "admin" ? "管理员" : "成员"}
                      </Badge>
                    </div>
                    <div className="num flex flex-wrap items-center gap-3 text-muted">
                      <span>对话 {row.daily_chat_used} / {row.daily_chat_limit ?? "不限"}</span>
                      <span>搜索 {row.daily_web_used} / {row.daily_web_limit ?? "不限"}</span>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </>
      ) : null}
    </div>
  );
}
