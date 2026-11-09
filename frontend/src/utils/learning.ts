import type {
  LearningAssistantStyle,
  LearningEvent,
  LearningQuestion,
} from "../api/types";

export type LearningQuestionKind =
  | "single_choice"
  | "true_false"
  | "short_answer"
  | "calculation";

export interface LearningOption {
  /** 界面上的稳定标识，也用于单选按钮的键盘定位。 */
  key: string;
  text: string;
  /** 提交给后端的答案值：对象选项用 key，纯文本选项用原文。 */
  value: string;
}

export const QUESTION_TYPE_LABELS: Record<LearningQuestionKind, string> = {
  single_choice: "单选",
  true_false: "判断",
  short_answer: "简答",
  calculation: "计算",
};

export function normalizeQuestionKind(type: unknown): LearningQuestionKind {
  const value = typeof type === "string" ? type.toLowerCase() : "";
  if (["single_choice", "single", "choice", "multiple_choice"].includes(value)) {
    return "single_choice";
  }
  if (["true_false", "truefalse", "judge", "judgment", "boolean"].includes(value)) {
    return "true_false";
  }
  if (["calculation", "calc"].includes(value)) return "calculation";
  return "short_answer";
}

export function isObjectiveQuestion(type: unknown): boolean {
  const kind = normalizeQuestionKind(type);
  return kind === "single_choice" || kind === "true_false";
}

function optionText(raw: Record<string, unknown>, fallback: string): string {
  for (const key of ["text", "label", "content", "value"]) {
    if (typeof raw[key] === "string" && raw[key].trim()) return raw[key].trim();
  }
  return fallback;
}

/** 兼容 options: [{key,text}] 与 options: ["…"] 两种后端形态。 */
export function learningOptions(question: LearningQuestion): LearningOption[] {
  const kind = normalizeQuestionKind(question.type);
  const raw = Array.isArray(question.options) ? question.options : [];
  if (kind === "true_false" && raw.length === 0) {
    return [
      { key: "true", text: "正确", value: "正确" },
      { key: "false", text: "错误", value: "错误" },
    ];
  }
  return raw.flatMap((entry, index) => {
    const fallbackKey = String.fromCharCode(65 + index);
    if (typeof entry === "string") {
      const text = entry.trim();
      if (!text) return [];
      return [{ key: fallbackKey, text, value: text }];
    }
    if (!entry || typeof entry !== "object" || Array.isArray(entry)) return [];
    const record = entry as Record<string, unknown>;
    const text = optionText(record, fallbackKey);
    const key = typeof record.key === "string" && record.key.trim()
      ? record.key.trim()
      : fallbackKey;
    return [{ key, text, value: key }];
  });
}

/** 清洗 teach / 旧讲义块接口的题目，保证渲染层拿到的结构稳定。 */
export function normalizeLearningQuestions(raw: unknown): LearningQuestion[] {
  if (!Array.isArray(raw)) return [];
  return raw.flatMap((entry) => {
    if (!entry || typeof entry !== "object" || Array.isArray(entry)) return [];
    const record = entry as Record<string, unknown>;
    const id = typeof record.id === "string"
      ? record.id
      : typeof record.question_id === "string" ? record.question_id : "";
    const stem = typeof record.stem === "string"
      ? record.stem
      : typeof record.text === "string" ? record.text : "";
    if (!id || !stem.trim()) return [];
    return [{
      id,
      stem,
      type: typeof record.type === "string" ? record.type : "short_answer",
      options: record.options,
    } satisfies LearningQuestion];
  });
}

export function newIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `learning-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

export function formatLearningTime(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "时间未知";
  return date.toLocaleString("zh-CN", {
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  });
}

export const LEARNING_EVENT_LABELS: Record<string, string> = {
  lecture: "讲义",
  practice: "练习",
  chat: "对话",
  note: "笔记",
  summary: "小结",
};

export function learningEventLabel(kind: string): string {
  return LEARNING_EVENT_LABELS[kind] ?? "学习";
}

function textFromDetail(detail: Record<string, unknown>, keys: string[]): string {
  for (const key of keys) {
    const value = detail[key];
    if (typeof value === "string" && value.trim()) return value.trim();
  }
  return "";
}

function truncate(value: string, max = 96): string {
  return value.length > max ? `${value.slice(0, max - 1)}…` : value;
}

/** 学习档案时间线的一句话摘要；优先展示 detail.text，其次题目/作答。 */
export function learningEventSummary(event: LearningEvent): string {
  const detail = event.detail ?? {};
  const detailText = textFromDetail(detail, ["text", "title", "summary", "message"]);
  if (event.kind === "practice") {
    const verdict = event.correct === true
      ? "答对一题"
      : event.correct === false ? "答错一题" : "提交了一次作答";
    if (detailText) return `${verdict}：${truncate(detailText)}`;
    const question = textFromDetail(detail, ["question", "question_text", "stem"]);
    if (question) return `${verdict}：${truncate(question)}`;
    const answer = textFromDetail(detail, ["answer"]);
    if (answer) return `${verdict}：作答「${truncate(answer, 72)}」`;
    const feedback = textFromDetail(detail, ["feedback"]);
    return feedback ? `${verdict}：${truncate(feedback, 72)}` : verdict;
  }
  if (event.kind === "lecture") {
    return detailText ? `学习讲义：${truncate(detailText)}` : "学习了一个讲义块";
  }
  if (event.kind === "summary") {
    return detailText || "完成一次学习小结";
  }
  if (event.kind === "note") {
    return detailText ? truncate(detailText.replace(/\s+/g, " "), 160) : "记录了一条学习笔记";
  }
  if (event.kind === "chat") {
    return detailText || "向助教提问";
  }
  return detailText || "记录了这次学习";
}

export function learningEventTone(
  event: LearningEvent,
): "positive" | "negative" | "warning" | "neutral" {
  if (event.kind !== "practice") return "neutral";
  if (event.correct === true) return "positive";
  if (event.correct === false) return "negative";
  return "warning";
}

const STYLE_LABELS: Record<string, Record<string, string>> = {
  detail: {
    detailed: "详细讲解",
    concise: "精简讲解",
    brief: "精简讲解",
  },
  answer_policy: {
    no_direct: "先提示不直接给答案",
    direct: "可直接讲解答案",
    hint: "先提示",
  },
  practice_mode: {
    interleaved: "穿插练习",
    strict: "每块必练",
    concentrated: "集中练习",
    focused: "集中练习",
  },
};

export function assistantStyleLabels(style: LearningAssistantStyle | null | undefined): string[] {
  if (!style) return [];
  return Object.entries(STYLE_LABELS).flatMap(([key, labels]) => {
    const value = style[key];
    if (typeof value !== "string" || !value) return [];
    return [labels[value] ?? value];
  });
}
