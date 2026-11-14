// Domain: 教 (learning).
import { api, ApiError } from "../../api/client";
import type { Course, CourseLesson, LearningBlockSummary, LearningProgress, Subject } from "../../api/types";

export interface LearningSessionState {
  subject: Subject;
  course: Course | null;
  lesson: CourseLesson | null;
  blocks: LearningBlockSummary[];
  progress: LearningProgress;
  /** 学习接口不可用时，按课时兼容展示课程讲义。 */
  compatibility: boolean;
}

export type EmptyKind = "no-course" | "no-content";
export type TeachSource = "api" | "block" | "lesson";

interface CompatibleReady {
  kind: "ready";
  subject: Subject;
  session: LearningSessionState;
  initialBlockId: string;
}

interface CompatibleEmpty {
  kind: "no-course" | "no-content";
  subject: Subject;
  course: Course | null;
}

type CompatibleResult = CompatibleReady | CompatibleEmpty;

export function isUnavailable(cause: unknown): boolean {
  return cause instanceof ApiError && [404, 405, 501].includes(cause.status);
}

export function errorMessage(cause: unknown, fallback: string): string {
  return cause instanceof Error && cause.message ? cause.message : fallback;
}

export function stripLeadingH1(markdown: string): string {
  return markdown.replace(/^\s*#\s+[^\n]*\n+/, "").trimStart();
}

/** teach 生成内容常重复块标题；标题去掉数字与标点后相同则省略，避免一处标题出现三次。 */
export function stripDuplicateLectureHeading(markdown: string, blockTitle: string): string {
  const text = markdown.replace(/\r\n/g, "\n").trimStart();
  const lines = text.split("\n");
  const first = /^#{1,3}\s+(.+?)\s*#*\s*$/.exec(lines[0] ?? "");
  const normalize = (value: string) => value
    .replace(/^[\d一二三四五六七八九十]+[.、．:：)）\s]+/, "")
    .replace(/[\s:：、，,。.]+/g, "")
    .toLowerCase();
  if (first && normalize(first[1]) === normalize(blockTitle)) {
    lines.shift();
    while (lines[0]?.trim() === "") lines.shift();
    return lines.join("\n");
  }
  return text;
}

export function normalizeStartBlocks(raw: LearningBlockSummary[] | undefined): LearningBlockSummary[] {
  if (!Array.isArray(raw)) return [];
  return raw
    .filter((block) => block && typeof block.id === "string" && typeof block.title === "string")
    .map((block, index) => ({
      id: block.id,
      title: block.title.trim() || `第 ${index + 1} 块`,
      order_index: Number.isFinite(block.order_index) ? block.order_index : index,
      has_teaching: block.has_teaching !== false,
    }))
    .sort((left, right) => left.order_index - right.order_index);
}

export function normalizeProgress(progress: LearningProgress | undefined, blocks: number): LearningProgress {
  const total = Math.min(
    Math.max(0, Number.isFinite(progress?.total) ? Number(progress?.total) : blocks),
    blocks,
  );
  const done = Math.min(
    total,
    Math.max(0, Number.isFinite(progress?.done) ? Number(progress?.done) : 0),
  );
  return { done, total: total || blocks };
}

/** 新版 start 接口暂缺时，从既有课程数据组装可读的兼容学习入口。 */
export async function loadCompatibleSession(subjectId: string): Promise<CompatibleResult> {
  const [subjects, courses] = await Promise.all([api.listSubjects(), api.courses()]);
  const subject = subjects.find((item) => item.id === subjectId);
  if (!subject) throw new ApiError("学科不存在或已被删除，请返回学科档案。", 404);
  const subjectCourses = courses.filter((course) => course.subject_id === subjectId);
  const candidate = subjectCourses.find(
    (course) => (course.completed_lessons ?? 0) < (course.total_lessons ?? 0),
  ) ?? subjectCourses[0];
  if (!candidate) return { kind: "no-course", subject, course: null };

  const course = await api.course(candidate.id);
  const lessons = (course.lessons ?? [])
    .filter((lesson) => (lesson.content_md ?? "").trim())
    .sort((left, right) => left.order_index - right.order_index);
  if (!lessons.length) return { kind: "no-content", subject, course };

  const progress = course.progress && typeof course.progress === "object" ? course.progress : null;
  const nextLessonId = progress?.next_lesson?.id ?? course.next_lesson_id ?? null;
  const activeLesson = lessons.find((lesson) => lesson.id === nextLessonId)
    ?? lessons.find((lesson) => lesson.status !== "completed")
    ?? lessons[0];
  const blocks = lessons.map((lesson, index) => ({
    id: `lesson:${lesson.id}`,
    title: lesson.title,
    order_index: index,
    has_teaching: true,
  }));
  const done = Math.min(
    lessons.length,
    progress?.completed ?? course.completed_lessons ?? 0,
  );

  return {
    kind: "ready",
    subject,
    initialBlockId: `lesson:${activeLesson.id}`,
    session: {
      subject,
      course,
      lesson: activeLesson,
      blocks,
      progress: { done, total: lessons.length },
      compatibility: true,
    },
  };
}
