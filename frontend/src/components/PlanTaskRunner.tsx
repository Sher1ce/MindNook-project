import { useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertTriangle, ArrowRight, BookOpen, CheckCircle2, Clock, HelpCircle, Languages,
  Pencil, RefreshCw, RotateCcw, ShieldCheck,
} from "lucide-react";
import type { DailyPlanTask } from "../api/types";
import { Button } from "./Button";
import { useOptionalDailyPlan } from "../hooks/useDailyPlan";
import {
  isPlanTaskCompleted, planKindMetaOf, planLevelLabel, planMinutesText, planTaskHref,
  planTaskMinutes, planTaskPoint, planTaskStage,
} from "../utils/dailyPlan";
import { MasteryBadge } from "./MasteryStatusBadge";

/* ------------------------------------------------------------------ *
 * R7 计划执行器：一条任务的 跳转 / 完成 / 延期 / 重试。
 * 完成与延期都走共享 provider，成功后统一失效 normal 与 cram 缓存；
 * 完成失败只重试记账（同一幂等键），不重新提交作答。
 * ------------------------------------------------------------------ */

export function PlanTaskRunner({ task, compact = false }: { task: DailyPlanTask; compact?: boolean }) {
  const planCtx = useOptionalDailyPlan();
  const [busy, setBusy] = useState<"" | "complete" | "defer">("");
  const [lastError, setLastError] = useState("");
  const [failed, setFailed] = useState(false);

  const completed = isPlanTaskCompleted(task);
  const kind = planKindMetaOf(task.kind);
  const known = kind.action !== "";
  const minutes = planTaskMinutes(task);
  const stage = planTaskStage(task);
  const level = planLevelLabel(task.level);
  const href = planTaskHref(task);
  const point = planTaskPoint(task);
  const due = formatDueOrEmpty(task.due_at);
  const slotLabel = typeof task.slot === "number" && task.slot > 1 ? `第 ${task.slot} 轮` : null;
  const cycleLabel = typeof task.cycle === "number" && task.cycle > 1 ? `第 ${task.cycle} 轮复做` : null;

  async function complete() {
    if (!planCtx || busy) return;
    setBusy("complete");
    setLastError("");
    setFailed(false);
    const outcome = await planCtx.completeTask(task);
    setBusy("");
    if (!outcome.ok) {
      setFailed(true);
      setLastError(outcome.detail ?? "完成记账失败，请重试。");
    } else if (outcome.needsWork) {
      setLastError("已记录本次尝试，但复做尚未通过；订正后再次核验。");
    }
  }

  async function defer() {
    if (!planCtx || busy) return;
    setBusy("defer");
    setLastError("");
    setFailed(false);
    const outcome = await planCtx.deferTask(task);
    setBusy("");
    if (!outcome.ok) {
      setLastError(outcome.detail ?? "顺延失败，请重试。");
    }
  }

  return (
    <li className="min-w-0 rounded-row border border-line bg-ground p-3.5 sm:p-4">
      <div className="flex min-w-0 flex-wrap items-start gap-3">
        <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-surface text-accent" aria-hidden="true">
          <KindIcon kind={task.kind} />
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <span className="text-sm font-medium text-text">{kind.label}</span>
            {level && <span className="rounded-control bg-surface px-2 py-0.5 text-[13px] text-muted">任务档 {level}</span>}
            {slotLabel && <span className="rounded-control bg-surface px-2 py-0.5 text-[13px] text-muted">{slotLabel}</span>}
            {cycleLabel && <span className="rounded-control bg-surface px-2 py-0.5 text-[13px] text-muted">{cycleLabel}</span>}
            {stage ? (
              <span className="inline-flex items-center gap-1 text-[13px] text-muted">
                当前档位 <MasteryBadge status={stage} size="sm" />
              </span>
            ) : (
              <span className="text-[13px] text-warning">档位待校准</span>
            )}
            {completed && (
              <span className="inline-flex items-center gap-1 text-[13px] text-positive">
                <CheckCircle2 size={14} aria-hidden="true" />已完成
              </span>
            )}
            {due && (
              <span className="inline-flex items-center gap-1 text-[13px] text-muted">
                <Clock size={13} aria-hidden="true" />{due} 到期
              </span>
            )}
          </div>

          {!compact && (
            <p className="mt-2 break-words text-sm leading-6 text-text">
              <span className="mr-1 text-[13px] font-medium text-muted">理由：</span>
              {task.reason?.trim() || "后端未提供理由。"}
            </p>
          )}
          {!compact && (
            <p className="mt-1 break-words text-[13px] text-muted">
              知识点：<span className="break-all">{point}</span>
            </p>
          )}

          {!known && (
            <p role="alert" className="mt-2 flex items-start gap-1.5 rounded-row border border-line bg-surface px-2.5 py-2 text-[13px] leading-5 text-warning">
              <AlertTriangle size={15} className="mt-0.5 shrink-0" aria-hidden="true" />
              <span className="min-w-0 break-words">该任务类型（{task.kind}）暂不支持执行，请刷新计划或等待后端升级。</span>
            </p>
          )}
          {lastError && (
            <p role="alert" className="mt-2 flex items-start gap-1.5 text-[13px] leading-5 text-negative">
              <AlertTriangle size={15} className="mt-0.5 shrink-0" aria-hidden="true" />
              <span className="min-w-0 break-words">{lastError}</span>
            </p>
          )}
        </div>

        <div className="ml-auto flex shrink-0 flex-col items-end gap-1.5">
          <span className="num text-[13px] font-medium text-text">{planMinutesText(minutes)}</span>
          {completed ? null : (
            <span className="flex flex-wrap items-center justify-end gap-2">
              {href && known && (
                <Link
                  to={href}
                  className="inline-flex min-h-11 items-center gap-1 text-[13px] font-medium text-accent underline underline-offset-2"
                >
                  {kind.action}
                  <ArrowRight size={14} aria-hidden="true" />
                </Link>
              )}
              {planCtx && known && (
                <>
                  {failed && (
                    <Button variant="secondary" className="!h-9" busy={busy === "complete"} onClick={() => void complete()}>
                      重试记账
                    </Button>
                  )}
                  {!failed && (
                    <Button variant="secondary" className="!h-9" busy={busy === "complete"} onClick={() => void complete()}>
                      完成
                    </Button>
                  )}
                  {task.kind === "review" && (
                    <Button variant="ghost" className="!h-9" busy={busy === "defer"} onClick={() => void defer()}>
                      延期
                    </Button>
                  )}
                </>
              )}
            </span>
          )}
        </div>
      </div>
    </li>
  );
}

export function KindIcon({ kind }: { kind: DailyPlanTask["kind"] }) {
  switch (kind) {
    case "watch":
      return <BookOpen size={18} />;
    case "review":
      return <RotateCcw size={18} />;
    case "redo":
      return <RefreshCw size={18} />;
    case "retention":
      return <ShieldCheck size={18} />;
    case "word":
      return <Languages size={18} />;
    case "practice":
      return <Pencil size={18} />;
    default:
      return <HelpCircle size={18} />;
  }
}

function formatDueOrEmpty(value?: string | null): string {
  if (!value) return "";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "" : date.toLocaleString("zh-CN", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" });
}
