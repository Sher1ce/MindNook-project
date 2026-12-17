import { api } from "../../api/client";
import type { Course, HomeCourseCard, HomePayload, HomeRecommendation, HomeSubjectItem } from "../../api/types";
import { courseHeroItem } from "./ContinueLearningStrip";

const COURSE_TONES: readonly ("accent" | "jade" | "amber")[] = ["accent", "jade", "amber"];

function defaultHeadline(): string {
  const hour = new Date().getHours();
  if (hour < 12) return "早安，今天学什么？";
  if (hour < 18) return "下午好，继续今天的节奏";
  return "晚上好，梳理一下今天的核心点";
}

function toHomeCourseCard(course: Course, index: number): HomeCourseCard {
  const total = Math.max(0, course.total_lessons ?? 0);
  const completed = Math.max(0, course.completed_lessons ?? 0);
  const progress = typeof course.percent === "number"
    ? Math.max(0, Math.min(100, Math.round(course.percent)))
    : total > 0
      ? Math.round((completed / total) * 100)
      : 0;
  return {
    id: course.id,
    title: course.title,
    subject_id: course.subject_id,
    subject_name: course.subject_name,
    progress_percent: progress,
    completed_lessons: completed,
    total_lessons: total,
    next_lesson_title: course.next_lesson_id ? "继续下一讲" : null,
    href: course.next_lesson_id
      ? `/courses/${encodeURIComponent(course.id)}/lessons/${encodeURIComponent(course.next_lesson_id)}`
      : `/courses/${encodeURIComponent(course.id)}`,
    tone: COURSE_TONES[index % COURSE_TONES.length],
  };
}

/** 当 R2 后端 `/api/home` 尚未部署时，使用既有接口优雅降级拼装首页数据。 */
export async function buildFallbackHomePayload(
  subjectId: string | null,
  alternativeIndex: number,
): Promise<HomePayload> {
  const [subjectsRes, coursesRes, statsRes] = await Promise.allSettled([
    api.listSubjects(),
    api.courses(),
    api.stats(),
  ]);

  const rawSubjects = subjectsRes.status === "fulfilled" ? subjectsRes.value : [];
  const rawCourses = coursesRes.status === "fulfilled" ? coursesRes.value : [];
  const stats = statsRes.status === "fulfilled" ? statsRes.value : null;

  const subjects: HomeSubjectItem[] = rawSubjects.map((item, idx) => ({
    id: item.id,
    name: item.name,
    track_label: item.name.includes("英语") ? "CET-4" : null,
    english_stage: item.name.includes("英语") ? "cet4" : null,
    is_general: false,
    tone: COURSE_TONES[idx % COURSE_TONES.length],
    course_count: rawCourses.filter((c) => c.subject_id === item.id).length,
    due_count: 0,
  }));

  const filteredCourses = subjectId
    ? rawCourses.filter((course) => course.subject_id === subjectId)
    : rawCourses;
  const hero = courseHeroItem(filteredCourses.length ? filteredCourses : rawCourses);
  const dueCount = stats?.review_due ?? 0;
  const selectedSubject = subjects.find((s) => s.id === subjectId) ?? null;

  const candidates: HomeRecommendation[] = [];
  if (dueCount > 0) {
    candidates.push({
      id: "fallback-due",
      tag_label: "到期复测",
      tag_tone: "cinnabar",
      title: `先清理 ${dueCount} 道到期复测错题，稳固薄弱点`,
      reason: "跨时复测是推进真实掌握度的最有效证据，建议在精力最集中时优先完成。",
      action_label: "开始针对性学习",
      action_href: "/practice?tab=review",
      subject_id: selectedSubject?.id ?? null,
      subject_name: selectedSubject?.name ?? null,
      mastery_transition: {
        from_label: "能跟做",
        from_tone: "amber",
        to_label: "能独立做",
        to_tone: "jade",
        source_note: "基于到期复测记录",
      },
      ask_why_prompt: `为什么建议我今天优先复习 ${dueCount} 道到期错题？`,
      alternative_index: 0,
      alternatives_total: 2,
    });
  }
  if (hero) {
    candidates.push({
      id: "fallback-course",
      tag_label: "今日首要",
      tag_tone: "amber",
      title: hero.lessonTitle ? `${hero.title} · ${hero.lessonTitle}` : hero.title,
      reason: "接续上次未完成的课程进度，结合随堂微测检验是否真正能独立作答。",
      action_label: "开始针对性学习",
      action_href: hero.href,
      subject_id: selectedSubject?.id ?? null,
      subject_name: selectedSubject?.name ?? null,
      mastery_transition: {
        from_label: "能跟做",
        from_tone: "amber",
        to_label: "能独立做",
        to_tone: "jade",
        source_note: "基于当前课程进度",
      },
      ask_why_prompt: `请帮我梳理今天学「${hero.title}」的重点与常见坑点。`,
      alternative_index: candidates.length,
      alternatives_total: Math.max(1, candidates.length + 1),
    });
  }

  const picked = candidates.length > 0
    ? candidates[alternativeIndex % candidates.length]
    : null;

  return {
    onboarding_status: "completed",
    greeting: {
      headline: defaultHeadline(),
      subtitle: "按今日预算与学习证据为你排定下一步",
      countdown_label: null,
      days_left: null,
    },
    today_intent: {
      subject_id: subjectId,
      subject_name: selectedSubject?.name ?? null,
      goal: null,
      daily_budget_minutes: 30,
    },
    recommendation: picked
      ? { ...picked, alternative_index: alternativeIndex % candidates.length, alternatives_total: candidates.length }
      : null,
    profile_summary: {
      self_reported: {
        goal_label: "日常稳步巩固",
        teaching_preference_label: "先看例题再总结",
        daily_budget_minutes: 30,
      },
      evidence: {
        due_retest_count: dueCount,
        recent_promotion_count: 0,
        weak_points: [],
        recent_promotions: [],
      },
    },
    subjects,
    courses: rawCourses.map(toHomeCourseCard),
    tool_order: [],
    degraded: true,
  };
}
