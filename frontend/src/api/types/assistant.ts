// 共享类型：Q9 全局学习助手（首页 AI）。契约见 docs/design/q9-assistant-design.md。
export type AssistantSurface = "home" | "course" | "document" | "notes" | "review";

export interface AssistantAnchors {
  subject_id?: string | null;
  course_id?: string | null;
  lesson_id?: string | null;
  point_id?: string | null;
  doc_id?: string | null;
  note_id?: string | null;
  review_item_id?: string | null;
}

export type AssistantActionKind =
  | "open_review" | "open_document" | "open_note" | "practice" | "reteach" | "generate_note" | "open_course";

export interface AssistantAction {
  kind: AssistantActionKind | string;
  label: string;
  /** 只含服务端生成的实体引用（如 point_id / doc_id），无任意 URL。 */
  target: Record<string, string>;
}

export interface AssistantCitation { source: string; locator: string; document_id?: string | null }

export interface AssistantAnswer {
  answer_md: string;
  citations: AssistantCitation[];
  suggested_actions: AssistantAction[];
  used_tools: string[];
  degraded: boolean;
}

export interface AssistantHint {
  kind: string;
  title: string;
  detail: string;
  actions: AssistantAction[];
}

export interface AssistantHints { hints: AssistantHint[]; ledger: { used: number; limit: number } }

export interface AssistantSettings { ai_proactive_hints: boolean }
