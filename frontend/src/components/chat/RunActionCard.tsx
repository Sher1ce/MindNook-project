import { useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  Database,
  Download,
  ExternalLink,
  FileDiff,
  History,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
  SlidersHorizontal,
  X,
} from "lucide-react";
import { Link } from "react-router-dom";
import { api, ApiError } from "../../api/client";
import type {
  AgentConfirmationRequired,
  AgentRunEvent,
  AgentRunReviseInput,
  AgentRunStep,
  AgentRunVerification,
} from "../../api/types";
import { Badge } from "../Badge";
import { Button } from "../Button";
import { useToast } from "../Toast";
import { RunReviseForm } from "./RunReviseForm";
import {
  deriveInitialState,
  EVENT_LABELS,
  FIELD_LABELS,
  formatChangeValue,
  resolvedConfirmations,
  TOOL_LABELS,
  type ActionCardState,
} from "./runActionHelpers";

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
              ? "bg-cinnabar/10 px-2.5 text-cinnabar line-through opacity-85"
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
  stepsTotal: initialStepsTotal,
  stepsCompleted: initialStepsCompleted,
  disabled = false,
}: {
  confirmation?: AgentConfirmationRequired | null;
  runId?: string | null;
  runStatus?: string | null;
  confirmationStatus?: string | null;
  verification?: AgentRunVerification | null;
  stepsTotal?: number | null;
  stepsCompleted?: number | null;
  disabled?: boolean;
}) {
  const toast = useToast();
  const cachedResolution = confirmation?.confirmation_id
    ? resolvedConfirmations.get(confirmation.confirmation_id)
    : undefined;
  const [activeConfirmation, setActiveConfirmation] = useState<AgentConfirmationRequired | null>(confirmation ?? null);
  const effectiveRunId = activeConfirmation?.run_id || runId || "";
  const [state, setState] = useState<ActionCardState>(() =>
    cachedResolution?.state ?? deriveInitialState(runStatus, confirmationStatus, Boolean(confirmation)),
  );
  const [busy, setBusy] = useState(false);
  const [expanded, setExpanded] = useState(Boolean(confirmation) && !cachedResolution);
  const [reviseOpen, setReviseOpen] = useState(false);
  const [timelineOpen, setTimelineOpen] = useState(false);
  const [timelineLoading, setTimelineLoading] = useState(false);
  const [events, setEvents] = useState<AgentRunEvent[]>([]);
  const [steps, setSteps] = useState<AgentRunStep[]>([]);
  const [stepsTotal, setStepsTotal] = useState<number>(initialStepsTotal ?? 1);
  const [stepsCompleted, setStepsCompleted] = useState<number>(cachedResolution?.stepsCompleted ?? initialStepsCompleted ?? 0);
  const [loadedStepId, setLoadedStepId] = useState<string | null>(confirmation?.step_id ?? null);
  const [loadedToolName, setLoadedToolName] = useState<string>(confirmation?.tool_name ?? "");
  const [loadedTarget, setLoadedTarget] = useState<string>("");
  const [verification, setVerification] = useState<AgentRunVerification | null>(
    cachedResolution?.verification ?? initialVerification ?? null,
  );
  const [error, setError] = useState("");

  useEffect(() => {
    if (!confirmation) return;
    const resolved = resolvedConfirmations.get(confirmation.confirmation_id);
    if (resolved) {
      setState(resolved.state);
      if (resolved.verification) setVerification(resolved.verification);
      if (typeof resolved.stepsCompleted === "number") setStepsCompleted(resolved.stepsCompleted);
      return;
    }
    if (!activeConfirmation && state === "pending") {
      setActiveConfirmation(confirmation);
    }
  }, [confirmation, activeConfirmation, state]);

  useEffect(() => {
    if (state !== "pending") return;
    const derived = deriveInitialState(runStatus, confirmationStatus, Boolean(activeConfirmation));
    if (derived !== "pending") setState(derived);
  }, [runStatus, confirmationStatus, activeConfirmation, state]);

  const preview = activeConfirmation?.preview;
  const toolName = activeConfirmation?.tool_name || loadedToolName;
  const isWorkspace = Boolean(preview?.path) || (!preview?.target_label && (toolName === "workspace_write" || toolName === "workspace_patch" || toolName === "export_study_document"));
  const reversible = preview?.reversible !== undefined ? preview.reversible : isWorkspace;
  const path = activeConfirmation ? (preview?.path || "") : (verification?.path || loadedTarget);
  const titleText = path || preview?.target_label || TOOL_LABELS[toolName] || "执行记录";
  const diff = preview?.diff || "";
  const changes = preview?.changes && typeof preview.changes === "object" ? Object.entries(preview.changes) : [];
  const hasPreviewBody = Boolean(diff || changes.length > 0 || preview?.preview_excerpt);
  const workspaceUrl = path ? `/notes/archive?tab=workspace&file=${encodeURIComponent(path)}` : "";
  const downloadUrl = path ? `/api/workspace/download?path=${encodeURIComponent(path)}` : "";
  const verifiedHash = verification?.content_hash;
  const isMultiStep = stepsTotal > 1;
  const activeStepNumber = Math.min(stepsCompleted + (state === "pending" ? 1 : 0), stepsTotal);

  async function loadRunDetail() {
    if (!effectiveRunId) return null;
    const detail = await api.agentRun(effectiveRunId);
    setEvents(detail.events ?? []);
    if (detail.steps?.length) {
      setSteps(detail.steps);
      const targetStep =
        detail.steps.find((s) => s.status === "waiting_confirmation" || s.status === "failed") ||
        detail.steps[detail.steps.length - 1];
      if (targetStep) {
        setLoadedStepId(targetStep.step_id);
        setLoadedToolName(targetStep.tool_name);
        if (targetStep.entity_ref) setLoadedTarget(targetStep.entity_ref);
      }
    }
    if (typeof detail.steps_total === "number") setStepsTotal(detail.steps_total);
    if (typeof detail.steps_completed === "number") setStepsCompleted(detail.steps_completed);
    if (detail.verification && !verification) setVerification(detail.verification);
    if (detail.pending_confirmation && !activeConfirmation) setActiveConfirmation(detail.pending_confirmation);
    return detail;
  }

  async function toggleTimeline() {
    const next = !timelineOpen;
    setTimelineOpen(next);
    if (!next || !effectiveRunId || timelineLoading || (events.length > 0 && (!isMultiStep || steps.length > 0))) return;
    setTimelineLoading(true);
    try {
      await loadRunDetail();
    } catch {
      const res = await api.agentRunEvents(effectiveRunId).catch(() => ({ events: [] }));
      setEvents(res.events ?? []);
    } finally {
      setTimelineLoading(false);
    }
  }

  async function handleConfirm(decision: "approve" | "cancel") {
    if (!activeConfirmation || busy || disabled || state !== "pending") return;
    setBusy(true);
    setError("");
    try {
      const res = await api.confirmAgentRun(activeConfirmation.run_id, activeConfirmation.confirmation_id, decision);
      if (res.events?.length) setEvents((prev) => [...prev, ...res.events!]);
      if (decision === "approve") {
        if (res.verification) setVerification(res.verification);
        if (isWorkspace && path) {
          window.dispatchEvent(new CustomEvent("mindnook:workspace-changed", { detail: { path } }));
        }
        const nextStepsCompleted = Math.min(stepsCompleted + 1, stepsTotal);
        setStepsCompleted(nextStepsCompleted);
        if (res.status === "failed") {
          await loadRunDetail().catch(() => null);
          resolvedConfirmations.set(activeConfirmation.confirmation_id, { state: "failed", stepsCompleted: nextStepsCompleted });
          setState("failed");
          const failMsg = "下一步准备失败，可点击「重试此步」继续执行。";
          setError(failMsg);
          toast(failMsg, "error");
        } else if (res.next_confirmation) {
          resolvedConfirmations.set(activeConfirmation.confirmation_id, { state: "approved", verification: res.verification, stepsCompleted: nextStepsCompleted });
          setActiveConfirmation(res.next_confirmation);
          setLoadedStepId(res.next_confirmation.step_id);
          setLoadedToolName(res.next_confirmation.tool_name);
          setLoadedTarget("");
          setVerification(null);
          setState("pending");
          setReviseOpen(false);
          setExpanded(true);
          toast(`已完成「${titleText}」，请确认下一步`, "success");
        } else {
          resolvedConfirmations.set(activeConfirmation.confirmation_id, { state: "approved", verification: res.verification, stepsCompleted: nextStepsCompleted });
          setState("approved");
          setReviseOpen(false);
          toast(`已执行「${titleText}」并通过回读校验`, "success");
        }
      } else {
        resolvedConfirmations.set(activeConfirmation.confirmation_id, { state: "cancelled" });
        setState("cancelled");
        setReviseOpen(false);
        toast("已取消本次操作");
      }
    } catch (cause) {
      const msg = cause instanceof Error ? cause.message : "操作失败，请重试";
      setError(msg);
      toast(msg, "error");
      const detail = await loadRunDetail().catch(() => null);
      if (detail) {
        setState(deriveInitialState(detail.status, detail.confirmation_status, Boolean(detail.pending_confirmation)));
      }
    } finally {
      setBusy(false);
    }
  }

  async function handleRevise(payload: Omit<AgentRunReviseInput, "confirmation_id" | "step_id">) {
    if (!activeConfirmation || busy || disabled || state !== "pending") return;
    setBusy(true);
    setError("");
    try {
      const res = await api.reviseAgentRun(activeConfirmation.run_id, {
        confirmation_id: activeConfirmation.confirmation_id,
        step_id: activeConfirmation.step_id,
        ...payload,
      });
      if (res.events?.length) setEvents((prev) => [...prev, ...res.events!]);
      const updatedConfirmation = res.next_confirmation ?? res.confirmation ?? res.pending_confirmation;
      if (updatedConfirmation) {
        setActiveConfirmation(updatedConfirmation);
        setLoadedStepId(updatedConfirmation.step_id);
        setLoadedToolName(updatedConfirmation.tool_name);
        setReviseOpen(false);
        setExpanded(true);
        toast("已根据微调参数更新预览，请核对后确认。", "success");
      } else if (res.preview) {
        setActiveConfirmation({ ...activeConfirmation, preview: res.preview });
        setReviseOpen(false);
        setExpanded(true);
        toast("已刷新预览内容，请核对后确认。", "success");
      } else {
        toast("已提交微调请求，但服务端暂未返回新预览；可直接确认或稍后重试。");
      }
    } catch (cause) {
      if (cause instanceof ApiError && [404, 405, 501].includes(cause.status)) {
        const msg = "当前后端版本暂未开启参数微调接口，可直接确认执行或在对话中补充要求。";
        setError(msg);
        toast(msg);
      } else {
        const msg = cause instanceof Error ? cause.message : "微调提交失败，请稍后重试";
        setError(msg);
        toast(msg, "error");
      }
    } finally {
      setBusy(false);
    }
  }

  async function handleRetry() {
    if (!effectiveRunId || busy || disabled) return;
    setBusy(true);
    setError("");
    try {
      let stepId = activeConfirmation?.step_id || loadedStepId;
      if (!stepId) {
        const detail = await loadRunDetail();
        stepId = detail?.steps?.find((s) => s.status !== "completed")?.step_id ?? null;
      }
      if (!stepId) throw new Error("未找到可重试的步骤");
      const res = await api.retryAgentRun(effectiveRunId, stepId);
      if (res.events?.length) setEvents((prev) => [...prev, ...res.events!]);
      if (res.next_confirmation) {
        setActiveConfirmation(res.next_confirmation);
        setLoadedStepId(res.next_confirmation.step_id);
        setLoadedToolName(res.next_confirmation.tool_name);
        setState("pending");
        setExpanded(true);
        toast("已刷新确认信息，请确认继续执行", "success");
      }
    } catch (cause) {
      const msg = cause instanceof Error ? cause.message : "重试失败，请稍后再试";
      setError(msg);
      toast(msg, "error");
    } finally {
      setBusy(false);
    }
  }

  async function handleUndo() {
    const stepId = activeConfirmation?.step_id || loadedStepId;
    if (!effectiveRunId || !stepId || busy || disabled || state !== "approved" || !reversible) return;
    setBusy(true);
    setError("");
    try {
      const res = await api.undoAgentRun(effectiveRunId, stepId);
      if (res.events?.length) setEvents((prev) => [...prev, ...res.events!]);
      if (activeConfirmation?.confirmation_id) {
        resolvedConfirmations.set(activeConfirmation.confirmation_id, { state: "undone" });
      }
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
      className={`my-3 overflow-hidden rounded-[10px] border border-line bg-ground shadow-card ${
        state === "pending"
          ? "border-l-[3px] border-l-cinnabar"
          : state === "approved"
            ? "border-l-[3px] border-l-accent"
            : ""
      }`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-rule px-3.5 py-2.5">
        <div className="flex min-w-0 flex-wrap items-center gap-2">
          {isWorkspace ? (
            <FileDiff size={15} className={`shrink-0 ${state === "pending" ? "text-cinnabar" : "text-accent"}`} aria-hidden="true" />
          ) : (
            <Database size={15} className={`shrink-0 ${state === "pending" ? "text-cinnabar" : "text-accent"}`} aria-hidden="true" />
          )}
          <span className="truncate font-mono text-xs font-semibold text-text" title={titleText}>
            {titleText}
          </span>
          {isMultiStep && (
            <Badge tone="neutral">
              <span className="num">步骤 {activeStepNumber}/{stepsTotal}</span>
            </Badge>
          )}
          {state === "approved" && (
            <Badge tone="positive">
              <span className="inline-flex items-center gap-1">
                <ShieldCheck size={11} aria-hidden="true" />已写入 · 已验证
              </span>
            </Badge>
          )}
          {state === "undone" && <Badge tone="neutral">已撤销</Badge>}
          {state === "cancelled" && <Badge tone="neutral">已取消</Badge>}
          {state === "expired" && <Badge tone="warning">已过期</Badge>}
          {state === "failed" && <Badge tone="negative">执行失败</Badge>}
        </div>

        <div className="flex shrink-0 items-center gap-1.5">
          {state === "pending" && (
            <span className="inline-flex items-center rounded-full bg-[var(--cinnabar-soft)] px-2.5 py-0.5 text-[11px] font-medium text-cinnabar">
              待确认 · 流中实时审批
            </span>
          )}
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

      {isMultiStep && (
        <div className="h-1 w-full bg-surface">
          <div
            className="h-full bg-accent transition-all duration-300"
            style={{ width: `${Math.round((stepsCompleted / Math.max(stepsTotal, 1)) * 100)}%` }}
          />
        </div>
      )}

      {hasPreviewBody && expanded && (
        <div className="mx-3.5 my-2.5 max-h-56 overflow-y-auto rounded-[8px] border border-rule bg-canvas py-2">
          {diff ? (
            <div className="font-mono text-[12px] leading-5">{renderDiffLines(diff)}</div>
          ) : (
            <div className="space-y-1.5 px-3.5 text-xs">
              {preview?.replaces_entire_outline && (
                <div className="flex items-center gap-1.5 rounded-control bg-cinnabar/10 px-2.5 py-1.5 text-cinnabar">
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
              {preview?.preview_excerpt && (
                <div className="space-y-1">
                  {(preview.title || preview.format) && (
                    <div className="flex items-center gap-2 font-medium text-text">
                      {preview.title && <span>{preview.title}</span>}
                      {preview.format && <span className="rounded bg-surface px-1.5 py-0.5 font-mono text-[10px] uppercase text-muted">{preview.format}</span>}
                    </div>
                  )}
                  <p className="whitespace-pre-wrap break-words text-muted">{preview.preview_excerpt}</p>
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {state === "pending" && activeConfirmation && reviseOpen && (
        <RunReviseForm
          preview={preview}
          busy={busy}
          disabled={disabled}
          onCancel={() => setReviseOpen(false)}
          onSubmit={handleRevise}
        />
      )}

      {timelineOpen && (
        <div className="space-y-2 border-b border-line bg-surface/30 px-3.5 py-2.5 text-xs">
          {timelineLoading ? (
            <span className="inline-flex items-center gap-1.5 text-muted">
              <Clock size={12} className="animate-spin" aria-hidden="true" /> 正在加载执行轨迹...
            </span>
          ) : (
            <>
              {steps.length > 1 && (
                <div className="flex flex-wrap gap-1.5 pb-1">
                  {steps.map((s) => (
                    <span
                      key={s.step_id}
                      className={`inline-flex items-center gap-1 rounded-control border px-2 py-0.5 text-[11px] ${
                        s.status === "completed"
                          ? "border-positive/30 bg-positive/10 text-positive"
                          : s.status === "waiting_confirmation"
                            ? "border-cinnabar/35 bg-cinnabar/10 text-cinnabar"
                            : "border-line bg-ground text-muted"
                      }`}
                    >
                      {s.seq}. {TOOL_LABELS[s.tool_name] || s.tool_name}
                    </span>
                  ))}
                </div>
              )}
              {events.length === 0 ? (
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
            </>
          )}
        </div>
      )}

      {error && (
        <p role="alert" className="border-b border-line bg-cinnabar/5 px-3.5 py-2 text-xs text-cinnabar">
          {error}
        </p>
      )}

      <div className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5 text-xs">
        {state === "pending" && activeConfirmation ? (
          <>
            <span className="text-muted">
              {reversible
                ? "确认后将原子写入并回读校验，支持一键撤销。"
                : "确认后将写入数据库并回读校验（该操作暂不支持自动撤销）。"}
            </span>
            <div className="flex flex-wrap items-center gap-2">
              <Button variant="secondary" className="!min-h-8 !px-3 text-xs" disabled={busy || disabled} onClick={() => setReviseOpen((v) => !v)}>
                <SlidersHorizontal size={12} aria-hidden="true" />
                {reviseOpen ? "收起微调" : "微调参数"}
              </Button>
              <Button variant="secondary" className="!min-h-8 !px-3 text-xs" disabled={busy || disabled} onClick={() => void handleConfirm("cancel")}>
                <X size={13} aria-hidden="true" />取消
              </Button>
              <Button className="!min-h-8 !bg-accent !px-3.5 text-xs !text-accent-ink hover:opacity-90" busy={busy} disabled={disabled} onClick={() => void handleConfirm("approve")}>
                <CheckCircle2 size={13} aria-hidden="true" />批准执行
              </Button>
            </div>
          </>
        ) : state === "approved" ? (
          <>
            <span className="text-muted">
              {isMultiStep ? `全部 ${stepsTotal} 步已执行并校验` : "已通过内容回读校验"}
              {verifiedHash ? `（${verifiedHash.slice(0, 8)}）` : ""}
              {!reversible ? " · 数据库写入不可撤销" : ""}。
            </span>
            <div className="flex flex-wrap items-center gap-2">
              {isWorkspace && downloadUrl && (
                <a
                  href={downloadUrl}
                  download
                  className="inline-flex min-h-8 items-center gap-1 rounded-control border border-control bg-ground px-3 text-xs font-medium text-text transition-colors hover:bg-surface"
                >
                  <Download size={13} aria-hidden="true" />下载文件
                </a>
              )}
              {!isMultiStep && reversible && (activeConfirmation?.step_id || loadedStepId) && (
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
            </div>
          </>
        ) : state === "expired" || state === "failed" ? (
          <>
            <span className="text-muted">
              {state === "expired" ? "确认已过期，可从断点重新发起确认。" : "当前步骤执行失败，可重试此步。"}
            </span>
            <Button
              variant="secondary"
              className="!min-h-8 !px-3 text-xs"
              busy={busy}
              disabled={disabled}
              onClick={() => void handleRetry()}
            >
              <RefreshCw size={13} aria-hidden="true" />重试此步
            </Button>
          </>
        ) : (
          <span className="text-muted">
            {state === "undone" ? "已恢复修改前的内容。" : "已取消，未改动任何内容。"}
          </span>
        )}
      </div>
    </div>
  );
}
