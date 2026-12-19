// Domain: 知 - 学习档案笔记（Q11）。只读公开契约：答案字段由服务端保留。
import { id, json, request } from "./core";
import type { Note, NoteEditInput, NotePage, NoteStatus, SubjectMergeOut } from "../types";

export async function listNotes(params: {
  subjectId?: string; courseId?: string; lessonId?: string; origin?: "ai_draft"; status?: NoteStatus; limit?: number; offset?: number;
} = {}): Promise<NotePage> {
  const query = new URLSearchParams();
  if (params.subjectId) query.set("subject_id", params.subjectId);
  if (params.courseId) query.set("course_id", params.courseId);
  if (params.lessonId) query.set("lesson_id", params.lessonId);
  if (params.origin) query.set("origin", params.origin);
  if (params.status) query.set("status", params.status);
  if (params.limit) query.set("limit", String(params.limit));
  if (params.offset) query.set("offset", String(params.offset));
  const suffix = query.toString();
  return request<NotePage>(`/notes${suffix ? `?${suffix}` : ""}`);
}

export const getNote = (key: string) => request<Note>(`/notes/${id(key)}`);

/** 生成笔记：lesson_id 或 point_ids 二选一（后端强制）。 */
export const generateNote = (body: { lesson_id?: string; point_ids?: string[] }) =>
  request<Note>("/notes/generate", json("POST", body));

/** 编辑：必须带当前 version；过期会 409。 */
export const editNote = (key: string, body: NoteEditInput) =>
  request<Note>(`/notes/${id(key)}`, json("PATCH", body));

export const confirmNote = (key: string) => request<Note>(`/notes/${id(key)}/confirm`, json("POST"));

export const deleteNote = (key: string) => request<{ deleted?: boolean }>(`/notes/${id(key)}`, { method: "DELETE" });

export const mergeSubjectNotes = (body: { subject_id: string; note_ids?: string[]; include_drafts?: boolean }) =>
  request<SubjectMergeOut>("/notes/merge-subject", json("POST", body));

export const notesApi = { listNotes, getNote, generateNote, editNote, confirmNote, deleteNote, mergeSubjectNotes };
