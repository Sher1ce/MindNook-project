import type { AttemptRef, DailyPlan, DailyPlanTask, PlanTaskCompleteInput, PlanTaskKind } from "../api/types";

export interface PlanTaskGroup {
  key: string;
  pairId: string | null;
  tasks: DailyPlanTask[];
}

export const planKindMeta: Record<PlanTaskKind, { label: string; action: string }> = {
  watch: { label: "看课", action: "去学习" },
  practice: { label: "练习", action: "去练习" },
  review: { label: "到期复习", action: "去复习" },
  redo: { label: "复做核验", action: "去复做" },
  retention: { label: "延迟复测", action: "去复测" },
  word: { label: "单词复习", action: "去背单词" },
};

/** 未知 kind 不给默认执行动作：展示不可执行提示，不隐式当 practice。 */
export function planKindMetaOf(kind: DailyPlanTask["kind"]): { label: string; action: string } {
  return planKindMeta[kind as PlanTaskKind] ?? { label: "未知任务", action: "" };
}

/** 保持服务端顺序；pair_id 相同且相邻的任务并成一组，watch/practice 成对展示。 */
export function groupPlanTasks(tasks: DailyPlanTask[]): PlanTaskGroup[] {
  const groups: PlanTaskGroup[] = [];
  const byPair = new Map<string, PlanTaskGroup>();
  for (const task of tasks) {
    const pairId = task.pair_id?.trim() || null;
    if (pairId) {
      const existing = byPair.get(pairId);
      if (existing) {
        existing.tasks.push(task);
        continue;
      }
      const group: PlanTaskGroup = { key: `pair-${pairId}`, pairId, tasks: [task] };
      byPair.set(pairId, group);
      groups.push(group);
    } else {
      groups.push({ key: task.id, pairId: null, tasks: [task] });
    }
  }
  return groups;
}

export function planTaskMinutes(task: DailyPlanTask): number {
  return typeof task.minutes === "number" && Number.isFinite(task.minutes) && task.minutes > 0
    ? Math.round(task.minutes)
    : 0;
}

export function sumPlanMinutes(tasks: DailyPlanTask[]): number {
  return tasks.reduce((sum, task) => sum + planTaskMinutes(task), 0);
}

export function isPlanTaskCompleted(task: DailyPlanTask): boolean {
  return task.status === "completed" || task.completed === true;
}

/** 知识点当前掌握档位（六档）；字段缺失或未知时返回 null，不猜测。 */
const masteryValues = ["没接触过", "见过", "能跟做", "能独立做", "熟练稳定", "能讲明白"] as const;
const legacyMastery: Record<string, (typeof masteryValues)[number]> = {
  未接触: "没接触过",
  初步理解: "见过",
  掌握中: "能跟做",
  基本掌握: "能独立做",
  熟练掌握: "熟练稳定",
};

export function planTaskStage(task: DailyPlanTask): string | null {
  const raw = task.current_stage?.trim() || task.stage?.trim();
  if (!raw) return null;
  if ((masteryValues as readonly string[]).includes(raw)) return raw;
  return legacyMastery[raw] ?? null;
}

export function planLevelLabel(level?: string | null): string | null {
  switch (level) {
    case "basic":
      return "基础";
    case "guided":
      return "跟做";
    case "variant":
      return "变式";
    case "mixed":
      return "混合";
    default:
      return level?.trim() || null;
  }
}

/** 只认后端标注的越档信号，不在前端用档位/难度自行推断。 */
export function planStageWarning(task: DailyPlanTask): string | null {
  if (typeof task.stage_warning === "string" && task.stage_warning.trim()) return task.stage_warning.trim();
  if (task.stage_warning === true || task.over_stage === true || task.stage_exceeded === true) {
    return "当前档位还不足以完成这一档任务，建议先补基础或降低任务档位。";
  }
  return null;
}

export function planTaskPoint(task: DailyPlanTask): string {
  return task.target_point_name?.trim() || task.point_name?.trim() || task.target_point?.trim() || "知识点待映射";
}

/** 从 due_ids 里取某个前缀的 id，如 "retention:check-1" → "check-1"。 */
export function planTaskDueId(task: DailyPlanTask, prefix: string): string | null {
  for (const dueId of task.due_ids ?? []) {
    const match = /^([^:]+):(.+)$/.exec(dueId);
    if (match && match[1] === prefix && match[2]) return match[2];
  }
  return null;
}

/** 第一条符合 kind 的动作回执 / 问题引用 id。 */
export function planTaskRefId(task: DailyPlanTask, kind: string): string | null {
  return task.question_refs?.find((ref) => ref.kind === kind && ref.id)?.id ?? null;
}

/**
 * R7 深链：定位到具体任务而非只落分区。
 * review / redo 分 tab=review 并带 item / mistake 参数；retention 落 tab=retest + event；
 * word 落到单词页；watch / practice 落到课程课时；未知 kind 不可执行返回 null。
 */
export function planTaskHref(task: DailyPlanTask): string | null {
  const base = "/practice";
  const planParam = `plan_task=${encodeURIComponent(task.id)}`;
  switch (task.kind) {
    case "review": {
      const item = planTaskRefId(task, "review_item");
      return `${base}?tab=review&${planParam}${item ? `&item=${encodeURIComponent(item)}` : ""}`;
    }
    case "redo": {
      const mistake = planTaskRefId(task, "mistake");
      const item = planTaskRefId(task, "review_item");
      const locate = mistake ? `&mistake=${encodeURIComponent(mistake)}`
        : item ? `&item=${encodeURIComponent(item)}` : "";
      return `${base}?tab=review&${planParam}${locate}`;
    }
    case "retention": {
      const event = planTaskDueId(task, "retention")
        ?? (task.action?.kind === "retention_check" ? task.action.ref_id : null);
      return `${base}?tab=retest&${planParam}${event ? `&event=${encodeURIComponent(event)}` : ""}`;
    }
    case "word": {
      const word = planTaskDueId(task, "word")
        ?? (task.action?.kind === "word" ? task.action.ref_id : null);
      return `/english?tab=words&${planParam}${word ? `&word=${encodeURIComponent(word)}` : ""}`;
    }
    case "watch":
    case "practice":
      if (task.course_id && task.lesson_id) {
        return `/courses/${encodeURIComponent(task.course_id)}/lessons/${encodeURIComponent(task.lesson_id)}`;
      }
      return null;
    default:
      return null;
  }
}

/**
 * 完成记账请求构造（纯函数，便于断言）。
 * idempotency_key 稳定包含任务身份与 slot / cycle：同一次完成重试复用同一 key，
 * 服务端幂等去重，不会重复扣分钟。
 */
export function planCompleteIdempotencyKey(task: DailyPlanTask): string {
  const slot = typeof task.slot === "number" ? task.slot : 0;
  const cycle = typeof task.cycle === "number" ? task.cycle : 0;
  const version = typeof task.token_version === "number" ? task.token_version : 1;
  return `plan:${task.id}:v${version}:s${slot}:c${cycle}`;
}

export function buildPlanCompleteRequest(task: DailyPlanTask, idempotencyKey?: string): PlanTaskCompleteInput {
  return {
    task_id: task.id,
    task_token: task.task_token ?? "",
    idempotency_key: idempotencyKey ?? planCompleteIdempotencyKey(task),
    action_refs: (task.action_refs ?? []).filter(
      (ref): ref is AttemptRef => !!ref && !!ref.kind && !!ref.id,
    ),
  };
}

/** 待做任务数（按任务条目计，不按分钟）。 */
export function planPendingCount(plan: DailyPlan | null | undefined): number {
  return (plan?.tasks ?? []).filter((task) => !isPlanTaskCompleted(task)).length;
}

/** 待做分钟：未完成任务的分钟和。 */
export function planPendingMinutes(plan: DailyPlan | null | undefined): number {
  return (plan?.tasks ?? []).filter((task) => !isPlanTaskCompleted(task))
    .reduce((sum, task) => sum + planTaskMinutes(task), 0);
}

export function planSourceText(task: DailyPlanTask): string {
  const source = task.source;
  if (!source) return "来源待补";
  const title = source.label?.trim() || source.doc_title?.trim()
    || (source.doc_id ? `资料 ${source.doc_id.slice(0, 8)}` : "");
  const parts: string[] = [];
  if (title) parts.push(title);
  if (typeof source.page_no === "number" && Number.isFinite(source.page_no)) parts.push(`第 ${source.page_no} 页`);
  if (source.chunk_id) parts.push(`片段 ${source.chunk_id.slice(0, 16)}`);
  return parts.length ? parts.join(" · ") : "来源待补";
}

export function planSourceHref(task: DailyPlanTask): string | null {
  const source = task.source;
  if (!source) return null;
  if (source.url) return source.url;
  if (source.doc_id) {
    const page = typeof source.page_no === "number" ? `#page=${source.page_no}` : "";
    return `/library?document=${encodeURIComponent(source.doc_id)}${page}`;
  }
  return null;
}

export function planMinutesText(minutes: number): string {
  return minutes > 0 ? `${minutes} 分钟` : "分钟待估";
}

export function deferredReasonLabel(code?: string | null): string {
  switch (code) {
    case "budget":
      return "预算不足";
    case "source_missing":
      return "缺少可核验来源";
    case "point_unmapped":
      return "知识点未映射";
    case "prerequisite":
      return "前置未满足";
    case "stage":
      return "档位不足";
    case "quota":
      return "每日配额";
    case "invalid_schedule":
      return "排期数据异常";
    case "source_changed":
      return "来源已变更";
    default:
      return code?.trim() || "原因待补";
  }
}

export function pairLabel(group: PlanTaskGroup): string {
  const watches = group.tasks.filter((task) => task.kind === "watch").length;
  const practices = group.tasks.filter((task) => task.kind === "practice").length;
  if (watches && practices) return "配套一组 · 看 + 练";
  if (watches) return "配套组 · 缺练习";
  if (practices) return "配套组 · 缺看课";
  return "配套任务";
}

export function pairIncomplete(group: PlanTaskGroup): boolean {
  if (!group.pairId) return false;
  const kinds = new Set(group.tasks.map((task) => task.kind));
  return !(kinds.has("watch") && kinds.has("practice"));
}
