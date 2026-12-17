import type {
  BaselineLevel,
  EnglishStage,
  OnboardingGoalType,
  OnboardingSubjectInput,
  TeachingPreference,
} from "../../api/types";

export const ONBOARDING_LOCAL_KEY = "mindnook.onboarding_resolved.v1";

export interface OnboardingDraft {
  grade: string;
  major: string;
  selectedGenerals: string[];
  englishStage: EnglishStage;
  customSubjects: string[];
  goalType: OnboardingGoalType;
  targetDate: string;
  baselineLevel: BaselineLevel;
  dailyBudgetMinutes: number;
  teachingPreference: TeachingPreference;
}

export const DEFAULT_ONBOARDING_DRAFT: OnboardingDraft = {
  grade: "大二",
  major: "计算机 / 软件",
  selectedGenerals: ["高等数学", "英语"],
  englishStage: "cet4",
  customSubjects: [],
  goalType: "final_sprint",
  targetDate: "",
  baselineLevel: "intermediate",
  dailyBudgetMinutes: 30,
  teachingPreference: "examples_first",
};

export const STEP_META = [
  { id: 1, title: "认识你", subtitle: "年级与专业方向，帮导师匹配合适深度" },
  { id: 2, title: "在学什么", subtitle: "点选正在修读的通识与专业学科" },
  { id: 3, title: "目标与基础", subtitle: "设定当前重心、节点与起点自评" },
  { id: 4, title: "学习节奏", subtitle: "安排每日预算与你最顺手的讲解方式" },
] as const;

export const GRADE_OPTIONS = ["大一", "大二", "大三", "大四", "研究生", "在职 / 备考"] as const;

export const MAJOR_OPTIONS = [
  "计算机 / 软件",
  "电子 / 自动化",
  "数学 / 物理",
  "经济 / 金融",
  "机械 / 土木",
  "医学 / 生命科学",
  "文史 / 法学",
  "设计 / 艺术",
] as const;

export const GENERAL_SUBJECTS = [
  { name: "高等数学", code: "math", desc: "微积分 · 级数 · 微分方程" },
  { name: "英语", code: "english", desc: "按当前考试阶段聚焦" },
  { name: "线性代数", code: "linalg", desc: "矩阵 · 特征值 · 线性空间" },
  { name: "概率论与数理统计", code: "prob", desc: "分布 · 估计 · 假设检验" },
  { name: "程序设计", code: "cs", desc: "数据结构 · 算法 · 代码追踪" },
  { name: "大学物理", code: "physics", desc: "力学 · 电磁 · 光学" },
] as const;

export const ENGLISH_STAGE_OPTIONS: readonly { value: EnglishStage; label: string }[] = [
  { value: "cet4", label: "CET-4" },
  { value: "cet6", label: "CET-6" },
  { value: "kaoyan", label: "考研英语" },
  { value: "ielts", label: "雅思" },
  { value: "toefl", label: "托福" },
];

export function englishStageLabel(stage?: EnglishStage | null): string {
  return ENGLISH_STAGE_OPTIONS.find((item) => item.value === stage)?.label ?? "CET-4";
}

export const GOAL_OPTIONS: readonly { value: OnboardingGoalType; label: string; desc: string }[] = [
  { value: "final_sprint", label: "期末冲刺", desc: "高频考点梳理 + 错题查漏补缺" },
  { value: "kaoyan", label: "考研备考", desc: "长周期体系化推进与跨时复测" },
  { value: "certificate", label: "考证过级", desc: "围绕真题与阶段目标定向突破" },
  { value: "daily", label: "日常巩固", desc: "跟着课程节奏稳步理解与记忆" },
];

export const BASELINE_OPTIONS: readonly { value: BaselineLevel; label: string; desc: string }[] = [
  { value: "beginner", label: "刚开始接触", desc: "需要从核心概念与直观例子切入" },
  { value: "intermediate", label: "能跟上课堂", desc: "听懂思路，但独立做题容易卡壳" },
  { value: "solid", label: "基础较扎实", desc: "重点攻克易错变式与综合题" },
  { value: "advanced", label: "冲刺拔高", desc: "追求证明严谨度与高分压轴" },
];

export const BUDGET_OPTIONS = [15, 30, 45, 60] as const;

export const TEACHING_OPTIONS: readonly { value: TeachingPreference; label: string; desc: string }[] = [
  { value: "examples_first", label: "先看例题", desc: "先用一个典型题带出做法，再提炼规律" },
  { value: "principles_first", label: "先讲原理", desc: "先把定义与底层逻辑讲透，再落到题目" },
  { value: "guided", label: "循序引导", desc: "边问边推，每一步给提示让我自己想" },
];

export function buildOnboardingSubjects(draft: OnboardingDraft): OnboardingSubjectInput[] {
  const generals: OnboardingSubjectInput[] = draft.selectedGenerals.map((name) => {
    const meta = GENERAL_SUBJECTS.find((item) => item.name === name);
    return {
      name,
      code: meta?.code,
      is_general: true,
      ...(name === "英语" ? { english_stage: draft.englishStage } : {}),
    };
  });
  const customs: OnboardingSubjectInput[] = draft.customSubjects
    .filter((name) => !draft.selectedGenerals.includes(name))
    .map((name) => ({ name, is_general: false }));
  return [...generals, ...customs];
}

export function computeDaysLeft(targetDate: string): number | null {
  if (!targetDate) return null;
  const target = new Date(`${targetDate}T00:00:00`);
  if (Number.isNaN(target.getTime())) return null;
  const now = new Date();
  const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const diff = Math.ceil((target.getTime() - today.getTime()) / (24 * 3600 * 1000));
  return Math.max(0, diff);
}

export function formatOffsetDate(days: number): string {
  const date = new Date();
  date.setDate(date.getDate() + days);
  const y = date.getFullYear();
  const m = String(date.getMonth() + 1).padStart(2, "0");
  const d = String(date.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

export function readLocalOnboardingResolved(): "completed" | "skipped" | null {
  try {
    const value = localStorage.getItem(ONBOARDING_LOCAL_KEY);
    return value === "completed" || value === "skipped" ? value : null;
  } catch {
    return null;
  }
}

export function writeLocalOnboardingResolved(status: "completed" | "skipped"): void {
  try {
    localStorage.setItem(ONBOARDING_LOCAL_KEY, status);
  } catch {
    // ignore storage errors
  }
}
