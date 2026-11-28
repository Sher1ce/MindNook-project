import type { Course, Document, DocumentScope } from "../api/types";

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
  { key: "warning", label: "解析警告", hint: "存在可核对的解析异常，或需更新来源资料" },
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
  /** 资料 id → 课程标题（按 course.source_document_ids 反查，作为行内归属兜底）。 */
  courseByDoc: Map<string, string>;
  /** 后端 /documents/scopes 的归属结果（document_id → scope）；接口不可用时为空。 */
  scopes?: Map<string, DocumentScope>;
  /** 课程 id → 课程标题（分组标题用）。 */
  courseTitles?: Map<string, string>;
}

/** 低于这个置信度的课程归属不算数，宁可进「未归课程」也不猜错。 */
export const SCOPE_MIN_CONFIDENCE = 0.6;
const UNTRUSTED_REASONS = new Set(["ambiguous", "unidentified", "no_subject", "subject_mismatch"]);

/** 归属是否可信：有课程、置信度够、reason 不是"猜的"。 */
export function trustedScope(scope?: DocumentScope | null): scope is DocumentScope {
  if (!scope || !scope.course_id) return false;
  if (UNTRUSTED_REASONS.has(scope.reason)) return false;
  return typeof scope.confidence === "number" && scope.confidence >= SCOPE_MIN_CONFIDENCE;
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

export interface CourseGroup {
  /** 课程 id；未归属时是 "none"。 */
  key: string;
  label: string;
  /** 是否来自可信的 /documents/scopes 归属（决定是否显示课程组头）。 */
  trusted: boolean;
  lectures: LectureGroup[];
  docCount: number;
  latest: number;
  chunks: number;
}

export interface SubjectGroup {
  key: string;
  label: string;
  courses: CourseGroup[];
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
  if (doc.status !== "failed" && doc.status !== "processing" && doc.warnings?.length) flags.push("warning");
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

const CN_DIGITS: Record<string, number> = { 零: 0, 〇: 0, 一: 1, 二: 2, 两: 2, 三: 3, 四: 4, 五: 5, 六: 6, 七: 7, 八: 8, 九: 9 };

/** 「第N讲」里的 N（支持 5 / 五 / 十二）；「第N章」不算讲次。 */
function chineseNumber(value: string): number | null {
  const text = value.trim();
  if (!text) return null;
  if (/^\d+$/.test(text)) return Number(text);
  if (text === "十") return 10;
  if (text.includes("十")) {
    const [tens, ones] = text.split("十");
    const tensValue = tens ? CN_DIGITS[tens] ?? null : 1;
    const onesValue = ones ? CN_DIGITS[ones] ?? null : 0;
    if (tensValue === null || onesValue === null) return null;
    return tensValue * 10 + onesValue;
  }
  return CN_DIGITS[text] ?? null;
}

const CHAPTER_LESSON = /第\s*([0-9零〇一二三四五六七八九十两]+)\s*讲/;

/** 讲次排序号：章节「第N讲」或标题 lesson-NN；判不出排最后。 */
export function lectureOrder(label: string, titles: string[] = []): number {
  const fromLabel = CHAPTER_LESSON.exec(label);
  if (fromLabel) {
    const value = chineseNumber(fromLabel[1]);
    if (value !== null) return value;
  }
  for (const title of titles) {
    const match = LESSON_TITLE.exec(title ?? "");
    if (match) return Number(match[1]);
  }
  const fromTitle = CHAPTER_LESSON.exec(titles.join(" "));
  if (fromTitle) {
    const value = chineseNumber(fromTitle[1]);
    if (value !== null) return value;
  }
  return 999;
}

/** 一组资料对应的讲次名：章节名优先，其次标题里的 lesson-NN，最后「未分讲次」。 */
export function lessonLabelOf(docs: Document[]): string {
  const counts = new Map<string, number>();
  for (const doc of docs) {
    const name = doc.chapter_name?.trim();
    if (name) counts.set(name, (counts.get(name) ?? 0) + 1);
  }
  const best = [...counts.entries()].sort((a, b) => b[1] - a[1])[0]?.[0];
  if (best) return best;
  for (const doc of docs) {
    const match = LESSON_TITLE.exec(doc.title ?? "");
    if (match) return `lesson-${match[1]}`;
  }
  return "未分讲次";
}

interface LectureDraft extends LectureGroup { order: number }

/**
 * 组树：学科 → 课程 → 讲次 → 行。
 * 有可信的 /documents/scopes 归属时出课程层；接口不可用或全不可信时退化成「学科 → 讲次」两层。
 */
export function buildGroups(docs: Document[], context: DocumentContext, sort: DocumentSort = "recent"): SubjectGroup[] {
  const scopes = context.scopes;
  const anyScope = Boolean(scopes && scopes.size);
  const subjects = new Map<string, {
    label: string;
    courses: Map<string, { label: string; trusted: boolean; lectures: Map<string, LectureDraft> }>;
  }>();

  for (const doc of docs) {
    const subjectKey = doc.subject_id ?? "none";
    const subject = subjects.get(subjectKey)
      ?? { label: doc.subject_name?.trim() || "未分类资料", courses: new Map() };
    subjects.set(subjectKey, subject);

    const scope = anyScope ? scopes?.get(doc.id) : undefined;
    const trusted = Boolean(anyScope && trustedScope(scope));
    const courseKey = trusted ? (scope as DocumentScope).course_id as string : "none";
    const courseLabel = trusted
      ? context.courseTitles?.get(courseKey) ?? context.courseByDoc.get(doc.id) ?? "未命名课程"
      : "未归课程";
    const course = subject.courses.get(courseKey) ?? { label: courseLabel, trusted, lectures: new Map<string, LectureDraft>() };
    subject.courses.set(courseKey, course);

    // 讲次：可信的 lesson_id 直接成组；否则按章节 / lesson-NN 推断。
    const scopeLesson = trusted && (scope as DocumentScope).lesson_id && (scope as DocumentScope).confidence >= SCOPE_MIN_CONFIDENCE
      ? (scope as DocumentScope).lesson_id as string
      : null;
    const fallback = lectureOf(doc);
    const lectureKey = scopeLesson ? `lesson:${scopeLesson}` : fallback.key;
    const draft: LectureDraft = course.lectures.get(lectureKey)
      ?? { key: lectureKey, label: scopeLesson ? "" : fallback.label, rows: [] as DocumentRow[], latest: 0, chunks: 0, order: 999 };
    course.lectures.set(lectureKey, draft);

    draft.rows.push(toRow(doc, context));
    draft.latest = Math.max(draft.latest, timeOf(doc.created_at));
    draft.chunks += doc.chunk_count;
    if (!draft.label) draft.label = lessonLabelOf(draft.rows.map((row) => row.doc));
    draft.order = lectureOrder(draft.label, draft.rows.map((row) => row.doc.title));
  }

  const groups: SubjectGroup[] = [...subjects.entries()].map(([key, subject]) => {
    const courses: CourseGroup[] = [...subject.courses.entries()].map(([courseKey, course]) => {
      const lectures = [...course.lectures.values()].map((lecture) => ({
        key: lecture.key,
        label: lecture.label,
        order: lecture.order,
        rows: sortRows(lecture.rows, sort),
        latest: lecture.latest,
        chunks: lecture.chunks,
      }));
      return {
        key: courseKey,
        label: course.label,
        trusted: course.trusted,
        lectures: sortLectures(lectures, sort),
        docCount: lectures.reduce((sum, lecture) => sum + lecture.rows.length, 0),
        latest: lectures.reduce((max, lecture) => Math.max(max, lecture.latest), 0),
        chunks: lectures.reduce((sum, lecture) => sum + lecture.chunks, 0),
      };
    });
    return {
      key,
      label: subject.label,
      courses: sortCourses(courses),
      docCount: courses.reduce((sum, course) => sum + course.docCount, 0),
      latest: courses.reduce((max, course) => Math.max(max, course.latest), 0),
      chunks: courses.reduce((sum, course) => sum + course.chunks, 0),
    };
  });
  return sort === "title"
    ? groups.sort((left, right) => left.label.localeCompare(right.label, "zh-CN"))
    : sort === "chunks"
      ? groups.sort((left, right) => right.chunks - left.chunks)
      : groups.sort((left, right) => right.latest - left.latest);
}

/** 讲次排序：「第N讲」按序号升序，未分讲次沉底；同号再按当前排序口径。 */
function sortLectures(lectures: (LectureGroup & { order: number })[], sort: DocumentSort): LectureGroup[] {
  return [...lectures].sort((left, right) => {
    if (sort === "title") return left.label.localeCompare(right.label, "zh-CN");
    if (left.order !== right.order) return left.order - right.order;
    if (sort === "chunks") return right.chunks - left.chunks;
    return right.latest - left.latest;
  });
}

/** 课程排序：有名字的按名称，未归课程沉底。 */
function sortCourses(courses: CourseGroup[]): CourseGroup[] {
  return [...courses].sort((left, right) => {
    const leftNone = left.key === "none" ? 1 : 0;
    const rightNone = right.key === "none" ? 1 : 0;
    if (leftNone !== rightNone) return leftNone - rightNone;
    return left.label.localeCompare(right.label, "zh-CN");
  });
}

/** 是否存在可信课程层（决定列表要不要渲染课程组头）。 */
export function usesCourseGroups(groups: SubjectGroup[]): boolean {
  return groups.some((group) => group.courses.some((course) => course.trusted));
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

/** 应用筛选到分组结构：被筛空的讲次、课程与学科整组消失（空壳分组没有意义）。 */
export function filterGroups(groups: SubjectGroup[], filters: DocumentFilters): SubjectGroup[] {
  return groups
    .map((group) => {
      const courses: CourseGroup[] = group.courses
        .map((course) => {
          const lectures = course.lectures
            .map((lecture) => ({ ...lecture, rows: filterRows(lecture.rows, filters) }))
            .filter((lecture) => lecture.rows.length > 0);
          return {
            ...course,
            lectures,
            docCount: lectures.reduce((sum, lecture) => sum + lecture.rows.length, 0),
            chunks: lectures.reduce((sum, lecture) => sum + lecture.chunks, 0),
          };
        })
        .filter((course) => course.lectures.length > 0);
      return {
        ...group,
        courses,
        docCount: courses.reduce((sum, course) => sum + course.docCount, 0),
        chunks: courses.reduce((sum, course) => sum + course.chunks, 0),
      };
    })
    .filter((group) => group.courses.length > 0);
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
