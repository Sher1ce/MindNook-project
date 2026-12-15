import { useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  Database,
  ExternalLink,
  FileDiff,
  History,
  RotateCcw,
  ShieldCheck,
  X,
} from "lucide-react";
import { Link } from "react-router-dom";
import { api } from "../../api/client";
import type { AgentConfirmationRequired, AgentRunEvent, AgentRunVerification } from "../../api/types";
import { Badge } from "../Badge";
import { Button } from "../Button";
import { useToast } from "../Toast";

type ActionCardState = "pending" | "approved" | "cancelled" | "undone" | "expired";

const TOOL_LABELS: Record<string, string> = {
  workspace_write: "写入工作区文件",
  workspace_patch: "修改工作区文件",
  create_study_course: "创建课程草稿",
  update_course_outline: "更新课程大纲",
  upsert_lesson_content: "编辑讲义内容",
  save_note_or_card_draft: "保存笔记/卡片草稿",
  save_text_to_library: "入库学习资料",
  create_english_study_plan: "创建英语学习计划",
  remember_learner_memory: "记录学习记忆",
  pull_mistake_drill: "抽取错题重测",
  grade_and_record: "批改并记录作答",
};

const EVENT_LABELS: Record<string, string> = {
  confirmation_required: "生成预览，等待确认",
  action_approved: "已确认执行",
  action_cancelled: "已取消操作",
  execution_started: "正在执行写入",
  verification_result: "已完成回读校验",
  action_undone: "已撤销并恢复原内容",
};

const FIELD_LABELS: Record<string, string> = {
  title: "标题",
  goal: "目标",
  kind: "类型",
  content: "内容",
  back: "背面",
  summary: "摘要",
  tier: "层级",
  book: "词书",
  daily_target: "每日目标",
  course_id: "课程 ID",
  lesson_id: "课时 ID",
  drill_id: "练习 ID",
  subject_id: "学科 ID",
  lessons: "课时列表",
};

function deriveInitialState(
  runStatus?: string | null,
  confirmationStatus?: string | null,
  hasPendingConfirmation?: boolean,
): ActionCardState {
  if (runStatus === "undone") return "undone";
  if (confirmationStatus === "approved" || runStatus === "completed") return "approved";
  if (confirmationStatus === "cancelled" || runStatus === "cancelled") return "cancelled";
  if (confirmationStatus === "expired") return "expired";
  return hasPendingConfirmation ? "pending" : "approved";
}

function formatChangeValue(val: unknown): string {
  if (typeof val === "string") return val.length > 140 ? `${val.slice(0, 140)}…` : val;
  if (Array.isArray(val)) return `共 ${val.length} 项`;
  if (val && typeof val === "object") return JSON.stringify(val).slice(0, 120);
  return String(val ?? "");
}

function renderDiffLines(diff: string) {
  return diff.split(/\r?\n/).map((line, index) => {
    const isAdd = line.startsWith("+") && !line.startsWith("+++");
    const isDel = line.startsWith("-") && !line.startsWith("---");
    const isMeta = line.startsWith("@@") || line.startsWith("---") || line.startsWith("+++");
    return (
      <div
        key={index}
        className={
          isAdd
            ? "bg-positive/10 px-2.5 text-positive"
            : isDel
              ? "bg-negative/10 px-2.5 text-negative line-through opacity-85"
              : isMeta
                ? "bg-surface/80 px-2.5 text-[11px] font-medium text-muted"
                : "px-2.5 text-text/85"
        }
      >
        <span className="whitespace-pre-wrap break-all">{line || " "}</span>
      </div>
    );
  });
}

export function RunActionCard({
  confirmation,
  runId,
  runStatus,
  confirmationStatus,
  verification: initialVerification,
  disabled = false,
}: {
  confirmation?: AgentConfirmationRequired | null;
  runId?: string | null;
  runStatus?: string | null;
  confirmationStatus?: string | null;
  verification?: AgentRunVerification | null;
  disabled?: boolean;
}) {
  const toast = useToast();
  const effectiveRunId = confirmation?.run_id || runId || "";
  const [state, setState] = useState<ActionCardState>(() =>
    deriveInitialState(runStatus, confirmationStatus, Boolean(confirmation)),
  );
  const [busy, setBusy] = useState(false);
  const [expanded, setExpanded] = useState(Boolean(confirmation));
  const [timelineOpen, setTimelineOpen] = useState(false);
  const [timelineLoading, setTimelineLoading] = useState(false);
  const [events, setEvents] = useState<AgentRunEvent[]>([]);
  const [loadedStepId, setLoadedStepId] = useState<string | null>(confirmation?.step_id ?? null);
  const [loadedToolName, setLoadedToolName] = useState<string>(confirmation?.tool_name ?? "");
  const [loadedTarget, setLoadedTarget] = useState<string>("");
  const [verification, setVerification] = useState<AgentRunVerification | null>(initialVerification ?? null);
  const [error, setError] = useState("");

  const preview = confirmation?.preview;
  const toolName = confirmation?.tool_name || loadedToolName;
  const isWorkspace = Boolean(preview?.path) || toolName === "workspace_write" || toolName === "workspace_patch";
  const reversible = preview?.reversible !== undefined ? preview.reversible : isWorkspace;
  const path = preview?.path || verification?.path || loadedTarget;
  const titleText = path || preview?.target_label || TOOL_LABELS[toolName] || "执行记录";
  const diff = preview?.diff || "";
  const changes = preview?.changes && typeof preview.changes === "object" ? Object.entries(preview.changes) : [];
  const hasPreviewBody = Boolean(diff || changes.length > 0);
  const workspaceUrl = path ? `/notes/archive?tab=workspace&file=${encodeURIComponent(path)}` : "";
  const verifiedHash = verification?.content_hash;

  async function toggleTimeline() {
    const next = !timelineOpen;
    setTimelineOpen(next);
    if (!next || !effectiveRunId || events.length > 0 || timelineLoading) return;
    setTimelineLoading(true);
    try {
      const detail = await api.agentRun(effectiveRunId);
      setEvents(detail.events ?? []);
      const lastStep = detail.steps?.[detail.steps.length - 1];
      if (lastStep) {
        setLoadedStepId(lastStep.step_id);
        setLoadedToolName(lastStep.tool_name);
        if (lastStep.entity_ref) setLoadedTarget(lastStep.entity_ref);
      }
      if (detail.verification && !verification) setVerification(detail.verification);
    } catch {
      const res = await api.agentRunEvents(effectiveRunId).catch(() => ({ events: [] }));
      setEvents(res.events ?? []);
    } finally {
      setTimelineLoading(false);
    }
  }

  async function handleConfirm(decision: "approve" | "cancel") {
    if (!confirmation || busy || disabled || state !== "pending") return;
    setBusy(true);
    setError("");
    try {
      const res = await api.confirmAgentRun(confirmation.run_id, confirmation.confirmation_id, decision);
      if (res.events?.length) setEvents(res.events);
      if (decision === "approve") {
        setState("approved");
        if (res.verification) setVerification(res.verification);
        if (isWorkspace && path) {
          window.dispatchEvent(new CustomEvent("mindnook:workspace-changed", { detail: { path } }));
        }
        toast(`已执行「${titleText}」并通过回读校验`, "success");
      } else {
        setState("cancelled");
        toast("已取消本次操作");
      }
    } catch (cause) {
      const msg = cause instanceof Error ? cause.message : "操作失败，请重试";
      setError(msg);
      toast(msg, "error");
    } finally {
      setBusy(false);
    }
  }

  async function handleUndo() {
    const stepId = confirmation?.step_id || loadedStepId;
    if (!effectiveRunId || !stepId || busy || disabled || state !== "approved" || !reversible) return;
    setBusy(true);
    setError("");
    try {
      const res = await api.undoAgentRun(effectiveRunId, stepId);
      if (res.events?.length) setEvents(res.events);
      setState("undone");
      if (isWorkspace && path) {
        window.dispatchEvent(new CustomEvent("mindnook:workspace-changed", { detail: { path } }));
      }
      toast(`已撤销「${titleText}」的修改`, "success");
    } catch (cause) {
      const msg = cause instanceof Error ? cause.message : "撤销失败，目标可能已被再次修改";
      setError(msg);
      toast(msg, "error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div
      role="region"
      aria-label={`操作确认与执行记录：${titleText}`}
      className="my-3 overflow-hidden rounded-panel border border-line bg-ground shadow-card"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line bg-surface/55 px-3.5 py-2.5">
        <div className="flex min-w-0 items-center gap-2">
          {isWorkspace ? (
            <FileDiff size={15} className="shrink-0 text-accent" aria-hidden="true" />
          ) : (
            <Database size={15} className="shrink-0 text-accent" aria-hidden="true" />
          )}
          <span className="truncate font-mono text-xs font-semibold text-text" title={titleText}>
            {titleText}
          </span>
          {state === "pending" && <Badge tone="warning">待确认</Badge>}
          {state === "approved" && (
            <Badge tone="positive">
              <span className="inline-flex items-center gap-1">
                <ShieldCheck size={11} aria-hidden="true" />已写入 · 已验证
              </span>
            </Badge>
          )}
          {state === "undone" && <Badge tone="neutral">已撤销</Badge>}
          {state === "cancelled" && <Badge tone="neutral">已取消</Badge>}
          {state === "expired" && <Badge tone="neutral">已过期</Badge>}
        </div>

        <div className="flex shrink-0 items-center gap-2">
          {isWorkspace && workspaceUrl && (
            <Link
              to={workspaceUrl}
              className="inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-control px-2 py-1 text-xs font-medium text-muted transition-colors hover:bg-surface hover:text-text"
            >
              打开工作区 <ExternalLink size={11} aria-hidden="true" />
            </Link>
          )}
          {effectiveRunId && (
            <button
              type="button"
              onClick={() => void toggleTimeline()}
              aria-expanded={timelineOpen}
              className="inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-control px-1.5 py-1 text-xs text-muted transition-colors hover:bg-surface hover:text-text"
            >
              <History size={12} aria-hidden="true" />
              执行轨迹
            </button>
          )}
          {hasPreviewBody && (
            <button
              type="button"
              onClick={() => setExpanded((prev) => !prev)}
              aria-expanded={expanded}
              className="inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-control px-1.5 py-1 text-xs text-muted hover:bg-surface hover:text-text"
            >
              {expanded ? <ChevronUp size={13} aria-hidden="true" /> : <ChevronDown size={13} aria-hidden="true" />}
              {expanded ? "收起差异" : "查看差异"}
            </button>
          )}
        </div>
      </div>

      {hasPreviewBody && expanded && (
        <div className="max-h-56 overflow-y-auto border-b border-line bg-canvas/50 py-2">
          {diff ? (
            <div className="font-mono text-[12px] leading-5">{renderDiffLines(diff)}</div>
          ) : (
            <div className="space-y-1.5 px-3.5 text-xs">
              {preview?.replaces_entire_outline && (
                <div className="flex items-center gap-1.5 rounded-control bg-warning/10 px-2.5 py-1.5 text-warning">
                  <AlertTriangle size={13} className="shrink-0" aria-hidden="true" />
                  <span>将替换完整课程大纲（当前 {preview.current_lessons?.length ?? 0} 节课时）。</span>
                </div>
              )}
              {changes.map(([key, val]) => (
                <div key={key} className="flex items-baseline gap-2 leading-5">
                  <span className="shrink-0 font-medium text-muted">{FIELD_LABELS[key] || key}：</span>
                  <span className="break-all text-text">{formatChangeValue(val)}</span>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {timelineOpen && (
        <div className="border-b border-line bg-surface/30 px-3.5 py-2.5 text-xs">
          {timelineLoading ? (
            <span className="inline-flex items-center gap-1.5 text-muted">
              <Clock size={12} className="animate-spin" aria-hidden="true" /> 正在加载执行轨迹...
            </span>
          ) : events.length === 0 ? (
            <span className="text-muted">暂无更多执行事件记录。</span>
          ) : (
            <ol className="space-y-1.5">
              {events.map((ev) => (
                <li key={`${ev.seq}-${ev.event_type}`} className="flex items-start gap-2 text-text/90">
                  <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-accent" aria-hidden="true" />
                  <span className="shrink-0 whitespace-nowrap font-mono text-[11px] text-muted">#{ev.seq}</span>
                  <span className="min-w-0">{EVENT_LABELS[ev.event_type] || ev.event_type}</span>
                  {typeof ev.payload?.tool_name === "string" && (
                    <span className="shrink-0 whitespace-nowrap text-[11px] text-muted">
                      ({TOOL_LABELS[ev.payload.tool_name] || ev.payload.tool_name})
                    </span>
                  )}
                </li>
              ))}
            </ol>
          )}
        </div>
      )}

      {error && (
        <p role="alert" className="border-b border-line bg-negative/5 px-3.5 py-2 text-xs text-negative">
          {error}
        </p>
      )}

      <div className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5 text-xs">
        {state === "pending" && confirmation ? (
          <>
            <span className="text-muted">
              {reversible
                ? "确认后将原子写入并回读校验，支持一键撤销。"
                : "确认后将写入数据库并回读校验（该操作暂不支持自动撤销）。"}
            </span>
            <div className="flex flex-wrap items-center gap-2">
              <Button
                variant="secondary"
                className="!min-h-8 !px-3 text-xs"
                disabled={busy || disabled}
                onClick={() => void handleConfirm("cancel")}
              >
                <X size={13} aria-hidden="true" />取消
              </Button>
              <Button
                className="!min-h-8 !px-3 text-xs"
                busy={busy}
                disabled={disabled}
                onClick={() => void handleConfirm("approve")}
              >
                <CheckCircle2 size={13} aria-hidden="true" />确认修改
              </Button>
            </div>
          </>
        ) : state === "approved" ? (
          <>
            <span className="text-muted">
              已通过内容回读校验{verifiedHash ? `（${verifiedHash.slice(0, 8)}）` : ""}
              {!reversible ? " · 数据库写入不可撤销" : ""}。
            </span>
            {reversible && (confirmation?.step_id || loadedStepId) && (
              <Button
                variant="secondary"
                className="!min-h-8 !px-3 text-xs"
                busy={busy}
                disabled={disabled}
                onClick={() => void handleUndo()}
              >
                <RotateCcw size={13} aria-hidden="true" />撤销修改
              </Button>
            )}
          </>
        ) : (
          <span className="text-muted">
            {state === "undone"
              ? "已恢复修改前的内容。"
              : state === "expired"
                ? "确认已过期，未执行写入。"
                : "已取消，未改动任何内容。"}
          </span>
        )}
      </div>
    </div>
  );
}
