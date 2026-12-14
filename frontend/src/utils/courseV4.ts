import type {
  Course,
  CourseFocusConstraints,
  CourseGenerationSnapshot,
  CourseLesson,
  CoursePace,
  CourseSpec,
  CourseSpecDraft,
  CourseSpecDraftStatus,
  CourseSpecInput,
  GenerationCounts,
  GenerationError,
  GenerationStatus,
  LessonGeneration,
} from "../api/types";

type Raw = Record<string, unknown>;
const isRecord = (value: unknown): value is Raw => typeof value === "object" && value !== null && !Array.isArray(value);
const text = (value: unknown): string => (typeof value === "string" ? value : "");
const optionalText = (value: unknown): string | null => (typeof value === "string" && value.trim() ? value.trim() : null);
const finite = (value: unknown): number | null => {
  const number = typeof value === "number" ? value : typeof value === "string" && value.trim() ? Number(value) : Number.NaN;
  return Number.isFinite(number) ? number : null;
};

export const generationStatuses: readonly GenerationStatus[] = ["pending", "researching", "generating", "ready", "failed"];

export function isGenerationActive(status: GenerationStatus | null | undefined): boolean {
  return status === "pending" || status === "researching" || status === "generating";
}

export const generationStatusMeta: Record<GenerationStatus, { label: string; tone: "neutral" | "positive" | "negative" | "warning" }> = {
  pending: { label: "待生成", tone: "neutral" },
  researching: { label: "备课中", tone: "warning" },
  generating: { label: "生成中", tone: "warning" },
  ready: { label: "已就绪", tone: "positive" },
  failed: { label: "生成失败", tone: "negative" },
};

export function normalizeGenerationStatus(value: unknown): GenerationStatus {
  const key = typeof value === "string" ? value.trim().toLowerCase() : "";
  if (generationStatuses.includes(key as GenerationStatus)) return key as GenerationStatus;
  return "pending";
}

export function normalizeGenerationError(raw: unknown): GenerationError | null {
  if (!isRecord(raw)) return null;
  const message = optionalText(raw.message);
  const code = optionalText(raw.code) ?? "generation_error";
  if (!message && !optionalText(raw.code)) return null;
  return {
    code,
    message: message ?? "课时生成失败，请重试",
    retryable: raw.retryable !== false,
  };
}

export function normalizeLessonGeneration(raw: unknown): LessonGeneration | null {
  if (!isRecord(raw)) return null;
  const lessonId = text(raw.lesson_id) || text(raw.id);
  if (!lessonId) return null;
  const status = normalizeGenerationStatus(raw.status);
  const error = normalizeGenerationError(raw.error);
  return {
    lesson_id: lessonId,
    order_index: finite(raw.order_index) ?? 1,
    status,
    attempt: Math.max(0, Math.round(finite(raw.attempt) ?? 0)),
    error,
    notice: optionalText(raw.notice),
    retryable: typeof raw.retryable === "boolean" ? raw.retryable : status === "failed" && (error?.retryable ?? true),
  };
}

function normalizeFocusConstraints(raw: unknown): CourseFocusConstraints {
  if (!isRecord(raw)) return { tags: [], notes: "", chapter_ids: [] };
  const tags = Array.isArray(raw.tags)
    ? [...new Set(raw.tags.filter((item): item is string => typeof item === "string" && !!item.trim()).map((item) => item.trim()))]
    : [];
  const chapterIds = Array.isArray(raw.chapter_ids)
    ? [...new Set(raw.chapter_ids.filter((item): item is string => typeof item === "string" && !!item.trim()).map((item) => item.trim()))]
    : [];
  return {
    tags,
    notes: typeof raw.notes === "string" ? raw.notes.trim() : "",
    chapter_ids: chapterIds,
  };
}

export function normalizePace(value: unknown): CoursePace | null {
  return value === "quick" || value === "standard" || value === "deep" || value === "custom" || value === "adaptive" ? value : null;
}

export const presetLessonCounts = { quick: 4, standard: 6, deep: 8 };
export const customLessonRange = { min: 3, max: 24 };

function normalizeTargetLessons(value: unknown): number | null {
  const target = finite(value);
  const { min, max } = customLessonRange;
  return target === null ? null : Math.min(max, Math.max(min, Math.round(target)));
}

export function normalizeCourseSpec(raw: unknown): CourseSpec | null {
  if (!isRecord(raw)) return null;
  const targetLessons = normalizeTargetLessons(raw.target_lessons);
  const matchingPreset = (Object.keys(presetLessonCounts) as (keyof typeof presetLessonCounts)[])
    .find(preset => presetLessonCounts[preset] === targetLessons);
  const pace = normalizePace(raw.pace) ?? matchingPreset ?? (targetLessons === null ? "standard" : "custom");
  const durationHours = finite(raw.duration_hours);
  return {
    learner_level: optionalText(raw.learner_level) ?? "零基础",
    goal_type: optionalText(raw.goal_type) ?? "快速上手实操",
    teaching_style: optionalText(raw.teaching_style) ?? "实战带练",
    pace,
    target_lessons: pace === "adaptive" ? targetLessons
      : pace === "custom" ? (targetLessons ?? presetLessonCounts.standard) : presetLessonCounts[pace],
    duration_hours: durationHours !== null ? Math.min(40, Math.max(1, Math.round(durationHours))) : 8,
    focus_constraints: normalizeFocusConstraints(raw.focus_constraints),
  };
}

export function normalizeCourseSpecInput(raw: unknown): CourseSpecInput | null {
  if (!isRecord(raw)) return null;
  const pace = normalizePace(raw.pace);
  const durationHours = finite(raw.duration_hours);
  return {
    learner_level: optionalText(raw.learner_level),
    goal_type: optionalText(raw.goal_type),
    teaching_style: optionalText(raw.teaching_style),
    pace,
    ...(pace === "adaptive" ? {} : { target_lessons: normalizeTargetLessons(raw.target_lessons) }),
    duration_hours: durationHours !== null ? Math.min(40, Math.max(1, Math.round(durationHours))) : null,
    focus_constraints: normalizeFocusConstraints(raw.focus_constraints),
  };
}

export function normalizeGenerationSnapshot(raw: unknown): CourseGenerationSnapshot | null {
  if (!isRecord(raw)) return null;
  const courseId = text(raw.course_id);
  if (!courseId) return null;
  const lessons = (Array.isArray(raw.lessons) ? raw.lessons : [])
    .map((item) => normalizeLessonGeneration(item))
    .filter((item): item is LessonGeneration => item !== null)
    .sort((a, b) => a.order_index - b.order_index);
  const rawCounts = isRecord(raw.counts) ? raw.counts : {};
  const counts: GenerationCounts = {
    pending: finite(rawCounts.pending) ?? lessons.filter((item) => item.status === "pending").length,
    researching: finite(rawCounts.researching) ?? lessons.filter((item) => item.status === "researching").length,
    generating: finite(rawCounts.generating) ?? lessons.filter((item) => item.status === "generating").length,
    ready: finite(rawCounts.ready) ?? lessons.filter((item) => item.status === "ready").length,
    failed: finite(rawCounts.failed) ?? lessons.filter((item) => item.status === "failed").length,
  };
  return {
    course_id: courseId,
    engine_version: raw.engine_version === 4 ? 4 : 3,
    generation_version: Math.max(0, Math.round(finite(raw.generation_version) ?? 0)),
    counts,
    has_active: typeof raw.has_active === "boolean" ? raw.has_active : lessons.some((item) => isGenerationActive(item.status)),
    lessons,
  };
}

const DRAFT_STATUSES: readonly CourseSpecDraftStatus[] = ["pending", "creating", "created", "expired"];

export function normalizeCourseSpecDraft(raw: unknown): CourseSpecDraft | null {
  if (!isRecord(raw)) return null;
  const id = text(raw.id);
  if (!id) return null;
  const status = DRAFT_STATUSES.includes(raw.status as CourseSpecDraftStatus)
    ? (raw.status as CourseSpecDraftStatus)
    : "pending";
  return {
    id,
    version: Math.max(1, Math.round(finite(raw.version) ?? 1)),
    status,
    title: optionalText(raw.title),
    goal: optionalText(raw.goal),
    subject_id: optionalText(raw.subject_id),
    document_ids: Array.isArray(raw.document_ids)
      ? raw.document_ids.filter((item): item is string => typeof item === "string" && !!item.trim())
      : [],
    course_spec: normalizeCourseSpecInput(raw.course_spec),
    course_id: optionalText(raw.course_id),
  };
}

export function isV4Course(course: Course | null | undefined): boolean {
  return course?.engine_version === 4;
}

export function isLessonReadyForLearning(course: Course | null | undefined, lesson: CourseLesson | null | undefined): boolean {
  if (!lesson) return false;
  if (course?.engine_version === 4 || lesson.generation) {
    return lesson.generation?.status === "ready";
  }
  return true;
}

export function courseGenerationCounts(course: Course | null | undefined): GenerationCounts {
  const lessons = course?.lessons ?? [];
  return {
    pending: lessons.filter((item) => item.generation?.status === "pending").length,
    researching: lessons.filter((item) => item.generation?.status === "researching").length,
    generating: lessons.filter((item) => item.generation?.status === "generating").length,
    ready: lessons.filter((item) => item.generation?.status === "ready").length,
    failed: lessons.filter((item) => item.generation?.status === "failed").length,
  };
}
