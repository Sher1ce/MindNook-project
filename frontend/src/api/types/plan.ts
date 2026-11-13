// 共享类型：plan 域。统一由 ../types（barrel）对外导出，勿直接引用本文件。
import type { AttemptRef, SourceRef } from "./mistake";

/* ------------------------------------------------------------------ *
 * B2：每日任务理由链（GET /learning/plan）
 * 每条任务必须能解释为什么选它；预算与配对字段可能尚未就绪，全部可选。
 * ------------------------------------------------------------------ */

export type PlanTaskKind = "watch" | "practice" | "review" | "redo";

export interface DailyPlanTask {
  id: string;
  kind: PlanTaskKind;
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
}

interface DailyPlanDeferred {
  candidate_id?: string | null;
  reason_code?: string | null;
  required_minutes?: number | null;
  reason?: string | null;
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
}
