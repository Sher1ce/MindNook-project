import type { Document } from "../api/types";
export type CourseSource = "materials" | "topic";
export type WizardStepKey = "materials" | "goal" | "spec";

export const TOPIC_MIN = 2;
export const TOPIC_MAX = 60;
export const DETAIL_MAX = 200;

export const topicSuggestions = ["高等数学", "线性代数", "概率论与数理统计", "大学物理", "数据结构", "操作系统", "英语四六级", "考研政治"];

export const stepLabels: Record<WizardStepKey, string> = { materials: "选择资料", goal: "学习目标", spec: "建课偏好" };

export function stepKeys(source: CourseSource): WizardStepKey[] {
  return source === "materials" ? ["materials", "goal", "spec"] : ["goal", "spec"];
}

export function composeGoal(source: CourseSource, topic: string, detail: string): string {
  return [source === "topic" ? topic.trim() : "", detail.trim()].filter(Boolean).join("；");
}

export const isUsableDocument = (document: Document) => document.status === "ready" && document.chunk_count > 0;

/** 返回空串表示通过校验。 */
export function topicProblem(topic: string): string {
  const length = topic.trim().length;
  if (!length) return "先写下想学的主题，例如「线性代数」";
  if (length < TOPIC_MIN) return "再多写几个字，让课程更贴合你";
  return "";
}
