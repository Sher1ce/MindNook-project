import type { AgentRunVerification } from "../../api/types";

export type ActionCardState = "pending" | "approved" | "cancelled" | "undone" | "expired" | "failed";

// 防止流式确认后，流结束或消息刷新重挂载导致同一 confirmation_id 闪回待确认态
export const resolvedConfirmations = new Map<string, {
  state: ActionCardState;
  verification?: AgentRunVerification | null;
  stepsCompleted?: number;
}>();

export const TOOL_LABELS: Record<string, string> = {
  workspace_write: "写入工作区文件",
  workspace_patch: "修改工作区文件",
  export_study_document: "生成学习文档",
  create_study_course: "创建课程草稿",
  update_course_outline: "更新课程大纲",
  upsert_lesson_content: "编辑讲义内容",
  save_note_or_card_draft: "保存笔记/卡片草稿",
  save_text_to_library: "入库学习资料",
  create_english_study_plan: "创建英语学习计划",
  remember_learner_memory: "记录学习记忆",
  pull_mistake_drill: "抽取错题重测",
  grade_and_record: "批改并记录作答",
};

export const EVENT_LABELS: Record<string, string> = {
  confirmation_required: "生成预览，等待确认",
  action_approved: "已确认执行",
  action_revised: "已微调参数并刷新预览",
  action_cancelled: "已取消操作",
  cancelled: "已取消操作",
  execution_started: "正在执行写入",
  verification_result: "已完成回读校验",
  action_undone: "已撤销并恢复原内容",
  step_retried: "正在重试该步骤",
};

export const FIELD_LABELS: Record<string, string> = {
  title: "标题",
  goal: "目标",
  kind: "类型",
  content: "内容",
  back: "背面",
  summary: "摘要",
  tier: "层级",
  book: "词书",
  daily_target: "每日目标",
  course_id: "课程 ID",
  lesson_id: "课时 ID",
  drill_id: "练习 ID",
  subject_id: "学科 ID",
  lessons: "课时列表",
};

export function deriveInitialState(
  runStatus?: string | null,
  confirmationStatus?: string | null,
  hasPendingConfirmation?: boolean,
): ActionCardState {
  if (runStatus === "undone") return "undone";
  if (runStatus === "failed") return "failed";
  if (confirmationStatus === "expired") return "expired";
  if (confirmationStatus === "cancelled" || runStatus === "cancelled") return "cancelled";
  if (hasPendingConfirmation) return "pending";
  if (confirmationStatus === "approved" || runStatus === "completed") return "approved";
  return "approved";
}

export function formatChangeValue(val: unknown): string {
  if (typeof val === "string") return val.length > 140 ? `${val.slice(0, 140)}…` : val;
  if (Array.isArray(val)) return `共 ${val.length} 项`;
  if (val && typeof val === "object") return JSON.stringify(val).slice(0, 120);
  return String(val ?? "");
}
