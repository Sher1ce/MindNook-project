// API 客户端：home / onboarding / today-intent 域（R2 契约）。由 ../client（barrel）统一导出。
import { asRecord, json, numberValue, recordArray, request, stringList, textValue } from "./core";
import type {
  CourseDraftSuggestion,
  ExamPolicyState,
  HomeAutomationSummary,
} from "../types/automation";
import type {
  BaselineLevel,
  EnglishStage,
  HomeCourseCard,
  HomePayload,
  HomeProfileSummary,
  HomeQueryParams,
  HomeRecommendation,
  HomeSubjectItem,
  MasteryTransition,
  MineralTone,
  OnboardingGoalType,
  OnboardingProfileSnapshot,
  OnboardingState,
  OnboardingStatusResponse,
  OnboardingSubmitPayload,
  OnboardingSubmitResponse,
  TeachingPreference,
  TodayIntent,
  TodayIntentUpdate,
} from "../types/home";

const ONBOARDING_STATES = new Set<OnboardingState>(["pending", "completed", "skipped"]);
const MINERAL_TONES = new Set<MineralTone>(["accent", "jade", "amber", "cinnabar"]);
const COURSE_TONES: readonly ("accent" | "jade" | "amber")[] = ["accent", "jade", "amber"];

function normalizeOnboardingState(value: unknown, fallback: OnboardingState = "completed"): OnboardingState {
  if (typeof value === "string" && ONBOARDING_STATES.has(value as OnboardingState)) {
    return value as OnboardingState;
  }
  if (value === true) return "completed";
  if (value === false) return "pending";
  return fallback;
}

function normalizeTone(value: unknown, fallback: MineralTone = "accent"): MineralTone {
  return typeof value === "string" && MINERAL_TONES.has(value as MineralTone)
    ? (value as MineralTone)
    : fallback;
}

function normalizeProfileSnapshot(raw: unknown): OnboardingProfileSnapshot | null {
  const rec = asRecord(raw);
  if (!rec) return null;
  const subjects = recordArray(rec.subjects).map((item) => ({
    name: textValue(item.name) ?? "",
    code: textValue(item.code) ?? undefined,
    is_general: item.is_general === true,
    english_stage: (textValue(item.english_stage) as EnglishStage | null) ?? null,
  })).filter((item) => item.name);

  return {
    grade: textValue(rec.grade) ?? "",
    major: textValue(rec.major) ?? "",
    subjects,
    english_stage: (textValue(rec.english_stage) as EnglishStage | null) ?? null,
    goal_type: (textValue(rec.goal_type) as OnboardingGoalType | null) ?? "daily",
    goal_label: textValue(rec.goal_label) ?? null,
    target_date: textValue(rec.target_date) ?? null,
    baseline_level: (textValue(rec.baseline_level) as BaselineLevel | null) ?? "intermediate",
    daily_budget_minutes: numberValue(rec.daily_budget_minutes) ?? 30,
    teaching_preference: (textValue(rec.teaching_preference) as TeachingPreference | null) ?? "examples_first",
  };
}

function normalizeTodayIntent(raw: unknown): TodayIntent {
  const rec = asRecord(raw) ?? {};
  return {
    date: textValue(rec.date) ?? null,
    subject_id: textValue(rec.subject_id) ?? null,
    subject_name: textValue(rec.subject_name) ?? null,
    goal: textValue(rec.goal) ?? null,
    daily_budget_minutes: Math.max(5, Math.min(240, numberValue(rec.daily_budget_minutes) ?? 30)),
    mode: textValue(rec.mode) ?? null,
    ranking_mode: textValue(rec.ranking_mode) ?? null,
    updated_at: textValue(rec.updated_at) ?? null,
  };
}

function normalizeMasteryTransition(raw: unknown): MasteryTransition | null {
  const rec = asRecord(raw);
  if (!rec) return null;
  const fromLabel = textValue(rec.from_label ?? rec.from) ?? "";
  const toLabel = textValue(rec.to_label ?? rec.to) ?? "";
  if (!fromLabel || !toLabel) return null;
  const rawFromTone = textValue(rec.from_tone);
  const rawToTone = textValue(rec.to_tone);
  return {
    from_label: fromLabel,
    from_tone: rawFromTone === "cinnabar" || rawFromTone === "muted" ? rawFromTone : "amber",
    to_label: toLabel,
    to_tone: rawToTone === "accent" ? "accent" : "jade",
    source_note: textValue(rec.source_note ?? rec.source) ?? null,
  };
}

function normalizeRecommendation(raw: unknown): HomeRecommendation | null {
  const rec = asRecord(raw);
  if (!rec) return null;
  const title = textValue(rec.title) ?? "";
  if (!title) return null;
  const rawTransition = normalizeMasteryTransition(rec.mastery_transition)
    ?? (textValue(rec.mastery_from) && textValue(rec.mastery_to)
      ? {
          from_label: textValue(rec.mastery_from) ?? "能跟做",
          from_tone: "amber" as const,
          to_label: textValue(rec.mastery_to) ?? "能独立做",
          to_tone: "jade" as const,
          source_note: textValue(rec.source_label) ?? null,
        }
      : {
          from_label: "能跟做",
          from_tone: "amber" as const,
          to_label: "能独立做",
          to_tone: "jade" as const,
          source_note: textValue(rec.source_label) ?? "基于近期学习记录",
        });
  return {
    id: textValue(rec.id) ?? "primary",
    tag_label: textValue(rec.tag_label ?? rec.tag) ?? "今日首要",
    tag_tone: normalizeTone(rec.tag_tone ?? (rec.id === "review" ? "cinnabar" : undefined), "amber"),
    title,
    reason: textValue(rec.reason ?? rec.summary) ?? "结合你的近期学习记录与今日预算生成。",
    action_label: textValue(rec.action_label) ?? "开始针对性学习",
    action_href: textValue(rec.action_href ?? rec.action_route ?? rec.href) ?? "/courses",
    subject_id: textValue(rec.subject_id) ?? null,
    subject_name: textValue(rec.subject_name) ?? null,
    knowledge_point_name: textValue(rec.knowledge_point_name) ?? null,
    mastery_transition: rawTransition,
    ask_why_prompt: textValue(rec.ask_why_prompt ?? rec.chat_prompt) ?? `为什么今天优先建议我学「${title}」？`,
    alternative_index: Math.max(0, numberValue(rec.alternative_index) ?? 0),
    alternatives_total: Math.max(1, numberValue(rec.alternatives_total ?? rec.alternatives_count) ?? 1),
  };
}

function normalizeProfileSummary(raw: unknown, budgetMinutes: number): HomeProfileSummary {
  const rec = asRecord(raw) ?? {};
  const selfRec = asRecord(rec.self_reported) ?? {};
  const evRec = asRecord(rec.evidence) ?? {};
  return {
    self_reported: {
      goal_label: textValue(selfRec.goal_label) ?? "日常稳步巩固",
      target_date: textValue(selfRec.target_date) ?? null,
      days_left: numberValue(selfRec.days_left) ?? null,
      teaching_preference_label: textValue(selfRec.teaching_preference_label) ?? "先看例题再总结",
      daily_budget_minutes: numberValue(selfRec.daily_budget_minutes) ?? budgetMinutes,
      baseline_label: textValue(selfRec.baseline_label) ?? null,
    },
    evidence: {
      due_retest_count: Math.max(0, numberValue(evRec.due_retest_count) ?? 0),
      recent_promotion_count: Math.max(0, numberValue(evRec.recent_promotion_count) ?? 0),
      weak_points: stringList(evRec.weak_points) ?? [],
      recent_promotions: stringList(evRec.recent_promotions) ?? [],
    },
  };
}

function normalizeSubjects(raw: unknown): HomeSubjectItem[] {
  return recordArray(raw).flatMap((item, index) => {
    const id = textValue(item.id) ?? "";
    const name = textValue(item.name) ?? "";
    if (!id || !name) return [];
    const fallbackTone = COURSE_TONES[index % COURSE_TONES.length];
    return [{
      id,
      name,
      track_label: textValue(item.track_label ?? item.stage_label) ?? null,
      english_stage: (textValue(item.english_stage) as EnglishStage | null) ?? null,
      is_general: item.is_general === true,
      tone: normalizeTone(item.tone ?? item.color_tone, fallbackTone),
      course_count: Math.max(0, numberValue(item.course_count) ?? 0),
      due_count: Math.max(0, numberValue(item.due_count) ?? 0),
    } satisfies HomeSubjectItem];
  });
}

function normalizeCourses(raw: unknown): HomeCourseCard[] {
  return recordArray(raw).flatMap((item, index) => {
    const id = textValue(item.id) ?? "";
    const title = textValue(item.title) ?? "";
    if (!id || !title) return [];
    const total = Math.max(0, numberValue(item.total_lessons) ?? 0);
    const completed = Math.max(0, numberValue(item.completed_lessons) ?? 0);
    const rawPct = numberValue(item.progress_percent ?? item.percent);
    const progress = typeof rawPct === "number"
      ? Math.max(0, Math.min(100, Math.round(rawPct)))
      : total > 0
        ? Math.round((completed / total) * 100)
        : 0;
    const rawTone = textValue(item.tone ?? item.accent_tone);
    const tone: "accent" | "jade" | "amber" = rawTone === "accent" || rawTone === "jade" || rawTone === "amber"
      ? rawTone
      : COURSE_TONES[index % COURSE_TONES.length];
    return [{
      id,
      title,
      subject_id: textValue(item.subject_id) ?? null,
      subject_name: textValue(item.subject_name) ?? null,
      progress_percent: progress,
      completed_lessons: completed,
      total_lessons: total,
      next_lesson_title: textValue(item.next_lesson_title) ?? null,
      href: textValue(item.href) ?? `/courses/${encodeURIComponent(id)}`,
      tone,
    } satisfies HomeCourseCard];
  });
}

function defaultHeadline(): string {
  const hour = new Date().getHours();
  if (hour < 12) return "早安，今天学什么？";
  if (hour < 18) return "下午好，继续今天的节奏";
  return "晚上好，梳理一下今天的核心点";
}

function normalizeAutomation(raw: unknown): HomeAutomationSummary | null {
  const rec = asRecord(raw);
  if (!rec) return null;
  const rawDrafts = rec.course_drafts ?? rec.suggestions;
  const courseDrafts: CourseDraftSuggestion[] = recordArray(rawDrafts).flatMap((item) => {
    const kind = textValue(item.kind ?? item.type);
    if (kind && kind !== "chapter_course" && kind !== "course_draft") return [];
    const draftId = textValue(item.id ?? item.suggestion_id) ?? "";
    const title = textValue(item.title) ?? "";
    if (!draftId || !title) return [];
    return [{
      id: draftId,
      suggestion_id: textValue(item.suggestion_id) ?? draftId,
      title,
      subject_id: textValue(item.subject_id) ?? null,
      subject_name: textValue(item.subject_name) ?? null,
      document_id: textValue(item.document_id) ?? null,
      document_title: textValue(item.document_title) ?? null,
      course_id: textValue(item.course_id) ?? null,
      lesson_count: numberValue(item.lesson_count) ?? null,
      estimated_minutes: numberValue(item.estimated_minutes) ?? null,
      reason: textValue(item.reason) ?? null,
      action_href: textValue(item.action_href ?? item.route) ?? null,
      status: textValue(item.status) ?? "pending",
      created_at: textValue(item.created_at) ?? null,
    }];
  });
  const sprintRec = asRecord(rec.exam_sprint ?? rec.exam_policy ?? rec.policy);
  const examSprint: ExamPolicyState | null = sprintRec
    ? {
        subject_id: textValue(sprintRec.subject_id) ?? "",
        subject_name: textValue(sprintRec.subject_name) ?? null,
        days_left: numberValue(sprintRec.days_left) ?? null,
        sprint_active: sprintRec.sprint_active === true
          || sprintRec.effective_mode === "exam"
          || sprintRec.can_restore_normal === true,
        policy_mode: textValue(sprintRec.policy_mode ?? sprintRec.mode) ?? null,
        ranking_mode: textValue(sprintRec.ranking_mode) ?? null,
        exam_date: textValue(sprintRec.exam_date) ?? null,
        message: textValue(sprintRec.message ?? sprintRec.reason_label) ?? null,
      }
    : null;
  const dueRetestCount = numberValue(rec.due_retest_count)
    ?? (Array.isArray(rec.due_retests) ? rec.due_retests.length : undefined);
  const pendingDraftCount = numberValue(rec.pending_auto_draft_count)
    ?? (Array.isArray(rec.draft_notes) ? rec.draft_notes.length : undefined);
  return {
    event_cursor: numberValue(rec.event_cursor) ?? undefined,
    due_retests: recordArray(rec.due_retests).flatMap(item =>
      typeof item.id === "string" ? [{ id: item.id, status: "scheduled" }] : []),
    course_drafts: courseDrafts,
    exam_sprint: examSprint,
    ...(typeof dueRetestCount === "number" ? { due_retest_count: Math.max(0, dueRetestCount) } : {}),
    ...(typeof pendingDraftCount === "number" ? { pending_auto_draft_count: Math.max(0, pendingDraftCount) } : {}),
  };
}

export function normalizeHomePayload(raw: unknown): HomePayload {
  const rec = asRecord(raw) ?? {};
  const todayIntent = normalizeTodayIntent(rec.today_intent);
  const automation = normalizeAutomation(rec.automation);
  const pendingDraftCount = numberValue(rec.pending_auto_draft_count) ?? automation?.pending_auto_draft_count;
  const greetingRec = asRecord(rec.greeting) ?? {};
  const displayName = textValue(greetingRec.display_name);
  const daysLeft = numberValue(greetingRec.days_left ?? greetingRec.days_to_exam) ?? null;
  const examTarget = textValue(greetingRec.exam_target);
  const computedCountdown = textValue(greetingRec.countdown_label)
    ?? (daysLeft !== null && daysLeft >= 0 ? `距${examTarget || "目标"} ${daysLeft} 天` : null);
  const headline = textValue(greetingRec.headline ?? rec.headline)
    ?? (displayName ? `${defaultHeadline().split("，")[0]}，${displayName}` : defaultHeadline());
  return {
    onboarding_status: normalizeOnboardingState(rec.onboarding_status ?? rec.status, "completed"),
    greeting: {
      headline,
      subtitle: textValue(greetingRec.subtitle) ?? null,
      countdown_label: computedCountdown,
      days_left: daysLeft,
    },
    today_intent: todayIntent,
    recommendation: normalizeRecommendation(rec.recommendation ?? rec.primary_recommendation),
    profile_summary: normalizeProfileSummary(rec.profile_summary, todayIntent.daily_budget_minutes),
    subjects: normalizeSubjects(rec.subjects),
    courses: normalizeCourses(rec.courses),
    tool_order: stringList(rec.tool_order) ?? [],
    ...(automation ? { automation } : {}),
    ...(typeof pendingDraftCount === "number" ? { pending_auto_draft_count: Math.max(0, pendingDraftCount) } : {}),
    degraded: rec.degraded === true,
  };
}

export const homeApi = {
  async getOnboardingStatus(): Promise<OnboardingStatusResponse> {
    const raw = asRecord(await request<unknown>("/onboarding/status")) ?? {};
    return {
      status: normalizeOnboardingState(raw.status ?? raw.onboarding_status ?? raw.completed, "pending"),
      completed_at: textValue(raw.completed_at) ?? null,
      skipped_at: textValue(raw.skipped_at) ?? null,
      profile: normalizeProfileSnapshot(raw.profile),
    };
  },

  async submitOnboarding(payload: OnboardingSubmitPayload): Promise<OnboardingSubmitResponse> {
    const raw = asRecord(await request<unknown>("/onboarding", json("POST", payload))) ?? {};
    return {
      status: normalizeOnboardingState(raw.status ?? raw.onboarding_status, payload.action === "skip" ? "skipped" : "completed"),
      profile: normalizeProfileSnapshot(raw.profile),
      created_subject_ids: stringList(raw.created_subject_ids) ?? [],
    };
  },

  async getTodayIntent(): Promise<TodayIntent> {
    const raw = await request<unknown>("/today-intent");
    return normalizeTodayIntent(raw);
  },

  async updateTodayIntent(payload: TodayIntentUpdate): Promise<TodayIntent> {
    const raw = await request<unknown>("/today-intent", json("PUT", payload));
    return normalizeTodayIntent(raw);
  },

  async getHome(params: HomeQueryParams = {}): Promise<HomePayload> {
    const query = new URLSearchParams();
    if (params.subject_id) query.set("subject_id", params.subject_id);
    if (typeof params.alternative_index === "number" && params.alternative_index >= 0) {
      query.set("alternative_index", String(params.alternative_index));
    }
    const qs = query.toString();
    const raw = await request<unknown>(qs ? `/home?${qs}` : "/home");
    return normalizeHomePayload(raw);
  },
};
