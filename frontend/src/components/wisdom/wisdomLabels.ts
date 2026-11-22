import type { DocumentRole, DocumentStage, SubskillMasteryStatus, WisdomNodeView } from "../../api/types";

export const SUBSKILL_STATUS_META: Record<
  SubskillMasteryStatus,
  { label: string; badgeClass: string; dotClass: string }
> = {
  unobserved: {
    label: "待探测",
    badgeClass: "border border-line/70 bg-surface text-muted",
    dotClass: "bg-muted/50",
  },
  fragile: {
    label: "易错薄弱",
    badgeClass: "badge-warning border border-line/50",
    dotClass: "bg-warning",
  },
  blind_spot: {
    label: "盲点",
    badgeClass: "badge-negative border border-line/50",
    dotClass: "bg-negative",
  },
  local_pass: {
    label: "局部通过",
    badgeClass: "border border-line/70 bg-active text-text",
    dotClass: "bg-accent",
  },
  solid: {
    label: "扎实",
    badgeClass: "badge-positive border border-line/50",
    dotClass: "bg-positive",
  },
};

export function getSubskillStatusMeta(status: string | null | undefined) {
  if (status && status in SUBSKILL_STATUS_META) {
    return SUBSKILL_STATUS_META[status as SubskillMasteryStatus];
  }
  return SUBSKILL_STATUS_META.unobserved;
}

export const DOCUMENT_ROLE_OPTIONS: { value: DocumentRole; label: string }[] = [
  { value: "unknown", label: "未分类用途" },
  { value: "midterm_exam", label: "半期试卷 / 真题" },
  { value: "final_exam", label: "期末试卷 / 真题" },
  { value: "lecture", label: "课程讲义 / PPT" },
  { value: "exercise", label: "练习题 / 习题集" },
  { value: "summary", label: "复习总结 / 笔记" },
];

export const DOCUMENT_STAGE_OPTIONS: { value: DocumentStage; label: string }[] = [
  { value: "unknown", label: "不限阶段" },
  { value: "midterm", label: "期中 / 半期" },
  { value: "final", label: "期末" },
  { value: "general", label: "平时学习" },
];

export const QUICK_STAGE_PRESETS: {
  key: string;
  label: string;
  role: DocumentRole;
  stage: DocumentStage;
}[] = [
  { key: "midterm", label: "半期", role: "midterm_exam", stage: "midterm" },
  { key: "final", label: "期末", role: "final_exam", stage: "final" },
  { key: "lecture", label: "讲义", role: "lecture", stage: "general" },
  { key: "exercise", label: "习题", role: "exercise", stage: "general" },
];

const ROLE_SHORT_LABEL: Record<string, string> = {
  midterm_exam: "半期",
  final_exam: "期末",
  lecture: "讲义",
  exercise: "习题",
  summary: "总结",
};

const STAGE_SHORT_LABEL: Record<string, string> = {
  midterm: "期中",
  final: "期末",
  general: "平时",
};

export function formatProfileMeta(role?: string | null, stage?: string | null): string {
  const parts: string[] = [];
  if (role && ROLE_SHORT_LABEL[role]) parts.push(ROLE_SHORT_LABEL[role]);
  if (stage && STAGE_SHORT_LABEL[stage]) {
    const stageText = STAGE_SHORT_LABEL[stage];
    if (!parts.includes(stageText)) parts.push(stageText);
  }
  return parts.join(" · ");
}

export function getNodeDotClass(node: WisdomNodeView): string {
  if (node.subskills.some((s) => s.status === "blind_spot")) return "bg-negative";
  if (node.subskills.some((s) => s.status === "fragile")) return "bg-warning";
  if (node.subskills.length > 0 && node.subskills.every((s) => s.status === "solid")) return "bg-positive";
  if (node.subskills.some((s) => s.status === "local_pass" || s.status === "solid")) return "bg-accent";
  return "bg-muted/45";
}

export function hasUrgentMemory(node: WisdomNodeView): boolean {
  return node.memories.some((m) => m.urgency === "urgent");
}

export const ANCHOR_KIND_LABEL: Record<string, string> = {
  concept: "概念",
  question: "真题",
  example: "例题",
  summary: "总结",
  mixed: "综合",
};
