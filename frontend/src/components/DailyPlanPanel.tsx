import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertTriangle, ArrowRight, BookOpen, CheckCircle2, ChevronDown, Clock, FileText,
  Pencil, RefreshCw, RotateCcw, Target,
} from "lucide-react";
import { api, ApiError } from "../api/client";
import type { DailyPlan, DailyPlanTask } from "../api/types";
import { Button } from "./Button";
import { MasteryBadge } from "./MasteryStatusBadge";
import { PlanTaskRunner } from "./PlanTaskRunner";
import { Skeleton } from "./Skeleton";
import { courseErrorMessage } from "../utils/courses";
import { formatLearningTime } from "../utils/learning";
import { useDailyPlan } from "../hooks/useDailyPlan";
import { r7PlanEnabled } from "../utils/r7";
import type { PlanMode } from "../utils/r7";
import {
  deferredReasonLabel, groupPlanTasks, isPlanTaskCompleted, pairIncomplete, pairLabel,
  planKindMetaOf, planLevelLabel, planMinutesText, planPendingMinutes, planSourceHref, planSourceText,
  planStageWarning, planTaskHref, planTaskMinutes, planTaskPoint, planTaskStage, sumPlanMinutes,
} from "../utils/dailyPlan";

/**
 * R7：统一计划面板。
 * - 开关关闭：完全沿用 B2 自取数据的旧实现（LegacyDailyPlanPanel），行为与现在一致。
 * - 开关开启：接收共享 useDailyPlan 状态（同页只发一次 plan 请求），normal / cram 可切换，
 *   完整 kind（retention / word / 未知不可执行）、due_counts 原始到期标注、剩余分钟
 *   （remaining_minutes 已扣完成，unallocated_minutes 表示还可排），任务行由 PlanTaskRunner 执行。
 */
export function DailyPlanPanel({ mode }: { mode?: PlanMode } = {}) {
  if (r7PlanEnabled) return <SharedPlanPanel mode={mode} />;
  return <LegacyDailyPlanPanel />;
}

/* ------------------------------ R7 共享状态分支 ------------------------------ */

function SharedPlanPanel({ mode }: { mode?: PlanMode }) {
  const { mode: currentMode, setMode, plan, loading, error, unavailable, refresh } = useDailyPlan();

  useEffect(() => {
    if (mode && mode !== currentMode) setMode(mode);
  }, [mode, currentMode, setMode]);

  if (unavailable) return null;

  if (loading) {
    return (
      <section aria-label="今日计划" aria-busy="true" className="b-card mb-6 p-5 sm:p-6">
        <div role="status" aria-label="正在加载今日计划"><Skeleton rows={2} rowClassName="h-24" /></div>
      </section>
    );
  }

  if (error) {
    return (
      <section aria-label="今日计划" className="b-card mb-6 p-5 sm:p-6">
        <div role="alert" className="flex flex-wrap items-center gap-3">
          <p className="min-w-0 break-words text-sm text-negative">今日计划加载失败，{error}</p>
          <Button variant="secondary" onClick={refresh}>重试</Button>
        </div>
      </section>
    );
  }

  if (!plan) return null;

  const tasks = plan.tasks ?? [];
  const deferred = plan.deferred ?? [];
  const groups = groupPlanTasks(tasks);
  const budget = typeof plan.minutes_budget === "number" && plan.minutes_budget > 0 ? plan.minutes_budget : null;
  const total = typeof plan.total_minutes === "number" && plan.total_minutes >= 0
    ? plan.total_minutes : sumPlanMinutes(tasks);
  const completed = typeof plan.completed_minutes === "number" && plan.completed_minutes >= 0
    ? plan.completed_minutes : sumPlanMinutes(tasks.filter(isPlanTaskCompleted));
  const pendingMinutes = Math.max(0, planPendingMinutes(plan));
  const remaining = typeof plan.remaining_minutes === "number" && plan.remaining_minutes >= 0
    ? plan.remaining_minutes : budget === null ? null : Math.max(0, budget - completed);
  const unallocated = typeof plan.unallocated_minutes === "number" && plan.unallocated_minutes >= 0
    ? plan.unallocated_minutes : null;
  const deferredMinutes = deferred.reduce((sum, item) => sum + (item.required_minutes ?? 0), 0);
  const over = budget !== null && total > budget;
  const pct = budget ? Math.min(100, Math.round((total / budget) * 100)) : 0;
  const day = plan.day?.trim();
  const dueCounts = plan.due_counts;

  return (
    <section aria-labelledby="daily-plan-title" className="b-card mb-6 overflow-hidden">
      <div className="flex flex-col gap-4 border-b border-line p-5 sm:p-6 lg:flex-row lg:items-start lg:justify-between">
        <div className="min-w-0">
          <div className="flex flex-wrap items-baseline gap-2">
            <h2 id="daily-plan-title" className="text-lg font-semibold text-text">
              {currentMode === "cram" ? "冲刺计划" : "今日计划"}
            </h2>
            {day && <span className="num text-[13px] text-muted">{day}</span>}
            <Button variant="ghost" className="!h-8 !px-2 text-[13px]" disabled={loading} onClick={refresh}>
              刷新
            </Button>
          </div>
          <p className="mt-1 max-w-2xl break-words text-[13px] leading-5 text-muted">
            每条任务都说明为什么学、用哪段资料、对应哪个知识点、预计多少分钟。
          </p>
          <div role="group" aria-label="计划模式" className="mt-3 flex flex-wrap gap-2">
            {(["normal", "cram"] as const).map((value) => (
              <Button
                key={value}
                variant={currentMode === value ? "primary" : "secondary"}
                aria-pressed={currentMode === value}
                onClick={() => setMode(value)}
              >
                {value === "normal" ? "今日计划" : "冲刺"}
              </Button>
            ))}
          </div>
          {dueCounts && (
            <p className="mt-3 inline-flex flex-wrap items-center gap-x-3 gap-y-1 rounded-row border border-line bg-surface px-3 py-2 text-[13px] text-muted">
              <span className="font-medium text-text">原始到期</span>
              <span className="num">SRS {dueCounts.srs ?? 0}</span>
              <span className="num">复测 {dueCounts.retention ?? 0}</span>
              <span className="num">复做 {dueCounts.mistake_redo ?? 0}</span>
              <span>（不按分钟预算裁剪的全量事实数，不等于剩余任务）</span>
            </p>
          )}
        </div>
        <div className="w-full min-w-0 lg:w-80 lg:shrink-0">
          <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
            <p className="num text-xl font-semibold text-text">
              {total}
              <span className="ml-1 text-[13px] font-normal text-muted">/ {budget ?? "—"} 分钟</span>
            </p>
            <p className="num text-[13px] text-muted">已完成 {completed} 分钟 · 待做 {pendingMinutes} 分钟</p>
          </div>
          <div
            role="progressbar"
            aria-label="今日计划分钟预算"
            aria-valuemin={0}
            aria-valuemax={budget ?? Math.max(total, 1)}
            aria-valuenow={Math.min(total, budget ?? total)}
            className="mt-2 h-2 w-full overflow-hidden rounded-control bg-line"
          >
            <div
              className="h-full rounded-control transition-[width] duration-300"
              style={{ width: `${pct}%`, backgroundColor: over ? "var(--warning)" : "var(--accent)" }}
            />
          </div>
          <p className={`mt-1 break-words text-[13px] leading-5 ${over ? "text-warning" : "text-muted"}`}>
            {over
              ? `超出每日预算 ${total - (budget ?? 0)} 分钟，请先顺延部分任务。`
              : budget !== null && unallocated !== null
                ? `今日剩余 ${remaining ?? 0} 分钟 · 还可排 ${unallocated} 分钟。`
                : budget !== null
                  ? `今日剩余 ${remaining ?? 0} 分钟。`
                  : "每日预算未设置，可在学习者档案中填写。"}
          </p>
        </div>
      </div>

      {over && (
        <div role="alert" className="flex items-start gap-2 border-b border-line bg-surface px-5 py-3 text-sm text-warning sm:px-6">
          <AlertTriangle size={17} className="mt-0.5 shrink-0" aria-hidden="true" />
          <p className="min-w-0 break-words">今日任务超过每日预算，建议顺延部分任务，避免一次排太满。</p>
        </div>
      )}

      <div className="space-y-3 p-5 sm:p-6">
        {!tasks.length ? (
          <p role="status" className="rounded-row border border-dashed border-line bg-surface p-4 text-sm text-muted">
            {deferred.length
              ? "今天没有可排入预算的任务；下面记录了顺延原因。"
              : currentMode === "cram"
                ? "冲刺模式下没有需要救急的任务，很棒。"
                : "今天没有可排的任务，先录错题或继续课程即可。"}
          </p>
        ) : groups.map((group) => {
          const incomplete = pairIncomplete(group);
          return (
            <div key={group.key} className={group.pairId ? "min-w-0 border-l-2 border-line pl-3" : "min-w-0"}>
              {group.pairId && (
                <div className="mb-2 flex flex-wrap items-center justify-between gap-2 px-1">
                  <p className="text-[13px] font-medium text-muted">{pairLabel(group)}</p>
                  <p className="num text-[13px] text-muted">{sumPlanMinutes(group.tasks)} 分钟</p>
                </div>
              )}
              {incomplete && (
                <p role="alert" className="mb-2 flex items-start gap-1.5 rounded-row border border-line bg-surface px-2.5 py-2 text-[13px] leading-5 text-warning">
                  <AlertTriangle size={15} className="mt-0.5 shrink-0" aria-hidden="true" />
                  <span>配套任务缺少另一半，完成时可能无法成套记录。</span>
                </p>
              )}
              <ul className="space-y-2">
                {group.tasks.map((task) => <PlanTaskRunner key={task.id} task={task} />)}
              </ul>
            </div>
          );
        })}
      </div>

      {deferred.length > 0 && (
        <details className="border-t border-line px-5 py-4 sm:px-6">
          <summary className="flex min-h-11 cursor-pointer flex-wrap items-center gap-2 text-sm text-muted">
            <ChevronDown size={16} aria-hidden="true" />
            <span>因预算 / 来源 / 档位顺延 {deferred.length} 项</span>
            {deferredMinutes > 0 && <span className="num">（{deferredMinutes} 分钟未排入）</span>}
          </summary>
          <ul className="mt-2 space-y-1.5">
            {deferred.map((item, index) => (
              <li key={item.candidate_id ?? `deferred-${index}`} className="flex flex-wrap items-center gap-2 text-[13px] text-muted">
                <span className="rounded-control bg-surface px-2 py-0.5 text-text">{deferredReasonLabel(item.reason_code)}</span>
                {typeof item.required_minutes === "number" && <span className="num">需要 {item.required_minutes} 分钟</span>}
                {item.reason && <span className="min-w-0 break-words">{item.reason}</span>}
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}

/* ------------------------------ 旧实现（开关关闭时完全沿用） ------------------------------ */

function LegacyDailyPlanPanel() {
  const [plan, setPlan] = useState<DailyPlan | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [unavailable, setUnavailable] = useState(false);
  const [profileBudget, setProfileBudget] = useState<number | null>(null);
  const [revision, setRevision] = useState(0);
  const loadVersion = useRef(0);

  const load = useCallback(async () => {
    const version = ++loadVersion.current;
    setLoading(true);
    setError("");
    setUnavailable(false);
    try {
      const data = await api.learningPlan();
      if (version !== loadVersion.current) return;
      setPlan(data);
    } catch (cause) {
      if (version !== loadVersion.current) return;
      if (cause instanceof ApiError && cause.status === 404) {
        setUnavailable(true);
        setPlan(null);
      } else {
        setError(courseErrorMessage(cause, "今日计划加载失败，请稍后重试。"));
        setPlan(null);
      }
    } finally {
      if (version === loadVersion.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
    return () => { loadVersion.current += 1; };
  }, [load, revision]);

  useEffect(() => {
    if (!plan) return;
    if (typeof plan.minutes_budget === "number" && plan.minutes_budget > 0) return;
    let active = true;
    void api.getProfile().then((profile) => {
      if (active) setProfileBudget(profile.daily_minutes);
    }).catch(() => {
      // 档案不可用时只显示 Σminutes，不阻断计划。
    });
    return () => { active = false; };
  }, [plan]);

  if (unavailable) return null;

  if (loading) {
    return (
      <section aria-label="今日计划" aria-busy="true" className="b-card mb-6 p-5 sm:p-6">
        <div role="status" aria-label="正在加载今日计划"><Skeleton rows={2} rowClassName="h-24" /></div>
      </section>
    );
  }

  if (error) {
    return (
      <section aria-label="今日计划" className="b-card mb-6 p-5 sm:p-6">
        <div role="alert" className="flex flex-wrap items-center gap-3">
          <p className="min-w-0 break-words text-sm text-negative">今日计划加载失败，{error}</p>
          <Button variant="secondary" onClick={() => setRevision((value) => value + 1)}>重试</Button>
        </div>
      </section>
    );
  }

  if (!plan) return null;

  const tasks = plan.tasks ?? [];
  const deferred = plan.deferred ?? [];
  const groups = groupPlanTasks(tasks);
  const budget = typeof plan.minutes_budget === "number" && plan.minutes_budget > 0 ? plan.minutes_budget : profileBudget;
  const tasksTotal = sumPlanMinutes(tasks);
  const total = typeof plan.total_minutes === "number" && plan.total_minutes >= 0 ? plan.total_minutes : tasksTotal;
  const completedFromTasks = sumPlanMinutes(tasks.filter(isPlanTaskCompleted));
  const completed = typeof plan.completed_minutes === "number" && plan.completed_minutes >= 0 ? plan.completed_minutes : completedFromTasks;
  const pendingMinutes = Math.max(0, sumPlanMinutes(tasks.filter((task) => !isPlanTaskCompleted(task))));
  const deferredMinutes = deferred.reduce((sum, item) => sum + (item.required_minutes ?? 0), 0);
  const over = budget !== null && total > budget;
  const pct = budget ? Math.min(100, Math.round((total / budget) * 100)) : 0;
  const remaining = budget === null ? null : Math.max(0, budget - total);
  const day = plan.day?.trim();

  return (
    <section aria-labelledby="daily-plan-title" className="b-card mb-6 overflow-hidden">
      <div className="flex flex-col gap-4 border-b border-line p-5 sm:p-6 lg:flex-row lg:items-start lg:justify-between">
        <div className="min-w-0">
          <div className="flex flex-wrap items-baseline gap-2">
            <h2 id="daily-plan-title" className="text-lg font-semibold text-text">今日计划</h2>
            {day && <span className="num text-[13px] text-muted">{day}</span>}
            <Button variant="ghost" className="!h-8 !px-2 text-[13px]" disabled={loading} onClick={() => setRevision((value) => value + 1)}>
              刷新
            </Button>
          </div>
          <p className="mt-1 max-w-2xl break-words text-[13px] leading-5 text-muted">
            每条任务都说明为什么学、用哪段资料、对应哪个知识点、预计多少分钟。
          </p>
        </div>
        <div className="w-full min-w-0 lg:w-80 lg:shrink-0">
          <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
            <p className="num text-xl font-semibold text-text">
              {total}
              <span className="ml-1 text-[13px] font-normal text-muted">/ {budget ?? "—"} 分钟</span>
            </p>
            <p className="num text-[13px] text-muted">已完成 {completed} 分钟 · 待做 {pendingMinutes} 分钟</p>
          </div>
          <div
            role="progressbar"
            aria-label="今日计划分钟预算"
            aria-valuemin={0}
            aria-valuemax={budget ?? Math.max(total, 1)}
            aria-valuenow={Math.min(total, budget ?? total)}
            className="mt-2 h-2 w-full overflow-hidden rounded-control bg-line"
          >
            <div
              className="h-full rounded-control transition-[width] duration-300"
              style={{ width: `${pct}%`, backgroundColor: over ? "var(--warning)" : "var(--accent)" }}
            />
          </div>
          <p className={`mt-1 break-words text-[13px] leading-5 ${over ? "text-warning" : "text-muted"}`}>
            {over
              ? `超出每日预算 ${total - (budget ?? 0)} 分钟，请先顺延部分任务。`
              : budget !== null
                ? `预算内，还可排 ${remaining} 分钟。`
                : "每日预算未设置，可在学习者档案中填写。"}
          </p>
        </div>
      </div>

      {over && (
        <div role="alert" className="flex items-start gap-2 border-b border-line bg-surface px-5 py-3 text-sm text-warning sm:px-6">
          <AlertTriangle size={17} className="mt-0.5 shrink-0" aria-hidden="true" />
          <p className="min-w-0 break-words">今日任务超过每日预算，建议顺延部分任务，避免一次排太满。</p>
        </div>
      )}

      <div className="space-y-3 p-5 sm:p-6">
        {!tasks.length ? (
          <p role="status" className="rounded-row border border-dashed border-line bg-surface p-4 text-sm text-muted">
            {deferred.length
              ? "今天没有可排入预算的任务；下面记录了顺延原因。"
              : "今天没有可排的任务，先录错题或继续课程即可。"}
          </p>
        ) : groups.map((group) => {
          const incomplete = pairIncomplete(group);
          return (
            <div key={group.key} className={group.pairId ? "min-w-0 border-l-2 border-line pl-3" : "min-w-0"}>
              {group.pairId && (
                <div className="mb-2 flex flex-wrap items-center justify-between gap-2 px-1">
                  <p className="text-[13px] font-medium text-muted">{pairLabel(group)}</p>
                  <p className="num text-[13px] text-muted">{sumPlanMinutes(group.tasks)} 分钟</p>
                </div>
              )}
              {incomplete && (
                <p role="alert" className="mb-2 flex items-start gap-1.5 rounded-row border border-line bg-surface px-2.5 py-2 text-[13px] leading-5 text-warning">
                  <AlertTriangle size={15} className="mt-0.5 shrink-0" aria-hidden="true" />
                  <span>配套任务缺少另一半，完成时可能无法成套记录。</span>
                </p>
              )}
              <ul className="space-y-2">
                {group.tasks.map((task) => <PlanTaskRow key={task.id} task={task} />)}
              </ul>
            </div>
          );
        })}
      </div>

      {deferred.length > 0 && (
        <details className="border-t border-line px-5 py-4 sm:px-6">
          <summary className="flex min-h-11 cursor-pointer flex-wrap items-center gap-2 text-sm text-muted">
            <ChevronDown size={16} aria-hidden="true" />
            <span>因预算 / 来源 / 档位顺延 {deferred.length} 项</span>
            {deferredMinutes > 0 && <span className="num">（{deferredMinutes} 分钟未排入）</span>}
          </summary>
          <ul className="mt-2 space-y-1.5">
            {deferred.map((item, index) => (
              <li key={item.candidate_id ?? `deferred-${index}`} className="flex flex-wrap items-center gap-2 text-[13px] text-muted">
                <span className="rounded-control bg-surface px-2 py-0.5 text-text">{deferredReasonLabel(item.reason_code)}</span>
                {typeof item.required_minutes === "number" && <span className="num">需要 {item.required_minutes} 分钟</span>}
                {item.reason && <span className="min-w-0 break-words">{item.reason}</span>}
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}

function PlanTaskRow({ task }: { task: DailyPlanTask }) {
  const completed = isPlanTaskCompleted(task);
  const minutes = planTaskMinutes(task);
  const kind = planKindMetaOf(task.kind);
  const stage = planTaskStage(task);
  const warning = planStageWarning(task);
  const level = planLevelLabel(task.level);
  const href = planTaskHref(task);
  const point = planTaskPoint(task);
  const pointMissing = !task.target_point && !task.target_point_name && !task.point_name;
  const due = formatLearningTimeOrEmpty(task.due_at);
  const prerequisites = task.prerequisite_point_ids ?? [];
  const sourceMissing = !task.source;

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

          <p className="mt-2 break-words text-sm leading-6 text-text">
            <span className="mr-1 text-[13px] font-medium text-muted">理由：</span>
            {task.reason?.trim() || "后端未提供理由。"}
          </p>

          <div className="mt-2 flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1 text-[13px] text-muted">
            <span className="inline-flex min-w-0 items-center gap-1">
              <Target size={14} aria-hidden="true" />
              <span className="shrink-0">知识点：</span>
              <span className={`min-w-0 break-all ${pointMissing ? "text-warning" : ""}`}>{point}</span>
            </span>
            <span className="inline-flex min-w-0 items-center gap-1">
              <FileText size={14} aria-hidden="true" />
              <span className="shrink-0">来源：</span>
              <PlanSource task={task} />
            </span>
          </div>

          {prerequisites.length > 0 && (
            <p className="mt-1 break-words text-[13px] text-muted">
              前置：<span className="break-all">{prerequisites.join("、")}</span>
            </p>
          )}

          {warning && (
            <p role="alert" className="mt-2 flex items-start gap-1.5 rounded-row border border-line bg-surface px-2.5 py-2 text-[13px] leading-5 text-warning">
              <AlertTriangle size={15} className="mt-0.5 shrink-0" aria-hidden="true" />
              <span className="min-w-0 break-words">越档提示：{warning}</span>
            </p>
          )}

          {sourceMissing && (
            <p role="alert" className="mt-2 flex items-start gap-1.5 text-[13px] leading-5 text-warning">
              <AlertTriangle size={15} className="mt-0.5 shrink-0" aria-hidden="true" />
              <span>缺少可核验来源，暂时无法定位到资料页码。</span>
            </p>
          )}
        </div>

        <div className="ml-auto flex shrink-0 flex-col items-end gap-1.5">
          <span className="num text-[13px] font-medium text-text">{planMinutesText(minutes)}</span>
          {href && !completed && kind.action && (
            <Link
              to={href}
              className="inline-flex min-h-11 items-center gap-1 text-[13px] font-medium text-accent underline underline-offset-2"
            >
              {kind.action}
              <ArrowRight size={14} aria-hidden="true" />
            </Link>
          )}
        </div>
      </div>
    </li>
  );
}

function KindIcon({ kind }: { kind: DailyPlanTask["kind"] }) {
  if (kind === "watch") return <BookOpen size={18} />;
  if (kind === "review") return <RotateCcw size={18} />;
  if (kind === "redo") return <RefreshCw size={18} />;
  return <Pencil size={18} />;
}

function PlanSource({ task }: { task: DailyPlanTask }) {
  const text = planSourceText(task);
  const href = planSourceHref(task);
  if (!href) {
    return <span className={`min-w-0 break-words ${task.source ? "" : "text-warning"}`}>{text}</span>;
  }
  const external = /^https?:\/\//i.test(href) || href.startsWith("/api/");
  const className = "min-w-0 break-words text-accent underline underline-offset-2";
  return external
    ? <a className={className} href={href} target="_blank" rel="noreferrer">{text}</a>
    : <Link className={className} to={href}>{text}</Link>;
}

function formatLearningTimeOrEmpty(value?: string | null): string {
  if (!value) return "";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "" : formatLearningTime(value);
}
