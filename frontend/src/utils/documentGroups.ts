import type { Course, Document } from "../api/types";

/**
 * 资料库分组引擎（纯函数，便于断言）：
 * 学科 → 讲次 → 资料。讲次优先用后端章节（chapter_name 即「第 5 讲 网络编程」这类），
 * 没有章节时按标题里的 lesson-NN 兜底，再不济归入「未分讲次」。
 *
 * 注：Document 目前没有 course_id / lesson_id 字段（只有 subject_id + chapter_id），
 * 课程只能在行内按 course.source_document_ids 反查做「归属」标签；真正按课程分层需后端补映射。
 */

export type StatusFilter = "" | "ready" | "processing" | "failed";
export type DocumentSort = "recent" | "title" | "chunks";
export type AnomalyKind = "warning" | "unindexed" | "no-kp" | "duplicate" | "unconfirmed";

export const anomalyMeta: { key: AnomalyKind; label: string; hint: string }[] = [
  { key: "warning", label: "解析警告", hint: "该资料有解析质量警告（OCR 不确定、排版可疑等）" },
  { key: "unindexed", label: "未建索引", hint: "片段数为 0 或索引已过期，检索不到内容" },
  { key: "no-kp", label: "未关联知识点", hint: "没有任何知识点引用这份资料" },
  { key: "duplicate", label: "疑似重复", hint: "同科目标题主干相同（按标题近似判断，非内容比对）" },
  { key: "unconfirmed", label: "待确认归类", hint: "AI 归类置信度低，等你确认学科/章节" },
];

export const statusMeta: { key: StatusFilter; label: string }[] = [
  { key: "", label: "全部" },
  { key: "ready", label: "已就绪" },
  { key: "processing", label: "处理中" },
  { key: "failed", label: "解析失败" },
];

export const sortMeta: { key: DocumentSort; label: string }[] = [
  { key: "recent", label: "最近活动" },
  { key: "title", label: "名称" },
  { key: "chunks", label: "片段数" },
];

export interface DocumentContext {
  /** 被任一知识点引用的资料 id（来自 GET /knowledge-points 的 document_ids）。 */
  knowledgeDocIds: Set<string>;
  /** 标题主干重复的资料 id。 */
  duplicateDocIds: Set<string>;
  /** 资料 id → 课程标题（按 course.source_document_ids 反查）。 */
  courseByDoc: Map<string, string>;
}

export interface DocumentRow {
  doc: Document;
  anomalies: AnomalyKind[];
  /** 归属：课程标题（可能为空）+ 讲次名。 */
  course: string | null;
  lecture: string;
}

export interface LectureGroup {
  key: string;
  label: string;
  rows: DocumentRow[];
  latest: number;
  chunks: number;
}

export interface SubjectGroup {
  key: string;
  label: string;
  lectures: LectureGroup[];
  docCount: number;
  latest: number;
  chunks: number;
}

const LESSON_TITLE = /^\s*lesson[-_ ]?0*(\d+)/i;

function timeOf(value: string | null | undefined): number {
  const parsed = Date.parse(value ?? "");
  return Number.isFinite(parsed) ? parsed : 0;
}

/**
 * 讲次：优先章节 id，其次标题里的 lesson-NN。
 * 两者都没有的资料**各自成组**（key 带文档 id），不把无关资料硬折成「同一讲」。
 */
export function lectureOf(doc: Document): { key: string; label: string } {
  if (doc.chapter_id) return { key: `chapter:${doc.chapter_id}`, label: doc.chapter_name?.trim() || "未命名章节" };
  const match = LESSON_TITLE.exec(doc.title ?? "");
  if (match) return { key: `lesson:${match[1]}`, label: `lesson-${match[1]}` };
  return { key: `doc:${doc.id}`, label: "未分讲次" };
}

/** 标题主干：去括号后缀、去版本词与标点，用于「疑似重复」的近似判断。 */
export function titleStem(title: string): string {
  return (title ?? "")
    .replace(/[（(][^）)]*[）)]/g, "")
    .replace(/(完整版|最终版|整理版|纠错版|转写版|未命名笔记|副本|备份|copy|v\d+)/gi, "")
    .replace(/[\s\-_·:：,，.。、/\\|]+/g, "")
    .toLowerCase();
}

/** 同科目内标题主干相同且 ≥2 份 → 全部标记为疑似重复。 */
export function duplicateDocIds(docs: Document[]): Set<string> {
  const buckets = new Map<string, Document[]>();
  for (const doc of docs) {
    const stem = titleStem(doc.title);
    if (stem.length < 4) continue;
    const key = `${doc.subject_id ?? "none"}::${stem}`;
    const bucket = buckets.get(key);
    if (bucket) bucket.push(doc);
    else buckets.set(key, [doc]);
  }
  const result = new Set<string>();
  for (const bucket of buckets.values()) {
    if (bucket.length < 2) continue;
    for (const doc of bucket) result.add(doc.id);
  }
  return result;
}

/** 课程反查：一课可能由多份资料生成，多课共用同一份资料时保留最先出现的课程名。 */
export function courseByDocument(courses: Course[]): Map<string, string> {
  const map = new Map<string, string>();
  for (const course of courses) {
    for (const documentId of course.source_document_ids ?? []) {
      if (!map.has(documentId)) map.set(documentId, course.title);
    }
  }
  return map;
}

export function anomaliesOf(doc: Document, context: DocumentContext): AnomalyKind[] {
  const flags: AnomalyKind[] = [];
  if ((doc.warnings?.length ?? 0) > 0) flags.push("warning");
  if (doc.chunk_count === 0 || doc.stale === true) flags.push("unindexed");
  if (!context.knowledgeDocIds.has(doc.id)) flags.push("no-kp");
  if (context.duplicateDocIds.has(doc.id)) flags.push("duplicate");
  if (doc.needs_confirmation || doc.classification?.needs_confirmation) flags.push("unconfirmed");
  return flags;
}

export function toRow(doc: Document, context: DocumentContext): DocumentRow {
  return {
    doc,
    anomalies: anomaliesOf(doc, context),
    course: context.courseByDoc.get(doc.id) ?? null,
    lecture: lectureOf(doc).label,
  };
}

function sortRows(rows: DocumentRow[], sort: DocumentSort): DocumentRow[] {
  const list = [...rows];
  if (sort === "title") return list.sort((left, right) => left.doc.title.localeCompare(right.doc.title, "zh-CN"));
  if (sort === "chunks") return list.sort((left, right) => right.doc.chunk_count - left.doc.chunk_count);
  return list.sort((left, right) => timeOf(right.doc.created_at) - timeOf(left.doc.created_at));
}

/** 学科 → 讲次 → 行；讲次与学科内都按同一排序口径。 */
export function buildGroups(docs: Document[], context: DocumentContext, sort: DocumentSort = "recent"): SubjectGroup[] {
  const subjects = new Map<string, { label: string; lectures: Map<string, LectureGroup> }>();
  for (const doc of docs) {
    const subjectKey = doc.subject_id ?? "none";
    const subject = subjects.get(subjectKey)
      ?? { label: doc.subject_name?.trim() || "未分类资料", lectures: new Map<string, LectureGroup>() };
    subjects.set(subjectKey, subject);

    const lecture = lectureOf(doc);
    const group = subject.lectures.get(lecture.key)
      ?? { key: lecture.key, label: lecture.label, rows: [], latest: 0, chunks: 0 };
    subject.lectures.set(lecture.key, group);

    group.rows.push(toRow(doc, context));
    group.latest = Math.max(group.latest, timeOf(doc.created_at));
    group.chunks += doc.chunk_count;
  }

  const groups: SubjectGroup[] = [...subjects.entries()].map(([key, subject]) => {
    const lectures = [...subject.lectures.values()].map((lecture) => ({
      ...lecture,
      rows: sortRows(lecture.rows, sort),
    }));
    const docCount = lectures.reduce((sum, lecture) => sum + lecture.rows.length, 0);
    return {
      key,
      label: subject.label,
      lectures: sortRowsBy(lectures, sort),
      docCount,
      latest: lectures.reduce((max, lecture) => Math.max(max, lecture.latest), 0),
      chunks: lectures.reduce((sum, lecture) => sum + lecture.chunks, 0),
    };
  });
  return sort === "title"
    ? groups.sort((left, right) => left.label.localeCompare(right.label, "zh-CN"))
    : sort === "chunks"
      ? groups.sort((left, right) => right.chunks - left.chunks)
      : groups.sort((left, right) => right.latest - left.latest);
}

function sortRowsBy(lectures: LectureGroup[], sort: DocumentSort): LectureGroup[] {
  if (sort === "title") return [...lectures].sort((left, right) => left.label.localeCompare(right.label, "zh-CN"));
  if (sort === "chunks") return [...lectures].sort((left, right) => right.chunks - left.chunks);
  return [...lectures].sort((left, right) => right.latest - left.latest);
}

export interface DocumentFilters {
  status: StatusFilter;
  type: string;
  anomalies: AnomalyKind[];
}

/** 状态/类型是「且」，异常多选是「或」；搜索与标签仍走服务端。 */
export function filterRows(rows: DocumentRow[], filters: DocumentFilters): DocumentRow[] {
  return rows.filter((row) => {
    if (filters.status && row.doc.status !== filters.status) return false;
    if (filters.type && row.doc.source_type !== filters.type) return false;
    if (filters.anomalies.length && !filters.anomalies.some((kind) => row.anomalies.includes(kind))) return false;
    return true;
  });
}

/** 应用筛选到分组结构：被筛空的讲次与学科整组消失（空壳分组没有意义）。 */
export function filterGroups(groups: SubjectGroup[], filters: DocumentFilters): SubjectGroup[] {
  return groups
    .map((group) => {
      const lectures = group.lectures
        .map((lecture) => ({ ...lecture, rows: filterRows(lecture.rows, filters) }))
        .filter((lecture) => lecture.rows.length > 0);
      const docCount = lectures.reduce((sum, lecture) => sum + lecture.rows.length, 0);
      return { ...group, lectures, docCount, chunks: lectures.reduce((sum, lecture) => sum + lecture.chunks, 0) };
    })
    .filter((group) => group.lectures.length > 0);
}

/** 异常筛选按钮上的计数（基于全量行，不随筛选变化，避免按钮自己消失）。 */
export function anomalyCounts(rows: DocumentRow[]): Record<AnomalyKind, number> {
  const counts = { warning: 0, unindexed: 0, "no-kp": 0, duplicate: 0, unconfirmed: 0 } as Record<AnomalyKind, number>;
  for (const row of rows) for (const kind of row.anomalies) counts[kind] += 1;
  return counts;
}

/** 文档里实际出现过的类型（筛选下拉只列真实存在的类型）。 */
export function presentTypes(docs: Document[]): string[] {
  return [...new Set(docs.map((doc) => doc.source_type))].sort();
}

/** 默认展开「最近使用」的学科：最近一份资料所属学科。 */
export function recentSubjectKey(groups: SubjectGroup[]): string | null {
  if (!groups.length) return null;
  return [...groups].sort((left, right) => right.latest - left.latest)[0]?.key ?? null;
}
