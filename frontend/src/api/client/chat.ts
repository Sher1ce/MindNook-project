// API 客户端：chat 域。由 ../client（barrel）统一导出，勿从页面直接引用本文件。
import { id, json, remove, request } from "./core";
import type { AgentRunActionResult, AgentRunDetail, AgentRunEvent, AgentRunReviseInput, AgentRunSummary, ArxivResult, ChatContext, ChatMessage, ChatSession, ChatSkill, CleanupEmptySessionsResult, DrillGrade, LegacySendMessageInput, LegacyWebSearchMode, ResearchIngestInput, ResearchIngestResult, ResearchMode, ResponseStyle, RestoreSessionResult, SendMessageResponse, SessionBatchInput, SessionBatchResult, SessionScopeMode, UpdateSessionScopeInput, WebResult, WorkflowItem } from "../types";

export const chatApi = {
  sessions: () => request<ChatSession[]>("/chat/sessions"),
  createSession: (
    document_ids: string[] = [],
    title = "新对话",
    options?: { subject_id?: string | null; scope_mode?: SessionScopeMode },
  ) => {
    const payload: Record<string, unknown> = { title, document_ids };
    if (options?.subject_id) {
      payload.subject_id = options.subject_id;
      payload.scope_mode = options.scope_mode ?? (document_ids.length > 0 ? "selected" : "auto");
    } else if (options?.scope_mode) {
      payload.scope_mode = options.scope_mode;
    }
    return request<ChatSession>("/chat/sessions", json("POST", payload));
  },
  session: (key: string) => request<ChatSession>(`/chat/sessions/${id(key)}`),
  messages: (key: string) => request<ChatMessage[]>(`/chat/sessions/${id(key)}/messages`),
  previewChatSave: (sessionId: string, messageId: string, body: { target: "note" | "knowledge_point"; subject_id?: string }) =>
    request<{ title: string; summary: string; content: string; synthesized: boolean }>(
      `/chat/sessions/${id(sessionId)}/messages/${id(messageId)}/save/preview`, json("POST", body),
    ),
  saveChatMessage: (sessionId: string, messageId: string, body: {
    target: "note" | "knowledge_point"; subject_id?: string; name?: string; knowledge_point_id?: string;
    title?: string; summary?: string; content?: string; save_to_workspace?: boolean;
  }) => request<{ event_id: string; knowledge_point_id: string | null }>(
    `/chat/sessions/${id(sessionId)}/messages/${id(messageId)}/save`, json("POST", body),
  ),
  submitChatDrill: (drillId: string, body: { answer: string; used_hint?: boolean; used_answer?: boolean }) =>
    request<DrillGrade>(`/chat/sessions/drills/${id(drillId)}/submit`, json("POST", body)),
  saveChatDraft: (body: {
    kind: "note" | "card"; message_id: string; title: string; content: string;
    back?: string; lesson_id?: string; point_ids?: string[];
  }) => request<{ draft_id: string; kind: "note" | "card"; status: "draft" }>(
    "/chat/sessions/drafts/save", json("POST", body),
  ),
  send: (
    key: string,
    content: string,
    document_ids: string[],
    webSearch: LegacyWebSearchMode = "off",
    mode?: ResearchMode,
    context?: ChatContext,
    signal?: AbortSignal,
    response_style?: ResponseStyle,
    images?: string[],
    client_turn_id?: string,
    skill?: ChatSkill,
    skill_args?: Record<string, unknown>,
    exclude_document_ids?: (number | string)[],
  ) =>
    request<SendMessageResponse>(
      `/chat/sessions/${id(key)}/messages`,
      {
        ...json("POST", {
          client_turn_id,
          content,
          document_ids,
          ...(exclude_document_ids?.length ? { exclude_document_ids } : {}),
          web_search: webSearch,
          ...(mode ? { mode } : {}),
          ...(context ? { context } : {}),
          ...(response_style ? { response_style } : {}),
          ...(images?.length ? { images } : {}),
          ...(skill ? { skill } : {}),
          ...(skill && skill_args ? { skill_args } : {}),
        } satisfies LegacySendMessageInput),
        signal,
      },
    ),
  webUsage: () => request<{ usage_today: number; usage_limit: number | null }>("/research/web-usage"),
  researchIngest: (body: ResearchIngestInput) => request<ResearchIngestResult>("/research/ingest", json("POST", body)),
  renameSession: (key: string, title: string) => request<ChatSession>(`/chat/sessions/${id(key)}`, json("PATCH", { title })),
  updateSessionScope: (key: string, body: UpdateSessionScopeInput) =>
    request<ChatSession>(`/chat/sessions/${id(key)}/scope`, json("PATCH", body)),
  deleteSession: (key: string) => remove(`/chat/sessions/${id(key)}`),
  restoreSession: (key: string) =>
    request<RestoreSessionResult | ChatSession>(`/chat/sessions/${id(key)}/restore`, json("POST", {})),
  batchSessions: (body: SessionBatchInput) =>
    request<SessionBatchResult>("/chat/sessions/batch", json("POST", body)),
  cleanupEmptySessions: () =>
    request<CleanupEmptySessionsResult>("/chat/sessions/cleanup-empty", json("POST", {})),
  deleteChatMessage: (sessionId: string, messageId: string, truncateAfter = true) =>
    request<{ ok: boolean; deleted_ids: string[]; deleted_count: number }>(
      `/chat/sessions/${id(sessionId)}/messages/${id(messageId)}?truncate_after=${truncateAfter}`,
      json("DELETE"),
    ),
  searchWeb: (query: string) => request<{ results: WebResult[] }>("/search/web", json("POST", { query, max_results: 5 })),
  searchArxiv: (query: string) => request<{ results: ArxivResult[] }>("/search/arxiv", json("POST", { query, max_results: 5 })),
  workflows: (params?: { status?: string; limit?: number }) => {
    const query = new URLSearchParams();
    if (params?.status) query.set("status", params.status);
    if (params?.limit) query.set("limit", String(params.limit));
    const qs = query.toString();
    return request<{ workflows?: WorkflowItem[]; items?: WorkflowItem[]; runs?: WorkflowItem[] }>(`/workflows${qs ? `?${qs}` : ""}`);
  },
  agentRuns: (params?: { session_id?: string; status?: string; limit?: number }) => {
    const query = new URLSearchParams();
    if (params?.session_id) query.set("session_id", params.session_id);
    if (params?.status) query.set("status", params.status);
    if (params?.limit) query.set("limit", String(params.limit));
    const qs = query.toString();
    return request<{ runs: AgentRunSummary[] }>(`/agent/runs${qs ? `?${qs}` : ""}`);
  },
  agentRun: (runId: string) => request<AgentRunDetail>(`/agent/runs/${id(runId)}`),
  agentRunEvents: (runId: string, after = 0) =>
    request<{ events: AgentRunEvent[] }>(`/agent/runs/${id(runId)}/events?after=${after}`),
  confirmAgentRun: (runId: string, confirmationId: string, decision: "approve" | "cancel") =>
    request<AgentRunActionResult>(`/agent/runs/${id(runId)}/confirm`, json("POST", { confirmation_id: confirmationId, decision })),
  reviseAgentRun: (runId: string, body: AgentRunReviseInput) =>
    request<AgentRunActionResult>(`/agent/runs/${id(runId)}/revise`, json("POST", body)),
  cancelAgentRun: (runId: string) =>
    request<AgentRunActionResult>(`/agent/runs/${id(runId)}/cancel`, json("POST", {})),
  undoAgentRun: (runId: string, stepId: string) =>
    request<AgentRunActionResult>(`/agent/runs/${id(runId)}/undo`, json("POST", { step_id: stepId })),
  retryAgentRun: (runId: string, stepId: string) =>
    request<AgentRunActionResult>(`/agent/runs/${id(runId)}/retry`, json("POST", { step_id: stepId })),
};
