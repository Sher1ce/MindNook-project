import type { Course, Note, NoteCitation, NoteStatus, Subject } from "../api/types";

/**
 * 学习档案（笔记库）的纯逻辑：分层、筛选、引用跳转、错题数展示。
 * 后端列表只支持学科/课程/讲次/状态过滤，搜索在前端做（标题 + 摘要 + 要点）。
 */

export const noteStatusMeta: Record<NoteStatus, { label: string; tone: "warning" | "positive" }> = {
  draft: { label: "AI 草稿", tone: "warning" },
  confirmed: { label: "已定稿", tone: "positive" },
};

export type NoteStatusFilter = "" | NoteStatus | "ai_draft";

export interface NoteFilters { q: string; status: NoteStatusFilter }

export interface NoteLectureGroup { key: string; label: string; notes: Note[] }
export interface NoteCourseGroup { key: string; label: string; lectures: NoteLectureGroup[] }
export interface NoteSubjectGroup { key: string; label: string; courses: NoteCourseGroup[]; count: number }

function textOf(note: Note): string {
  const content = note.content_json;
  return [note.title, content?.summary, ...(content?.points ?? []), content?.why_it_matters ?? "", content?.how_to_use ?? ""]
    .filter(Boolean).join(" ").toLowerCase();
}

/** 搜索（标题+摘要+要点）与状态筛选；两者是「且」。 */
export function filterNotes(notes: Note[], filters: NoteFilters): Note[] {
  const keyword = filters.q.trim().toLowerCase();
  return notes.filter((note) => {
    if (filters.status === "ai_draft") {
      if (note.origin !== "ai_draft" || note.status !== "draft") return false;
    } else if (filters.status && note.status !== filters.status) {
      return false;
    }
    if (keyword && !textOf(note).includes(keyword)) return false;
    return true;
  });
}

/**
 * 学科 → 课程 → 讲次（笔记即一个讲次/章节一份）。
 * 课程名取课程表；讲次名用笔记标题（后端 title 就是章节名），没有课程时归「未归课程」。
 */
export function groupNotes(notes: Note[], subjects: Subject[], courses: Course[]): NoteSubjectGroup[] {
  const subjectNames = new Map(subjects.map((subject) => [subject.id, subject.name]));
  const courseNames = new Map(courses.map((course) => [course.id, course.title]));
  const subjectsMap = new Map<string, Map<string, Map<string, NoteLectureGroup>>>();

  for (const note of notes) {
    const subjectKey = note.subject_id || "none";
    const courseKey = note.course_id || "none";
    const lectureKey = note.lesson_id || `note:${note.id}`;
    if (!subjectsMap.has(subjectKey)) subjectsMap.set(subjectKey, new Map());
    const courseMap = subjectsMap.get(subjectKey)!;
    if (!courseMap.has(courseKey)) courseMap.set(courseKey, new Map());
    const lectureMap = courseMap.get(courseKey)!;
    const group = lectureMap.get(lectureKey) ?? { key: lectureKey, label: note.title, notes: [] };
    group.notes.push(note);
    lectureMap.set(lectureKey, group);
  }

  const groups: NoteSubjectGroup[] = [...subjectsMap.entries()].map(([subjectKey, courseMap]) => {
    const courseGroups: NoteCourseGroup[] = [...courseMap.entries()].map(([courseKey, lectureMap]) => ({
      key: courseKey,
      label: courseKey === "none" ? "未归课程" : courseNames.get(courseKey) ?? "未命名课程",
      lectures: [...lectureMap.values()].sort((left, right) => left.label.localeCompare(right.label, "zh-CN")),
    }));
    return {
      key: subjectKey,
      label: subjectKey === "none" ? "未分学科" : subjectNames.get(subjectKey) ?? "未命名学科",
      courses: courseGroups.sort((left, right) => (left.key === "none" ? 1 : 0) - (right.key === "none" ? 1 : 0) || left.label.localeCompare(right.label, "zh-CN")),
      count: courseGroups.reduce((sum, course) => sum + course.lectures.reduce((n, lecture) => n + lecture.notes.length, 0), 0),
    };
  });
  return groups.sort((left, right) => right.count - left.count || left.label.localeCompare(right.label, "zh-CN"));
}

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export interface CitationTarget { href: string; label: string; kind: "document" | "lesson" | "mistake" | "chunk" | "unknown" }

/**
 * 引用跳转：source 形如 `chunk:<id>` / `document:<id>` / `lesson:<id>` / `mistake:<id>`。
 * `chunk:` 没有可用的「片段→资料」接口，退到该笔记所属讲次（或学科资料库），不假装跳到具体资料。
 */
export function citationTarget(citation: NoteCitation, note: Pick<Note, "subject_id" | "course_id" | "lesson_id">): CitationTarget {
  const source = (citation.source ?? "").trim();
  const [prefix, ...rest] = source.split(":");
  const value = rest.join(":");
  if (prefix === "document" && value) return { href: `/library/document/${encodeURIComponent(value)}`, label: "资料", kind: "document" };
  if (prefix === "mistake" && value) return { href: "/practice?tab=review", label: "错题", kind: "mistake" };
  if (prefix === "lesson" && value) {
    return note.course_id
      ? { href: `/courses/${encodeURIComponent(note.course_id)}/lessons/${encodeURIComponent(value)}`, label: "讲次", kind: "lesson" }
      : { href: `/library?subject=${encodeURIComponent(note.subject_id)}`, label: "讲次", kind: "lesson" };
  }
  if (prefix === "chunk" && value) {
    // 片段引用：后端口径还没有 document_id，退回讲次 / 学科资料库，避免跳到不存在的路由。
    if (note.course_id && note.lesson_id) {
      return { href: `/courses/${encodeURIComponent(note.course_id)}/lessons/${encodeURIComponent(note.lesson_id)}`, label: "片段", kind: "chunk" };
    }
    return { href: `/library?subject=${encodeURIComponent(note.subject_id)}`, label: "片段", kind: "chunk" };
  }
  if (UUID.test(source)) return { href: `/library/document/${encodeURIComponent(source)}`, label: "资料", kind: "document" };
  return { href: `/library?subject=${encodeURIComponent(note.subject_id)}`, label: "来源", kind: "unknown" };
}

/** 行内「错题关联数」：引用里的错题条数；没有就显示「—」而不是 0。 */
export function mistakeLinkCount(note: Note): number {
  const citations = note.citations_json?.length ? note.citations_json : note.content_json?.citations ?? [];
  return citations.filter((citation) => (citation.source ?? "").startsWith("mistake:")).length;
}

/** 易错点里「你在这错过 N 次」的 N：命中则返回数字，用于加粗标注。 */
export function pitfallMissCount(text: string): number | null {
  const match = /错过\s*(\d+)\s*次/.exec(text ?? "");
  return match ? Number(match[1]) : null;
}

/** 相对时间：列表用「今天/昨天/N 天前」。 */
export function relativeDay(value: string | null | undefined): string {
  if (!value) return "—";
  const parsed = Date.parse(/Z$|[+-]\d{2}:\d{2}$/.test(value) ? value : `${value}Z`);
  if (!Number.isFinite(parsed)) return "—";
  const days = Math.floor((Date.now() - parsed) / 86_400_000);
  if (days <= 0) return "今天";
  if (days === 1) return "昨天";
  if (days < 30) return `${days} 天前`;
  return new Date(parsed).toLocaleDateString("zh-CN");
}

/** 详情页固定 8 段（决策 §25）：摘要 / 要点 / 为什么重要 / 怎么用 / 易错点 / 例题 / 自测 / 引用。 */
export const NOTE_SECTIONS = [
  "summary", "points", "why_it_matters", "how_to_use", "pitfalls", "example", "self_check", "citations",
] as const;
export type NoteSection = (typeof NOTE_SECTIONS)[number];
