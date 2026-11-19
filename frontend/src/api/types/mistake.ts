// 共享类型：mistake 域。统一由 ../types（barrel）对外导出，勿直接引用本文件。
/* ------------------------------------------------------------------ *
 * B2：错题三态（pending / corrected / redo_passed）
 * 接口由后端并行开发，状态字段一律按可选处理，缺字段时前端降级展示。
 * ------------------------------------------------------------------ */

export type MistakeStatus = "pending" | "corrected" | "redo_passed";
export type ErrorTag = "concept" | "formula" | "calculation" | "reading" | "method" | "other";

/** 资料定位：doc + chunk 或物理页；后端提供 url 时前端直接跳转。 */
export interface SourceRef {
  doc_id?: string | null;
  doc_title?: string | null;
  chunk_id?: string | null;
  /** 1 起物理页。 */
  page_no?: number | null;
  url?: string | null;
  label?: string | null;
}

/** 题源引用；kind=manual / quiz_attempt / review_history / learning_event。 */
export interface AttemptRef {
  kind?: string | null;
  id?: string | null;
  question_key?: string | null;
}

interface MistakeOriginSnapshot {
  stem?: string | null;
  /** 用户原始作答；手录错题时为 my_answer。 */
  answer?: string | null;
  reference_answer?: string | null;
  explanation?: string | null;
  graded?: boolean | null;
  correct?: boolean | null;
  independent?: boolean | null;
  source?: string | null;
  occurred_at?: string | null;
  attempt_key?: string | null;
}

export interface MistakeTransition {
  id?: string | null;
  from?: string | null;
  to?: string | null;
  at?: string | null;
  created_at?: string | null;
  cause?: string | null;
  error_tag?: ErrorTag | string | null;
  fix?: string | null;
  note?: string | null;
  rejection_reason?: string | null;
}

export interface MistakeState {
  id: string;
  item_key?: string;
  status?: MistakeStatus | string;
  question_id?: string | null;
  block_id?: string | null;
  question_key?: string | null;
  subject_id?: string | null;
  subject_name?: string | null;
  point_ids?: string[] | null;
  point_names?: string[] | null;
  stem?: string | null;
  cause?: string | null;
  error_tag?: ErrorTag | string | null;
  fix?: string | null;
  cycle?: number | null;
  version?: number | null;
  origin_ref?: AttemptRef | null;
  last_attempt_ref?: AttemptRef | null;
  last_wrong_ref?: AttemptRef | null;
  last_wrong_at?: string | null;
  source?: SourceRef | null;
  origin_snapshot?: MistakeOriginSnapshot | null;
  corrected_at?: string | null;
  redo_at?: string | null;
  redone_at?: string | null;
  calibration_reason?: string | null;
  transitions?: MistakeTransition[] | null;
  created_at?: string | null;
  updated_at?: string | null;
}

export interface MistakeStateList {
  items: MistakeState[];
  total: number;
}

export interface MistakeCorrectionInput {
  cause: string;
  fix: string;
  error_tag?: ErrorTag | null;
  version: number;
  idempotency_key: string;
}

export interface MistakeCorrectionResult {
  mistake: MistakeState;
  transition_id?: string | null;
}
