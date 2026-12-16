import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import {
  Activity,
  AlertCircle,
  CheckCircle2,
  Clock,
  ExternalLink,
  RefreshCw,
  ShieldAlert,
  X,
} from "lucide-react";
import { api, ApiError } from "../api/client";
import type { AgentRunSummary, WorkflowItem } from "../api/types";
import { formatRelativeTime } from "../utils/formatRelativeTime";

export interface BackgroundTaskItem {
  id: string;
  title: string;
  status: string;
  sessionId?: string | null;
  summary?: string | null;
  stepsCompleted?: number;
  stepsTotal?: number;
  updatedAt: string;
  source: "workflows" | "runs";
}

type TaskFilter = "all" | "active" | "approval";

const RUNNING_STATUSES = new Set(["running", "in_progress", "queued", "pending", "executing"]);
const APPROVAL_STATUSES = new Set(["waiting_confirmation", "awaiting_approval", "needs_confirmation", "paused"]);

function isRunningStatus(status: string): boolean {
  return RUNNING_STATUSES.has(status.toLowerCase());
}

function isApprovalStatus(status: string): boolean {
  return APPROVAL_STATUSES.has(status.toLowerCase());
}

function statusMeta(status: string): { label: string; toneClass: string; Icon: typeof Activity } {
  const s = status.toLowerCase();
  if (APPROVAL_STATUSES.has(s)) {
    return { label: "待审批", toneClass: "bg-cinnabar/12 text-cinnabar", Icon: ShieldAlert };
  }
  if (RUNNING_STATUSES.has(s)) {
    return { label: "运行中", toneClass: "bg-accent/12 text-accent", Icon: Activity };
  }
  if (s === "completed" || s === "done" || s === "succeeded") {
    return { label: "已完成", toneClass: "bg-positive/12 text-positive", Icon: CheckCircle2 };
  }
  if (s === "failed" || s === "error") {
    return { label: "失败", toneClass: "bg-cinnabar/12 text-cinnabar", Icon: AlertCircle };
  }
  if (s === "cancelled" || s === "undone") {
    return { label: s === "undone" ? "已撤销" : "已取消", toneClass: "bg-surface text-muted", Icon: Clock };
  }
  return { label: status || "未知", toneClass: "bg-surface text-muted", Icon: Clock };
}

function normalizeWorkflows(items: WorkflowItem[]): BackgroundTaskItem[] {
  return items.map((item, idx) => ({
    id: item.id || item.workflow_id || item.run_id || `wf-${idx}`,
    title: item.title || item.goal || "后台任务",
    status: item.status || "running",
    sessionId: item.session_id ?? null,
    summary: item.summary ?? null,
    stepsCompleted: item.steps_completed,
    stepsTotal: item.steps_total,
    updatedAt: item.updated_at || item.created_at || "",
    source: "workflows",
  }));
}

function normalizeRuns(runs: AgentRunSummary[]): BackgroundTaskItem[] {
  return runs.map((run) => ({
    id: run.run_id,
    title: run.goal || "执行任务",
    status: run.status || "running",
    sessionId: run.session_id,
    summary: run.summary ?? null,
    updatedAt: run.updated_at || run.created_at || "",
    source: "runs",
  }));
}

export function useBackgroundTasks(drawerOpen: boolean) {
  const [tasks, setTasks] = useState<BackgroundTaskItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [source, setSource] = useState<"workflows" | "runs">("workflows");
  const workflowsUnsupportedRef = useRef(false);

  const refresh = useCallback(async (silent = false) => {
    if (!silent) setLoading(true);
    setError(null);
    try {
      if (!workflowsUnsupportedRef.current) {
        try {
          const res = await api.workflows({ limit: 30 });
          const raw = res.workflows ?? res.items ?? res.runs ?? [];
          setTasks(normalizeWorkflows(Array.isArray(raw) ? raw : []));
          setSource("workflows");
          return;
        } catch (err) {
          if (err instanceof ApiError && [404, 405, 501].includes(err.status)) {
            workflowsUnsupportedRef.current = true;
          } else {
            throw err;
          }
        }
      }
      const res = await api.agentRuns({ limit: 30 });
      setTasks(normalizeRuns(res.runs ?? []));
      setSource("runs");
    } catch (err) {
      if (!silent) {
        setError(err instanceof Error ? err.message : "后台任务加载失败");
      }
    } finally {
      if (!silent) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh(true);
    const timer = window.setInterval(() => {
      void refresh(true);
    }, drawerOpen ? 8000 : 30000);
    const onChanged = () => void refresh(true);
    window.addEventListener("mindnook:workspace-changed", onChanged);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener("mindnook:workspace-changed", onChanged);
    };
  }, [refresh, drawerOpen]);

  useEffect(() => {
    if (drawerOpen) void refresh(false);
  }, [drawerOpen, refresh]);

  const activeCount = tasks.filter((t) => isRunningStatus(t.status)).length;
  const pendingApprovalCount = tasks.filter((t) => isApprovalStatus(t.status)).length;

  return { tasks, loading, error, source, activeCount, pendingApprovalCount, refresh };
}

interface BackgroundTasksDrawerProps {
  open: boolean;
  onClose: () => void;
  tasks: BackgroundTaskItem[];
  loading: boolean;
  error: string | null;
  source: "workflows" | "runs";
  onRefresh: () => void;
}

export function BackgroundTasksDrawer({
  open,
  onClose,
  tasks,
  loading,
  error,
  source,
  onRefresh,
}: BackgroundTasksDrawerProps) {
  const navigate = useNavigate();
  const reduceMotion = useReducedMotion();
  const [filter, setFilter] = useState<TaskFilter>("all");

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  const filtered = tasks.filter((item) => {
    if (filter === "active") return isRunningStatus(item.status);
    if (filter === "approval") return isApprovalStatus(item.status);
    return true;
  });

  return (
    <AnimatePresence>
      {open && (
        <div className="fixed inset-0 z-50 flex justify-end" role="presentation">
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.16 }}
            onClick={onClose}
            aria-hidden="true"
            className="absolute inset-0 bg-text/25 backdrop-blur-[1px]"
          />
          <motion.aside
            role="dialog"
            aria-modal="true"
            aria-label="后台任务中心"
            initial={{ opacity: 0, x: reduceMotion ? 0 : 28 }}
            animate={{ opacity: 1, x: 0 }}
            exit={{ opacity: 0, x: reduceMotion ? 0 : 20, pointerEvents: "none" }}
            transition={{ duration: 0.22, ease: [0.32, 0.72, 0, 1] }}
            className="relative z-10 flex h-full w-full max-w-[400px] flex-col border-l border-line bg-ground shadow-float"
          >
            <header className="flex shrink-0 items-center justify-between gap-2 border-b border-line px-4 py-3">
              <div className="min-w-0">
                <h2 className="font-display text-lg font-normal text-text">后台任务中心</h2>
                <p className="text-[11px] text-muted">
                  {source === "workflows" ? "统一工作流与执行队列" : "Agent 执行记录（兼容视图）"}
                </p>
              </div>
              <div className="flex items-center gap-1">
                <button
                  type="button"
                  onClick={onRefresh}
                  disabled={loading}
                  aria-label="刷新任务列表"
                  title="刷新"
                  className="editorial-press flex h-8 w-8 items-center justify-center rounded-control text-muted hover:bg-surface hover:text-text disabled:opacity-50"
                >
                  <RefreshCw size={14} className={loading ? "animate-spin" : ""} aria-hidden="true" />
                </button>
                <button
                  type="button"
                  onClick={onClose}
                  aria-label="关闭后台任务抽屉"
                  className="editorial-press flex h-8 w-8 items-center justify-center rounded-control text-muted hover:bg-surface hover:text-text"
                >
                  <X size={16} aria-hidden="true" />
                </button>
              </div>
            </header>

            <div className="flex shrink-0 items-center gap-1 border-b border-rule px-4 py-2" role="tablist" aria-label="任务筛选">
              {([
                { id: "all", label: "全部", count: tasks.length },
                { id: "active", label: "进行中", count: tasks.filter((t) => isRunningStatus(t.status)).length },
                { id: "approval", label: "待审批", count: tasks.filter((t) => isApprovalStatus(t.status)).length },
              ] as const).map((tab) => (
                <button
                  key={tab.id}
                  type="button"
                  role="tab"
                  aria-selected={filter === tab.id}
                  onClick={() => setFilter(tab.id)}
                  className="editorial-press inline-flex h-7 items-center gap-1.5 rounded-control px-2.5 text-xs font-medium transition-colors"
                >
                  <span>{tab.label}</span>
                  <span className="num text-[11px] opacity-75">{tab.count}</span>
                </button>
              ))}
            </div>

            <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain">
              {error && (
                <div role="alert" className="mx-4 mt-3 rounded-control border border-cinnabar/35 bg-cinnabar/5 px-3 py-2 text-xs text-cinnabar">
                  {error}
                </div>
              )}

              {loading && tasks.length === 0 ? (
                <div className="px-4 py-10 text-center text-xs text-muted">正在加载后台任务…</div>
              ) : filtered.length === 0 ? (
                <div className="px-4 py-12 text-center text-xs text-muted">
                  {filter === "all" ? "当前没有后台执行记录。" : "该筛选条件下暂无任务。"}
                </div>
              ) : (
                <ul className="list-hairline">
                  {filtered.map((task) => {
                    const meta = statusMeta(task.status);
                    const StatusIcon = meta.Icon;
                    const rel = task.updatedAt ? formatRelativeTime(task.updatedAt) : "";
                    return (
                      <li key={task.id} className="list-hairline-row px-4 py-3">
                        <div className="flex items-start justify-between gap-2">
                          <span className="min-w-0 flex-1 text-[13px] font-medium leading-snug text-text">
                            {task.title}
                          </span>
                          <span className={`inline-flex shrink-0 items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium ${meta.toneClass}`}>
                            <StatusIcon size={11} aria-hidden="true" />
                            {meta.label}
                          </span>
                        </div>
                        {task.summary && (
                          <p className="mt-1 line-clamp-2 text-xs leading-relaxed text-muted">
                            {task.summary}
                          </p>
                        )}
                        <div className="mt-2 flex items-center justify-between gap-2 text-[11px] text-muted">
                          <div className="flex items-center gap-2">
                            {typeof task.stepsTotal === "number" && task.stepsTotal > 0 && (
                              <span className="num">
                                步骤 {task.stepsCompleted ?? 0}/{task.stepsTotal}
                              </span>
                            )}
                            {rel && <span className="num">{rel}</span>}
                          </div>
                          {task.sessionId && (
                            <button
                              type="button"
                              onClick={() => {
                                onClose();
                                navigate(`/?session=${encodeURIComponent(task.sessionId!)}`);
                              }}
                              className="inline-flex items-center gap-1 font-medium text-accent hover:underline"
                            >
                              前往会话 <ExternalLink size={11} aria-hidden="true" />
                            </button>
                          )}
                        </div>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>
          </motion.aside>
        </div>
      )}
    </AnimatePresence>
  );
}
