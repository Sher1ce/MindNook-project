import { api, DEFAULT_SUBJECT_LAYOUT, detectSubjectTrackType } from "../../api/client";
import type {
  EnglishStage,
  NotebookMode,
  SubjectLayoutModule,
  SubjectStageModuleCard,
  SubjectWorkspacePayload,
} from "../../api/types";
import { courseCompletedCount, courseLessonCount } from "../../utils/courses";
import { englishStageLabel } from "../onboarding/onboardingOptions";

const STAGE_STORAGE_PREFIX = "mindnook.subject_stage.v1.";
const LAYOUT_STORAGE_PREFIX = "mindnook.subject_layout.v1.";
const MODE_STORAGE_PREFIX = "mindnook.subject_notebook_mode.v1.";

export function readStoredNotebookMode(subjectId: string): NotebookMode | null {
  try {
    const val = localStorage.getItem(`${MODE_STORAGE_PREFIX}${subjectId}`);
    return val === "study" || val === "project" ? val : null;
  } catch {
    return null;
  }
}

export function writeStoredNotebookMode(subjectId: string, mode: NotebookMode): void {
  try {
    localStorage.setItem(`${MODE_STORAGE_PREFIX}${subjectId}`, mode);
  } catch {
    // ignore storage errors
  }
}

export function readStoredStage(subjectId: string): EnglishStage | null {
  try {
    const val = localStorage.getItem(`${STAGE_STORAGE_PREFIX}${subjectId}`);
    if (val === "cet4" || val === "cet6" || val === "kaoyan" || val === "ielts" || val === "toefl") {
      return val;
    }
    return null;
  } catch {
    return null;
  }
}

export function writeStoredStage(subjectId: string, stage: EnglishStage): void {
  try {
    localStorage.setItem(`${STAGE_STORAGE_PREFIX}${subjectId}`, stage);
  } catch {
    // ignore storage errors
  }
}

export function readStoredLayout(subjectId: string): SubjectLayoutModule[] | null {
  try {
    const raw = localStorage.getItem(`${LAYOUT_STORAGE_PREFIX}${subjectId}`);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as SubjectLayoutModule[];
    return Array.isArray(parsed) && parsed.length > 0 ? parsed : null;
  } catch {
    return null;
  }
}

export function writeStoredLayout(subjectId: string, layout: SubjectLayoutModule[]): void {
  try {
    localStorage.setItem(`${LAYOUT_STORAGE_PREFIX}${subjectId}`, JSON.stringify(layout));
  } catch {
    // ignore storage errors
  }
}

const ENGLISH_STAGE_FOCUS: Record<EnglishStage, { vocab: string; reading: string; writing: string }> = {
  cet4: {
    vocab: "四级核心高频词与熟词僻义复测",
    reading: "四级仔细阅读长难句拆解与信息匹配",
    writing: "四级应用文与议论文结构反馈",
  },
  cet6: {
    vocab: "六级进阶学术词与同义替换复测",
    reading: "六级长难句推理题与主旨定位训练",
    writing: "六级观点论证与句式升级批改",
  },
  kaoyan: {
    vocab: "考研大纲熟词生义与词根串联复测",
    reading: "考研真题长难句切分与干扰项排除",
    writing: "考研大小作文图画/图表逻辑反馈",
  },
  ielts: {
    vocab: "IELTS 学术高频同义替换与搭配复测",
    reading: "TFNG 判断题与学术段落主旨精读",
    writing: "Task 1 图表描述与 Task 2 论证衔接反馈",
  },
  toefl: {
    vocab: "TOEFL 学科背景词汇与语境词义复测",
    reading: "托福学术长难句简化与修辞目的精读",
    writing: "综合写作反驳结构与学术讨论批改",
  },
};

export function buildEnglishStageModules(
  stage: EnglishStage,
  subjectId: string,
  weakCount: number,
): SubjectStageModuleCard[] {
  const focus = ENGLISH_STAGE_FOCUS[stage];
  const label = englishStageLabel(stage);
  return [
    {
      id: `${stage}-vocab`,
      title: `${label} 高频词复测`,
      subtitle: focus.vocab,
      badge: "词汇复测",
      tone: "accent",
      metric: "按记忆曲线推送",
      action_label: "开始词汇复测",
      action_href: `/english?tab=words&stage=${encodeURIComponent(stage)}`,
    },
    {
      id: `${stage}-reading`,
      title: `${label} 长难句与阅读`,
      subtitle: focus.reading,
      badge: "阅读精析",
      tone: "jade",
      metric: "逐句拆解主干",
      action_label: "进入阅读训练",
      action_href: `/english?stage=${encodeURIComponent(stage)}`,
    },
    {
      id: `${stage}-writing`,
      title: `${label} 写作反馈`,
      subtitle: focus.writing,
      badge: "表达纠偏",
      tone: "amber",
      metric: "逐句润色建议",
      action_label: "去写作批改",
      action_href: `/english?tab=writing&stage=${encodeURIComponent(stage)}`,
    },
    {
      id: `${stage}-weak`,
      title: "阶段同步薄弱点",
      subtitle: weakCount > 0 ? `已同步 ${weakCount} 项待验证薄弱点，优先安排错题回炉` : "暂无积压薄弱项，完成测验后将自动沉淀",
      badge: weakCount > 0 ? `${weakCount} 项待巩固` : "状态平稳",
      tone: weakCount > 0 ? "cinnabar" : "jade",
      metric: weakCount > 0 ? "到期优先" : "实时同步",
      action_label: "定向复测",
      action_href: `/practice?tab=review&subject_id=${encodeURIComponent(subjectId)}`,
    },
  ];
}

export async function buildFallbackSubjectWorkspace(subjectId: string): Promise<SubjectWorkspacePayload | null> {
  const [subjects, coursePage, docs, kps, allSessions] = await Promise.all([
    api.listSubjects().catch(() => []),
    api.coursePage().catch(() => ({ items: [], next_cursor: null, total: 0 })),
    api.listDocuments({ subjectId }).catch(() => []),
    api.listKnowledgePoints({ subject_id: subjectId }).catch(() => []),
    api.sessions().catch(() => []),
  ]);

  const subject = subjects.find((item) => item.id === subjectId);
  if (!subject) return null;

  const trackType = detectSubjectTrackType(subject.name, undefined, false);
  const storedStage = trackType === "general_english" ? (readStoredStage(subjectId) ?? "cet4") : null;
  const storedLayout = readStoredLayout(subjectId);
  const storedMode = readStoredNotebookMode(subjectId) ?? subject.notebook_mode ?? "study";

  const subjectCourses = coursePage.items
    .filter((c) => c.subject_id === subjectId)
    .map((c) => {
      const total = courseLessonCount(c);
      const completed = courseCompletedCount(c);
      const pct = total > 0 ? Math.round((completed / total) * 100) : 0;
      const nextLesson = c.lessons?.find((l) => l.status !== "completed") ?? null;
      return {
        id: c.id,
        title: c.title,
        progress_percent: pct,
        completed_lessons: completed,
        total_lessons: total,
        next_lesson_id: nextLesson?.id ?? null,
        next_lesson_title: nextLesson?.title ?? null,
        href: nextLesson
          ? `/courses/${encodeURIComponent(c.id)}/lessons/${encodeURIComponent(nextLesson.id)}`
          : `/courses/${encodeURIComponent(c.id)}`,
      };
    });

  const weakPoints = kps
    .filter((kp) => (kp.mastery ?? 0) < 0.8)
    .slice(0, 8)
    .map((kp) => ({
      id: kp.id,
      name: kp.name,
      status: ((kp.mastery ?? 0) < 0.4 ? "active" : "disputed") as "active" | "disputed",
      mastery_label: kp.understanding_status ?? ((kp.mastery ?? 0) >= 0.4 ? "能跟做" : "待巩固"),
      due_retest: (kp.mastery ?? 0) < 0.5,
    }));

  const avgCoursePct = subjectCourses.length
    ? Math.round(subjectCourses.reduce((sum, c) => sum + c.progress_percent, 0) / subjectCourses.length)
    : 0;

  return {
    subject_id: subject.id,
    name: subject.name,
    code: null,
    description: subject.description || null,
    track_type: trackType,
    is_general: trackType !== "custom",
    stage: storedStage,
    stage_label: storedStage ? englishStageLabel(storedStage) : null,
    stage_progress_percent: avgCoursePct,
    available_stages: ["cet4", "cet6", "kaoyan", "ielts", "toefl"],
    stage_modules: storedStage ? buildEnglishStageModules(storedStage, subject.id, weakPoints.length) : [],
    layout: storedLayout ?? DEFAULT_SUBJECT_LAYOUT.map((item) => ({ ...item })),
    courses: subjectCourses,
    documents: docs.slice(0, 8).map((doc) => ({
      id: doc.id,
      title: doc.title,
      status: doc.status,
      chunk_count: doc.chunk_count,
      updated_at: doc.created_at,
    })),
    materials: docs.map((doc) => ({
      id: doc.id,
      title: doc.title,
      status: doc.status,
      page_count: doc.total_pages ?? null,
      has_pdf: doc.source_type === "pdf",
      created_at: doc.created_at,
    })),
    sessions: allSessions
      .filter((s) => s.subject_id === subjectId)
      .map((s) => ({
        id: s.id,
        title: s.title,
        updated_at: s.updated_at,
        message_count: s.message_count,
        scope_mode: s.scope_mode ?? undefined,
      })),
    notebook_mode: storedMode,
    weak_points: weakPoints,
    quick_cards: [],
    countdown: null,
    degraded: true,
  };
}
