import type { Document } from "../api/types";
import type { CourseDuration } from "./courses";

export type CourseSource = "materials" | "topic";
export type WizardStepKey = "materials" | "goal" | "duration";

export const TOPIC_MIN = 2;
export const TOPIC_MAX = 60;
export const DETAIL_MAX = 200;
const MINUTES_PER_DAY = 45;

export type StudyIntent = { id: string; label: string; text: string; hours: CourseDuration };

/** 学习方式只描述“怎么学”，主题由用户自己写，避免模板句子替代真实需求。 */
export const studyIntents: readonly StudyIntent[] = [
  { id: "intro", label: "从零入门", text: "从零入门，先建立整体框架", hours: 4 },
  { id: "exam", label: "期末冲刺", text: "期末冲刺，梳理考点与典型题型", hours: 8 },
  { id: "weak", label: "攻克难点", text: "攻克薄弱环节，重点弄懂易错概念", hours: 8 },
  { id: "deep", label: "系统精学", text: "系统精学，兼顾原理推导与练习", hours: 12 },
  { id: "practice", label: "动手实践", text: "以动手实践为主，边学边做", hours: 12 },
];

export const topicSuggestions = ["高等数学", "线性代数", "概率论与数理统计", "大学物理", "数据结构", "操作系统", "英语四六级", "考研政治"];

export const stepLabels: Record<WizardStepKey, string> = { materials: "选择资料", goal: "学习目标", duration: "学时安排" };

export function stepKeys(source: CourseSource): WizardStepKey[] {
  return source === "materials" ? ["materials", "goal", "duration"] : ["goal", "duration"];
}

export function composeGoal(source: CourseSource, topic: string, intentId: string | null, detail: string): string {
  const intent = studyIntents.find((item) => item.id === intentId)?.text;
  return [source === "topic" ? topic.trim() : "", intent, detail.trim()].filter(Boolean).join("；");
}

export const isUsableDocument = (document: Document) => document.status === "ready" && document.chunk_count > 0;

export function studyDays(hours: number): number {
  return Math.max(1, Math.ceil((hours * 60) / MINUTES_PER_DAY));
}

export function generationEta(materialCount: number): string {
  return materialCount >= 6 ? "2–3 分钟" : "1–2 分钟";
}

/** 返回空串表示通过校验。 */
export function topicProblem(topic: string): string {
  const length = topic.trim().length;
  if (!length) return "先写下想学的主题，例如「线性代数」";
  if (length < TOPIC_MIN) return "再多写几个字，让课程更贴合你";
  return "";
}
