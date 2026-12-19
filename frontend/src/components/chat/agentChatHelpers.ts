import type {
  ChatMessage,
  ResearchMeta,
  ResearchMode,
  ResearchStage,
  SendMessageResponse,
  WisdomDiagnosisOut,
  WisdomDiagnosisSummary,
  WisdomMicroCheckSubmitResponse,
  WisdomStreamEvent,
} from "../../api/types";

export interface StreamView {
  sessionId: string;
  user: ChatMessage;
  assistant: ChatMessage;
  activeStage: ResearchStage | null;
  phase: "connecting" | "streaming" | "fallback";
  startedAt: number;
  turnId?: string;
  lastSeq?: number;
}

export function notifySessionsChanged(): void {
  window.dispatchEvent(new CustomEvent("ai-learner:sessions-changed", { detail: { source: "chat" } }));
}

export function readPreference<T extends string>(key: string, allowed: readonly T[], fallback: T): T {
  try {
    const saved = localStorage.getItem(key);
    return allowed.find((value) => value === saved) ?? fallback;
  } catch {
    return fallback;
  }
}

export function savePreference(key: string, value: string): void {
  try { localStorage.setItem(key, value); } catch { /* 使用本次会话偏好 */ }
}

export function localId(prefix: string): string {
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

export function normalizeMessage(message: ChatMessage): ChatMessage {
  return {
    ...message,
    content: typeof message.content === "string" ? message.content : "",
    citations: Array.isArray(message.citations) ? message.citations : [],
    web_citations: Array.isArray(message.web_citations) ? message.web_citations : [],
    stages: Array.isArray(message.stages) ? message.stages : [],
    suggest_ingest: Array.isArray(message.suggest_ingest)
      ? message.suggest_ingest.filter((item) => item && typeof item.url === "string")
      : [],
  };
}

export function appendStage(stages: ResearchStage[], stage: ResearchStage): ResearchStage[] {
  const stamped = { ...stage, at: stage.at ?? Date.now() };
  const last = stages[stages.length - 1];
  if (
    last && last.stage === stamped.stage && last.detail === stamped.detail
    && last.current === stamped.current && last.total === stamped.total && last.page === stamped.page
  ) {
    return [...stages.slice(0, -1), stamped];
  }
  return [...stages, stamped];
}

export function metaToMessage(meta: ResearchMeta): Partial<ChatMessage> {
  return {
    ...(meta.web_search_used !== undefined ? { web_search_used: meta.web_search_used } : {}),
    ...(meta.web_searches !== undefined ? { web_searches: meta.web_searches } : {}),
    ...(meta.pages_read !== undefined ? { pages_read: meta.pages_read } : {}),
    ...(meta.coverage !== undefined ? { coverage: meta.coverage } : {}),
    ...(meta.skip_reason !== undefined ? { web_search_skipped_reason: meta.skip_reason } : {}),
    ...(meta.usage_today !== undefined ? { usage_today: meta.usage_today } : {}),
    ...(meta.usage_limit !== undefined ? { usage_limit: meta.usage_limit } : {}),
    ...(meta.suggest_ingest !== undefined ? { suggest_ingest: meta.suggest_ingest } : {}),
    ...(meta.tool_trace !== undefined ? { tool_trace: meta.tool_trace } : {}),
    ...(meta.mode_used !== undefined ? { mode_used: meta.mode_used } : {}),
    ...(meta.retrieval_snapshot !== undefined ? { retrieval_snapshot: meta.retrieval_snapshot } : {}),
  };
}

export function previousUserContent(messages: ChatMessage[], index: number): string | undefined {
  for (let cursor = index - 1; cursor >= 0; cursor -= 1) {
    if (messages[cursor].role === "user") return messages[cursor].content;
  }
  return undefined;
}

function tutorAnswerExcerpt(content: string): string {
  const heading = /^#{1,4}[ \t]*答案[ \t]*\r?\n/m.exec(content);
  if (!heading) return "";
  const rest = content.slice(heading.index + heading[0].length);
  const next = /^#{1,4}[ \t]+\S/m.exec(rest);
  const section = next ? rest.slice(0, next.index) : rest;
  return section.replace(/\s+/g, " ").trim().slice(0, 280);
}

export function buildVariantPrompt(question: string, answer: string): string {
  const answerText = tutorAnswerExcerpt(answer);
  return [
    "请基于下面的原题与参考答案，再出 1 道同类型练习题：保留考点，改变数字或情境，并按「考查要点、解题思路、关键点、步骤N、答案、易错点」的结构给出完整解答，步骤标题用「## 步骤N：动作」连续编号，公式用 KaTeX。",
    `原题：${question.replace(/\s+/g, " ").trim().slice(0, 320)}`,
    ...(answerText ? [`参考答案：${answerText}`] : []),
  ].join("\n\n");
}

export function toActiveDiagnosisSummary(diag: WisdomDiagnosisOut | null): WisdomDiagnosisSummary | null {
  if (!diag || diag.phase === "closure") return null;
  return {
    id: diag.id,
    phase: diag.phase,
    version: diag.version,
    probe_count: diag.probe_count,
    drill_count: diag.drill_count,
    active_check_id: diag.active_check_id,
    locked_root_cause: diag.locked_root_cause,
    closure_status: diag.closure_status,
  };
}

export function toRestoredDiagnosisWisdom(
  diag: WisdomDiagnosisOut | null,
  summary: WisdomDiagnosisSummary | null,
): WisdomStreamEvent | null {
  if (!diag || !summary || !diag.active_check) return null;
  return {
    action: "DIAGNOSE_STEP",
    reason_code: "DIAGNOSIS_RESUMED",
    stage: "general",
    subject_id: diag.subject_id ?? null,
    matched_document_ids: [],
    degraded: false,
    degraded_reason: null,
    micro_check: diag.active_check,
    diagnosis: summary,
  };
}

export function patchDiagnosisFromCheck(
  prev: WisdomDiagnosisSummary | null,
  res: WisdomMicroCheckSubmitResponse,
): WisdomDiagnosisSummary | null {
  if (!prev || (!res.diagnosis_phase && res.locked_root_cause === undefined)) return prev;
  return {
    ...prev,
    ...(res.diagnosis_phase ? { phase: res.diagnosis_phase } : {}),
    ...(res.locked_root_cause !== undefined ? { locked_root_cause: res.locked_root_cause } : {}),
  };
}

const PENDING_AUTO_TITLES = new Set(["新对话", "图片提问", "学习对话", "日常交流", "日常问候"]);

export function isPendingAutoTitle(title: string): boolean {
  return PENDING_AUTO_TITLES.has(title);
}

export function formatOutgoingChatContent(rawContent: string, quote: string, imageCount: number): string {
  const body = rawContent || (quote ? "请针对上面引用的内容进一步讲解" : imageCount > 0 ? `请帮我讲解附带的 ${imageCount} 张图片内容` : "");
  return quote && body ? `> ${quote.replace(/\r?\n+/g, "\n> ")}\n\n${body}` : body;
}

export function buildPendingTurn(
  sessionId: string,
  content: string,
  usedMode: ResearchMode,
  images: string[],
): { user: ChatMessage; assistant: ChatMessage } {
  const createdAt = new Date().toISOString();
  return {
    user: {
      id: localId("user"),
      session_id: sessionId,
      role: "user",
      content,
      citations: [],
      web_citations: [],
      ...(images.length > 0 ? { images } : {}),
      created_at: createdAt,
    },
    assistant: {
      id: localId("assistant"),
      session_id: sessionId,
      role: "assistant",
      content: "",
      citations: [],
      web_citations: [],
      stages: [],
      mode_used: usedMode,
      created_at: createdAt,
    },
  };
}

export function normalizeFallbackAssistant(result: SendMessageResponse, usedMode: ResearchMode): ChatMessage {
  return normalizeMessage({
    ...result.assistant_message,
    micro_lesson_proposal: result.micro_lesson_proposal ?? result.assistant_message.micro_lesson_proposal,
    mode_used: result.assistant_message.mode_used ?? usedMode,
    web_search_used: result.web_search_used ?? result.assistant_message.web_search_used,
    web_search_skipped_reason: result.web_search_skipped_reason !== undefined
      ? result.web_search_skipped_reason
      : result.assistant_message.web_search_skipped_reason,
    confirmation_required: result.confirmation_required !== undefined
      ? result.confirmation_required
      : result.assistant_message.confirmation_required,
    retrieval_snapshot: result.retrieval_snapshot !== undefined
      ? result.retrieval_snapshot
      : result.assistant_message.retrieval_snapshot,
  });
}
