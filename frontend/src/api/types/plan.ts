// 共享类型：plan 域。统一由 ../types（barrel）对外导出，勿直接引用本文件。
import type { AttemptRef, SourceRef } from "./mistake";

/* ------------------------------------------------------------------ *
 * 每日任务理由链（GET /learning/plan，R7 后为唯一今日任务编排入口）。
 * v1（后端 R7_PLAN_ENABLED 关闭）只含 watch/practice/review/redo 与基础字段；
 * v2（开关开启）追加 retention/word、mode、action、slot/cycle、due_ids 等。
 * 所有新字段可选，前端对两种形状都要能渲染。
 * ------------------------------------------------------------------ */

export type PlanTaskKind = "watch" | "practice" | "review" | "redo" | "retention" | "word";

/** 精确执行定位：kind=review_item / retention_check / mistake / word / lesson。 */
export interface PlanAction {
  kind: "review_item" | "retention_check" | "mistake" | "word" | "lesson" | string;
  ref_id: string;
}

export interface DailyPlanTask {
  id: string;
  /** 未知 kind 原样保留（不隐式转 practice），UI 展示不可执行提示。 */
  kind: PlanTaskKind | (string & {});
  pair_id?: string | null;
  /** 一句话说明证据缺口 / 到期原因 / 为什么选这份材料这段。 */
  reason?: string | null;
  source?: SourceRef | null;
  target_point?: string | null;
  target_point_name?: string | null;
  point_name?: string | null;
  minutes?: number | null;
  course_id?: string | null;
  lesson_id?: string | null;
  block_id?: string | null;
  subject_id?: string | null;
  question_refs?: AttemptRef[] | null;
  /** basic / guided / variant / mixed。 */
  level?: string | null;
  due_at?: string | null;
  prerequisite_point_ids?: string[] | null;
  task_token?: string | null;
  status?: "pending" | "completed" | string;
  completed?: boolean;
  /** 知识点当前掌握档位（六档）。 */
  stage?: string | null;
  current_stage?: string | null;
  target_stage?: string | null;
  /** 后端标注的越档提示；字符串为具体原因，true 为通用提示。 */
  stage_warning?: string | boolean | null;
  over_stage?: boolean | null;
  stage_exceeded?: boolean | null;
  completed_minutes?: number | null;
  /* ---------------- R7 v2 追加（v1 响应中恒缺失） ---------------- */
  /** 任务令牌版本（1=旧键，2=新键）。 */
  token_version?: number | null;
  /** 对应 DueItem.id 列表（srs:<id> / retention:<id> / redo:<id>:<cycle>），合并任务可含多个。 */
  due_ids?: string[] | null;
  /** 精确执行定位；缺失时按 kind 与 refs 推断深链。 */
  action?: PlanAction | null;
  obligations?: Record<string, unknown>[] | null;
  /** 已完成动作回执（仅 v2 读取路径，complete 请求体亦使用）。 */
  action_refs?: AttemptRef[] | null;
  /** SRS 当日第几轮（1/2），v2 完成键的一部分。 */
  slot?: number | null;
  /** 错题复做轮次。 */
  cycle?: number | null;
  point_unmapped?: boolean | null;
}

export interface DailyPlanDeferred {
  candidate_id?: string | null;
  reason_code?: string | null;
  required_minutes?: number | null;
  reason?: string | null;
  subject_id?: string | null;
  course_id?: string | null;
  due_ids?: string[] | null;
}

export interface DailyPlan {
  day?: string | null;
  timezone?: string | null;
  minutes_budget?: number | null;
  total_minutes?: number | null;
  completed_minutes?: number | null;
  remaining_minutes?: number | null;
  tasks?: DailyPlanTask[];
  deferred?: DailyPlanDeferred[];
  /* ---------------- R7 v2 追加（v1 响应中恒缺失） ---------------- */
  /** normal | cram；v1 响应缺失时按 "normal" 处理。 */
  mode?: "normal" | "cram" | string | null;
  generated_at?: string | null;
  policy_version?: string | null;
  /** 全日未按预算裁剪的事实数 {srs,retention,mistake_redo}，不等于剩余任务数。 */
  due_counts?: { srs?: number | null; retention?: number | null; mistake_redo?: number | null } | null;
  /** 全用户当日 SRS 不同题配额 {limit,used,remaining,retries}。 */
  review_quota?: { limit?: number | null; used?: number | null; remaining?: number | null; retries?: number | null } | null;
  /** 还可排程分钟 = max(0, budget - total_minutes)，区别于 remaining_minutes。 */
  unallocated_minutes?: number | null;
  repair_summary?: Record<string, number> | null;
}

/** POST /learning/plan/complete 请求体（action_refs 在 v2 语义下为必填回执，v1 旧路径允许为空）。 */
export interface PlanTaskCompleteInput {
  task_id: string;
  task_token: string;
  idempotency_key: string;
  action_refs?: AttemptRef[];
}

export interface PlanTaskCompleteResult {
  task_id: string;
  completed_minutes: number;
  remaining_minutes: number;
  /** completed=已记账；needs_work=已尝试但复做未通过，不推进状态。 */
  outcome?: "completed" | "needs_work" | string;
  /** verified=动作回执已核验；legacy_unverified=旧路径记账。 */
  verification_state?: "verified" | "legacy_unverified" | string;
  saved_action_refs?: AttemptRef[] | null;
}
