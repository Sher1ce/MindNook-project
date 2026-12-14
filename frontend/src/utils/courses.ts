import type {
  Course, CourseExercise, CourseLessonState, CourseProgress, CourseStatus, CourseLesson, LessonStatus,
  CourseLectureBlock, Option, Question, QuestionType, Quiz,
} from "../api/types";
import {
  isLessonReadyForLearning,
  normalizeCourseSpec,
  normalizeLessonGeneration,
} from "./courseV4";

export * from "./courseV4";

type Raw = Record<string, unknown>;
const isRecord = (value: unknown): value is Raw => typeof value === "object" && value !== null && !Array.isArray(value);
const text = (value: unknown): string => (typeof value === "string" ? value : "");
const optionalText = (value: unknown): string | null => (typeof value === "string" && value.trim() ? value.trim() : null);
const finite = (value: unknown): number | null => {
  const number = typeof value === "number" ? value : typeof value === "string" && value.trim() ? Number(value) : Number.NaN;
  return Number.isFinite(number) ? number : null;
};
const clampPercent = (value: number): number => Math.min(100, Math.max(0, Math.round(value)));

export const lessonStatuses: LessonStatus[] = ["not_started", "in_progress", "completed", "needs_review"];
export const courseStatuses: CourseStatus[] = ["draft", "active", "completed"];

/** 后端 B 端并行开发中，状态可能是枚举、中文或历史别名，统一收敛到前端枚举。 */
export function normalizeLessonStatus(value: unknown): LessonStatus {
  const key = typeof value === "string" ? value.trim().toLowerCase().replace(/[\s-]+/g, "_") : "";
  if (lessonStatuses.includes(key as LessonStatus)) return key as LessonStatus;
  const alias: Record<string, LessonStatus> = {
    notstarted: "not_started", todo: "not_started", pending: "not_started", "未开始": "not_started",
    inprogress: "in_progress", active: "in_progress", started: "in_progress", "进行中": "in_progress",
    complete: "completed", done: "completed", finished: "completed", "已完成": "completed",
    needsreview: "needs_review", review: "needs_review", "需复习": "needs_review", "待复习": "needs_review",
  };
  return alias[key] ?? "not_started";
}

export function normalizeCourseStatus(value: unknown, total = 0, completed = 0): CourseStatus {
  const key = typeof value === "string" ? value.trim().toLowerCase().replace(/[\s-]+/g, "_") : "";
  if (courseStatuses.includes(key as CourseStatus)) return key as CourseStatus;
  const alias: Record<string, CourseStatus> = {
    new: "draft", generating: "draft", "草稿": "draft", "生成中": "draft",
    inprogress: "active", started: "active", ongoing: "active", "进行中": "active",
    complete: "completed", done: "completed", finished: "completed", "已完成": "completed",
  };
  if (alias[key]) return alias[key];
  if (total > 0 && completed >= total) return "completed";
  if (completed > 0) return "active";
  return "draft";
}

/** objectives 可能是字符串数组、JSON 字符串、换行/分号分隔文本或对象数组。 */
export function normalizeObjectives(value: unknown): string[] {
  if (Array.isArray(value)) {
    return value.flatMap((item) => {
      if (typeof item === "string") return item.trim() ? [item.trim()] : [];
      if (isRecord(item)) {
        const label = text(item.text) || text(item.title) || text(item.objective) || text(item.name);
        return label.trim() ? [label.trim()] : [];
      }
      return [];
    });
  }
  if (typeof value === "string") {
    const raw = value.trim();
    if (!raw) return [];
    if (raw.startsWith("[")) {
      try {
        const parsed: unknown = JSON.parse(raw);
        if (Array.isArray(parsed)) return normalizeObjectives(parsed);
      } catch {
        // 不是合法 JSON 时继续按文本切分。
      }
    }
    return raw
      .split(/\r?\n|[；;]/)
      .map((line) => line.replace(/^[-*•\d.、\s]+/, "").trim())
      .filter(Boolean);
  }
  return [];
}

function isLectureBlock(value: unknown): value is CourseLectureBlock {
  return isRecord(value) && typeof value.id === "string" && typeof value.title === "string"
    && typeof value.content_md === "string" && typeof value.order_index === "number" && typeof value.version === "number"
    && ["concept_explain", "worked_example", "pitfall_warning", "micro_check"].includes(text(value.block_kind));
}

export function normalizeLesson(raw: unknown, index = 0): CourseLesson | null {
  if (!isRecord(raw)) return null;
  const id = text(raw.id) || text(raw.lesson_id);
  if (!id) return null;
  const order = finite(raw.order_index) ?? finite(raw.ordinal) ?? index + 1;
  const title = optionalText(raw.title) ?? `第 ${order} 课`;
  return {
    id,
    stable_version: finite(raw.stable_version) ?? undefined,
    progress: normalizeProgress(raw.progress) as CourseProgress | null,
    course_id: optionalText(raw.course_id) ?? undefined,
    order_index: order,
    title,
    chapter: optionalText(raw.chapter),
    objectives: normalizeObjectives(raw.objectives),
    content_md: text(raw.content_md) || text(raw.content),
    ...(Array.isArray(raw.lecture_blocks) && raw.lecture_blocks.every(isLectureBlock)
      ? { lecture_blocks: raw.lecture_blocks } : {}),
    status: normalizeLessonStatus(raw.status),
    quiz_id: optionalText(raw.quiz_id),
    estimated_minutes: finite(raw.estimated_minutes),
    grounding_mode: optionalText(raw.grounding_mode) ?? undefined,
    grounding_notice: optionalText(raw.grounding_notice),
    exam_weight: optionalText(raw.exam_weight),
    question_types: Array.isArray(raw.question_types)
      ? raw.question_types.filter((item): item is string => typeof item === "string" && !!item)
      : undefined,
    attached_document_ids: Array.isArray(raw.attached_document_ids)
      ? raw.attached_document_ids.filter((item): item is string => typeof item === "string" && !!item)
      : undefined,
    generation: normalizeLessonGeneration(raw.generation),
    created_at: optionalText(raw.created_at),
  };
}

function normalizeProgress(value: unknown): number | CourseProgress | null {
  if (typeof value === "number" && Number.isFinite(value)) return value;
  if (!isRecord(value)) return null;
  const next = isRecord(value.next_lesson) ? value.next_lesson : null;
  const progress: CourseProgress = {
    stable_version: finite(value.stable_version) ?? undefined,
    course_id: optionalText(value.course_id) ?? undefined,
    status: value.status === undefined ? undefined : normalizeCourseStatus(value.status),
    in_progress: finite(value.in_progress) ?? undefined,
    not_started: finite(value.not_started) ?? undefined,
    needs_review: finite(value.needs_review) ?? undefined,
    next_lesson: next ? {
      id: text(next.id), title: text(next.title),
      order_index: finite(next.order_index) ?? undefined,
      status: normalizeLessonStatus(next.status),
    } : null,
    completed: finite(value.completed) ?? finite(value.completed_lessons) ?? undefined,
    total: finite(value.total) ?? finite(value.total_lessons) ?? finite(value.lesson_count) ?? undefined,
    percent: finite(value.percent) ?? finite(value.progress) ?? undefined,
    next_lesson_id: optionalText(value.next_lesson_id) ?? (next ? optionalText(next.id) : null),
    next_lesson_title: optionalText(value.next_lesson_title) ?? (next ? optionalText(next.title) : null),
  };
  return progress;
}

/** GET /courses 可能是数组，也可能包在 {items/courses/data/results} 中。 */
export function normalizeCourseList(value: unknown): Course[] {
  let list: unknown[] = [];
  if (Array.isArray(value)) list = value;
  else if (isRecord(value)) {
    for (const key of ["items", "courses", "data", "results"]) {
      if (Array.isArray(value[key])) {
        list = value[key] as unknown[];
        break;
      }
    }
  }
  return list.flatMap((item) => {
    const course = normalizeCourse(item);
    return course ? [course] : [];
  });
}

/** 详情接口可能返回课程本体，也可能返回 {course, lessons} 组合。 */
export function normalizeCourse(raw: unknown): Course | null {
  if (!isRecord(raw)) return null;
  const body = isRecord(raw.course) ? raw.course : raw;
  const source = isRecord(raw.course) && Array.isArray(raw.lessons) ? { ...body, lessons: raw.lessons } : body;
  const id = text(source.id) || text(source.course_id);
  if (!id) return null;

  const rawLessons = Array.isArray(source.lessons) ? source.lessons : [];
  const lessons = rawLessons
    .map((item, index) => normalizeLesson(item, index))
    .filter((item): item is CourseLesson => item !== null)
    .sort((a, b) => a.order_index - b.order_index);
  const total = Math.max(0, Math.round(finite(source.total_lessons) ?? finite(source.lesson_total) ?? finite(source.lesson_count) ?? lessons.length));
  const completed = Math.max(0, Math.round(finite(source.completed_lessons) ?? finite(source.completed_count) ?? lessons.filter((lesson) => lesson.status === "completed").length));
  const subject = isRecord(source.subject) ? source.subject : null;
  const meta = isRecord(source.bootstrap_meta) ? source.bootstrap_meta : null;

  return {
    id,
    title: optionalText(source.title) ?? "未命名课程",
    stable_version: finite(source.stable_version) ?? undefined,
    engine_version: source.engine_version === 4 ? 4 : source.engine_version === 3 ? 3 : undefined,
    generation_version: finite(source.generation_version) ?? undefined,
    course_spec: normalizeCourseSpec(source.course_spec),
    description: optionalText(source.description),
    subject_id: optionalText(source.subject_id) ?? (subject ? optionalText(subject.id) : null),
    subject_name: optionalText(source.subject_name) ?? (subject ? optionalText(subject.name) : null),
    goal: optionalText(source.goal),
    status: normalizeCourseStatus(source.status, total, completed),
    source_document_ids: Array.isArray(source.source_document_ids)
      ? source.source_document_ids.filter((item): item is string => typeof item === "string" && !!item)
      : [],
    total_lessons: total,
    completed_lessons: total > 0 ? Math.min(completed, total) : completed,
    progress: normalizeProgress(source.progress),
    percent: finite(source.percent) ?? finite(source.progress_percent),
    progress_percent: finite(source.progress_percent) ?? finite(source.percent),
    next_lesson_id: optionalText(source.next_lesson_id),
    grounding_mode: optionalText(source.grounding_mode) ?? undefined,
    grounding_notice: optionalText(source.grounding_notice),
    bootstrap_meta: meta ? {
      degraded: meta.degraded === true,
      partial_fallback: meta.partial_fallback === true,
      general_knowledge: meta.general_knowledge === true,
      scope_boundary: optionalText(meta.scope_boundary) ?? undefined,
      coverage_gaps: Array.isArray(meta.coverage_gaps)
        ? meta.coverage_gaps.filter((gap): gap is string => typeof gap === "string" && !!gap.trim())
        : [],
    } : undefined,
    lessons: Array.isArray(source.lessons) ? lessons : undefined,
    created_at: optionalText(source.created_at),
    updated_at: optionalText(source.updated_at),
  };
}

function normalizeOptions(value: unknown): Option[] {
  if (!Array.isArray(value)) return [];
  return value.flatMap((item, index) => {
    if (typeof item === "string") return item.trim() ? [{ key: String.fromCharCode(65 + index), text: item }] : [];
    if (!isRecord(item)) return [];
    const label = text(item.text) || text(item.label) || text(item.value);
    if (!label.trim()) return [];
    return [{ key: text(item.key) || String.fromCharCode(65 + index), text: label }];
  });
}

function normalizeQuestion(raw: unknown, index: number): Question | null {
  if (!isRecord(raw)) return null;
  const id = text(raw.id) || text(raw.question_id);
  if (!id) return null;
  const options = normalizeOptions(raw.options);
  const type = text(raw.type).trim().toLowerCase();
  const questionType: QuestionType = type === "single_choice" || type === "true_false" || type === "short_answer"
    ? type
    : options.length
      ? "single_choice"
      : "short_answer";
  return {
    id,
    ordinal: finite(raw.ordinal) ?? index + 1,
    type: questionType,
    stem: text(raw.stem) || text(raw.question) || `第 ${index + 1} 题`,
    options,
    source_document_id: text(raw.source_document_id),
    source_quote: text(raw.source_quote),
  };
}

/** 练习接口兼容 Quiz 本体、{quiz_id}、{quiz, questions} 三种返回。 */
export function normalizeExercise(value: unknown): CourseExercise | null {
  if (!isRecord(value)) return null;
  const nested = isRecord(value.quiz) ? value.quiz : null;
  const root = nested ?? value;
  const quizId = optionalText(value.quiz_id) ?? optionalText(root.id);
  const rawQuestions = Array.isArray(value.questions)
    ? value.questions
    : Array.isArray(root.questions)
      ? root.questions
      : [];
  const questions = rawQuestions
    .map((item, index) => normalizeQuestion(item, index))
    .filter((item): item is Question => item !== null);
  const quiz: Quiz | null = questions.length
    ? {
      id: quizId ?? "",
      title: optionalText(root.title) ?? "随堂练习",
      created_at: optionalText(root.created_at) ?? new Date().toISOString(),
      questions,
      last_attempt: isRecord(root.last_attempt) ? root.last_attempt as unknown as Quiz["last_attempt"] : null,
    }
    : null;
  return { quiz_id: quizId, quiz, questions };
}

/** start / complete 返回 {lesson, progress}；缺失时调用方回退到重新拉取课程。 */
export function normalizeLessonState(value: unknown): CourseLessonState {
  if (!isRecord(value)) return { lesson: null, progress: null };
  const progress = normalizeProgress(value.progress);
  return {
    lesson: normalizeLesson(value.lesson),
    stable_version: finite(value.stable_version) ?? undefined,
    progress: progress && typeof progress === "object" ? progress : null,
  };
}

export function courseLessonCount(course: Course): number {
  return course.lessons ? course.lessons.length : course.total_lessons;
}

export function courseCompletedCount(course: Course): number {
  if (course.lessons) return course.lessons.filter((lesson) => lesson.status === "completed").length;
  return Math.min(course.completed_lessons, courseLessonCount(course));
}

/** 详情页以课时状态为准；列表页优先使用后端进度字段，最后回退到完成数。 */
export function coursePercent(course: Course): number {
  const lessons = course.lessons;
  if (lessons && lessons.length) {
    return clampPercent((lessons.filter((lesson) => lesson.status === "completed").length / lessons.length) * 100);
  }
  if (typeof course.percent === "number") return clampPercent(course.percent);
  if (typeof course.progress_percent === "number") return clampPercent(course.progress_percent);
  if (typeof course.progress === "number") return clampPercent(course.progress <= 1 ? course.progress * 100 : course.progress);
  if (course.progress && typeof course.progress === "object") {
    const progress = course.progress;
    if (typeof progress.percent === "number") return clampPercent(progress.percent);
    if (typeof progress.completed === "number" && typeof progress.total === "number" && progress.total > 0) {
      return clampPercent((progress.completed / progress.total) * 100);
    }
  }
  const total = courseLessonCount(course);
  if (total > 0) return clampPercent((courseCompletedCount(course) / total) * 100);
  return 0;
}

export function nextCourseLesson(course: Course): CourseLesson | null {
  const lessons = (course.lessons ?? []).filter((lesson) => isLessonReadyForLearning(course, lesson));
  if (!lessons.length) return null;
  const progress = course.progress && typeof course.progress === "object" ? course.progress : null;
  const nextLessonId = course.next_lesson_id ?? progress?.next_lesson_id ?? progress?.next_lesson?.id;
  if (nextLessonId) {
    const preferred = lessons.find((lesson) => lesson.id === nextLessonId);
    if (preferred && preferred.status !== "completed") return preferred;
  }
  return lessons.find((lesson) => lesson.status === "in_progress")
    ?? lessons.find((lesson) => lesson.status === "needs_review")
    ?? lessons.find((lesson) => lesson.status !== "completed")
    ?? null;
}

export function courseNextLessonTitle(course: Course): string | null {
  if (course.progress && typeof course.progress === "object") {
    const title = course.progress.next_lesson_title ?? course.progress.next_lesson?.title;
    if (typeof title === "string" && title.trim()) return title.trim();
  }
  return nextCourseLesson(course)?.title ?? null;
}

export function courseGroundingLabel(course: Course): string | null {
  if (course.bootstrap_meta?.general_knowledge) return "通用知识";
  const mode = course.grounding_mode;
  if (mode === "outline_only") return "目录骨架";
  if (mode === "exam_reverse") return "真题反推";
  if (mode === "hybrid") return "教材 + 真题";
  return null;
}

export function courseActionLabel(course: Course): string {
  const total = courseLessonCount(course);
  const completed = courseCompletedCount(course);
  if (course.status === "completed" || (total > 0 && completed >= total)) return "回顾课程";
  const started = completed > 0
    || coursePercent(course) > 0
    || course.status === "active"
    || Boolean(course.lessons?.some((lesson) => lesson.status !== "not_started"));
  return started ? "继续学习" : "开始学习";
}

export function formatMinutes(minutes: number | null | undefined): string {
  if (typeof minutes !== "number" || !Number.isFinite(minutes) || minutes <= 0) return "";
  if (minutes >= 60) {
    const hours = Math.round((minutes / 60) * 10) / 10;
    return `${hours} 小时`;
  }
  return `${Math.round(minutes)} 分钟`;
}

export function formatCourseDate(value: string | null | undefined): string {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleDateString("zh-CN", { year: "numeric", month: "numeric", day: "numeric" });
}

/** 后端未就绪时 FastAPI 会返回 "Not Found"，换成中文兜底文案。 */
export function courseErrorMessage(cause: unknown, fallback = "服务暂时不可用，请稍后重试。"): string {
  const message = cause instanceof Error ? cause.message.trim() : "";
  if (!message || /^not found$/i.test(message) || /^请求失败（404）$/.test(message)) return fallback;
  return message;
}

export const lessonStatusMeta: Record<LessonStatus, { label: string; tone: "neutral" | "positive" | "negative" | "warning" }> = {
  not_started: { label: "未开始", tone: "neutral" },
  in_progress: { label: "进行中", tone: "warning" },
  completed: { label: "已完成", tone: "positive" },
  needs_review: { label: "需复习", tone: "negative" },
};

export const courseStatusMeta: Record<CourseStatus, { label: string; tone: "neutral" | "positive" | "negative" | "warning" }> = {
  draft: { label: "草稿", tone: "neutral" },
  active: { label: "进行中", tone: "warning" },
  completed: { label: "已完成", tone: "positive" },
};
