// 共享类型：notes 域（Q11 学习档案笔记）。统一由 ../types（barrel）对外导出。
export type NoteStatus = "draft" | "confirmed";
export type NoteOrigin = "manual" | "lesson_generate" | "ai_draft";

export interface NoteCitation {
  /** `chunk:<id>` / `document:<id>` / `lesson:<id>` / `mistake:<id>`，后端按白名单生成。 */
  source: string;
  /** 页码或片段定位，如「第 3 页」「片段 12」。 */
  locator: string;
}

export interface NotePublicContent {
  summary: string;
  points: string[];
  why_it_matters: string;
  how_to_use: string;
  pitfalls: string[];
  /** 答案在服务端保存，公开响应只给题干。 */
  example: { question: string };
  citations: NoteCitation[];
  /** 自测 3 题，公开响应只给题干。 */
  self_check: { q: string }[];
}

export interface Note {
  id: string;
  subject_id: string;
  course_id: string | null;
  lesson_id: string | null;
  chapter_key: string;
  title: string;
  content_json: NotePublicContent;
  status: NoteStatus;
  origin?: NoteOrigin | null;
  source_session_id?: string | null;
  source_session_title?: string | null;
  /** true = 生成降级（骨架笔记）。 */
  degraded: boolean;
  citations_json: NoteCitation[];
  version: number;
  created_at: string;
  updated_at: string;
}

export interface NotePage {
  items: Note[];
  total: number;
  limit: number;
  offset: number;
  pending_auto_draft_count?: number;
}

export interface NoteEditInput {
  version: number;
  title?: string;
  content_json: NotePublicContent;
}

export interface MergedChapterMeta {
  note_id: string;
  title: string;
  chapter_key: string;
  status: NoteStatus;
  version: number;
  updated_at: string;
  citations_count: number;
}

export interface SubjectMergeOut {
  subject_id: string;
  subject_name: string;
  title: string;
  chapter_count: number;
  chapters: MergedChapterMeta[];
  citations: NoteCitation[];
  markdown: string;
  warnings: string[];
}
