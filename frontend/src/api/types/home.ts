// 共享类型：home / onboarding / today-intent 域（R2 契约）。统一由 ../types（barrel）对外导出。
import type { HomeAutomationSummary } from "./automation";

export type OnboardingState = "pending" | "completed" | "skipped";

export type EnglishStage = "cet4" | "cet6" | "kaoyan" | "ielts" | "toefl";

export type OnboardingGoalType = "final_sprint" | "kaoyan" | "certificate" | "daily";

export type BaselineLevel = "beginner" | "intermediate" | "solid" | "advanced";

export type TeachingPreference = "examples_first" | "principles_first" | "guided";

export type MineralTone = "accent" | "jade" | "amber" | "cinnabar";

export interface OnboardingSubjectInput {
  name: string;
  code?: string;
  is_general?: boolean;
  english_stage?: EnglishStage | null;
}

export interface OnboardingProfileSnapshot {
  grade: string;
  major: string;
  subjects: OnboardingSubjectInput[];
  english_stage?: EnglishStage | null;
  goal_type: OnboardingGoalType;
  goal_label?: string | null;
  target_date?: string | null;
  baseline_level: BaselineLevel;
  daily_budget_minutes: number;
  teaching_preference: TeachingPreference;
}

export interface OnboardingStatusResponse {
  status: OnboardingState;
  completed_at?: string | null;
  skipped_at?: string | null;
  profile?: OnboardingProfileSnapshot | null;
}

export interface OnboardingSubmitPayload {
  action?: "complete" | "skip";
  grade?: string;
  major?: string;
  subjects?: OnboardingSubjectInput[];
  english_stage?: EnglishStage | null;
  goal_type?: OnboardingGoalType;
  goal_label?: string | null;
  target_date?: string | null;
  baseline_level?: BaselineLevel;
  daily_budget_minutes?: number;
  teaching_preference?: TeachingPreference;
}

export interface OnboardingSubmitResponse {
  status: OnboardingState;
  profile?: OnboardingProfileSnapshot | null;
  created_subject_ids?: string[];
}

export interface TodayIntent {
  date?: string | null;
  subject_id?: string | null;
  subject_name?: string | null;
  goal?: string | null;
  daily_budget_minutes: number;
  mode?: string | null;
  ranking_mode?: "normal" | "exam_sprint" | string | null;
  updated_at?: string | null;
}

export interface TodayIntentUpdate {
  subject_id?: string | null;
  goal?: string | null;
  daily_budget_minutes?: number;
  mode?: string | null;
  ranking_mode?: "normal" | "exam_sprint" | string | null;
}

export interface MasteryTransition {
  from_label: string;
  from_tone: "amber" | "cinnabar" | "muted";
  to_label: string;
  to_tone: "jade" | "accent";
  source_note?: string | null;
}

export interface HomeRecommendation {
  id: string;
  tag_label: string;
  tag_tone: MineralTone;
  title: string;
  reason: string;
  action_label: string;
  action_href: string;
  subject_id?: string | null;
  subject_name?: string | null;
  knowledge_point_name?: string | null;
  mastery_transition?: MasteryTransition | null;
  ask_why_prompt: string;
  alternative_index: number;
  alternatives_total: number;
}

export interface HomeProfileSelfReported {
  goal_label: string;
  target_date?: string | null;
  days_left?: number | null;
  teaching_preference_label: string;
  daily_budget_minutes: number;
  baseline_label?: string | null;
}

export interface HomeProfileEvidence {
  due_retest_count: number;
  recent_promotion_count: number;
  weak_points: string[];
  recent_promotions: string[];
}

export interface HomeProfileSummary {
  self_reported: HomeProfileSelfReported;
  evidence: HomeProfileEvidence;
}

export interface HomeSubjectItem {
  id: string;
  name: string;
  track_label?: string | null;
  english_stage?: EnglishStage | null;
  is_general?: boolean;
  tone: MineralTone;
  course_count: number;
  due_count: number;
}

export interface HomeCourseCard {
  id: string;
  title: string;
  subject_id?: string | null;
  subject_name?: string | null;
  progress_percent: number;
  completed_lessons: number;
  total_lessons: number;
  next_lesson_title?: string | null;
  href: string;
  tone: "accent" | "jade" | "amber";
}

export interface HomeGreeting {
  headline: string;
  subtitle?: string | null;
  countdown_label?: string | null;
  days_left?: number | null;
}

export interface HomeQueryParams {
  subject_id?: string | null;
  alternative_index?: number;
}

export interface HomePayload {
  onboarding_status: OnboardingState;
  greeting: HomeGreeting;
  today_intent: TodayIntent;
  recommendation: HomeRecommendation | null;
  profile_summary: HomeProfileSummary;
  subjects: HomeSubjectItem[];
  courses: HomeCourseCard[];
  tool_order: string[];
  automation?: HomeAutomationSummary | null;
  pending_auto_draft_count?: number;
  degraded?: boolean;
}
