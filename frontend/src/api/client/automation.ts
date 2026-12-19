// API 客户端：S3pro 轻量化自动化域（教学建议、考期策略、会话归档笔记、24h 复测、SSE 事件流）。
// 所有接口对旧后端（404/405/501）与断线情况静默降级，不弹红框阻断主流程。
import { ApiError, asRecord, id, json, numberValue, recordArray, request, textValue } from "./core";
import type {
  ArchiveSessionNoteInput,
  ArchiveSessionNoteResult,
  AutomationEvent,
  ExamPolicyState,
  ExamPolicyUpdateInput,
  RetestItem,
  RetestStartResult,
  TeachingSuggestion,
  TeachingSuggestionActionResult,
} from "../types/automation";

function isUnavailable(error: unknown): boolean {
  return error instanceof ApiError && [404, 405, 501].includes(error.status);
}

function normalizeSuggestion(raw: Record<string, unknown>): TeachingSuggestion | null {
  const suggestionId = textValue(raw.id ?? raw.suggestion_id) ?? "";
  const title = textValue(raw.title) ?? "";
  if (!suggestionId || !title) return null;
  const payload = asRecord(raw.payload) ?? null;
  return {
    id: suggestionId,
    kind: textValue(raw.kind ?? raw.type) ?? "course_draft",
    title,
    summary: textValue(raw.summary) ?? null,
    reason: textValue(raw.reason ?? payload?.reason) ?? null,
    status: textValue(raw.status) ?? "pending",
    subject_id: textValue(raw.subject_id ?? payload?.subject_id) ?? null,
    subject_name: textValue(raw.subject_name ?? payload?.subject_name) ?? null,
    document_id: textValue(raw.document_id ?? payload?.document_id) ?? null,
    document_title: textValue(raw.document_title ?? payload?.document_title) ?? null,
    course_id: textValue(raw.course_id ?? payload?.course_id) ?? null,
    lesson_id: textValue(raw.lesson_id ?? payload?.lesson_id) ?? null,
    lesson_count: numberValue(raw.lesson_count ?? payload?.lesson_count) ?? null,
    action_href: textValue(raw.action_href ?? raw.route ?? payload?.action_href) ?? null,
    payload,
    created_at: textValue(raw.created_at) ?? null,
  };
}

export async function listTeachingSuggestions(params: {
  kind?: string;
  status?: string;
  subjectId?: string;
} = {}): Promise<TeachingSuggestion[]> {
  const query = new URLSearchParams();
  if (params.kind) query.set("kind", params.kind);
  if (params.status) query.set("status", params.status);
  if (params.subjectId) query.set("subject_id", params.subjectId);
  const qs = query.toString();
  try {
    const raw = await request<unknown>(qs ? `/teaching-suggestions?${qs}` : "/teaching-suggestions");
    const list = Array.isArray(raw) ? recordArray(raw) : recordArray(asRecord(raw)?.items);
    return list.map(normalizeSuggestion).filter((item): item is TeachingSuggestion => Boolean(item));
  } catch (error) {
    if (isUnavailable(error)) return [];
    throw error;
  }
}

export async function acceptTeachingSuggestion(
  suggestionId: string,
  body?: Record<string, unknown>,
): Promise<TeachingSuggestionActionResult> {
  const result = await request<TeachingSuggestionActionResult>(
    `/teaching-suggestions/${id(suggestionId)}/accept`,
    json("POST", body ?? {}),
  );
  if (result.draft_id) result.action_href = `/courses?draft=${id(result.draft_id)}`;
  return result;
}

export async function dismissTeachingSuggestion(
  suggestionId: string,
  body?: Record<string, unknown>,
): Promise<TeachingSuggestionActionResult> {
  return request<TeachingSuggestionActionResult>(
    `/teaching-suggestions/${id(suggestionId)}/dismiss`,
    json("POST", body ?? {}),
  );
}

export async function updateSubjectExamPolicy(
  subjectId: string,
  payload: ExamPolicyUpdateInput,
): Promise<ExamPolicyState> {
  const raw = asRecord(
    await request<unknown>(`/subjects/${id(subjectId)}/exam-policy`, json("PUT", payload)),
  ) ?? {};
  return {
    subject_id: textValue(raw.subject_id) ?? subjectId,
    subject_name: textValue(raw.subject_name) ?? null,
    days_left: numberValue(raw.days_left) ?? null,
    sprint_active: raw.sprint_active === true
      || raw.effective_mode === "exam"
      || raw.can_restore_normal === true
      || raw.mode === "sprint"
      || raw.mode === "exam"
      || raw.ranking_mode === "exam_sprint",
    policy_mode: textValue(raw.policy_mode ?? raw.mode) ?? (payload.mode ?? "normal"),
    ranking_mode: textValue(raw.ranking_mode) ?? (payload.ranking_mode ?? null),
    exam_date: textValue(raw.exam_date) ?? null,
    message: textValue(raw.message ?? raw.reason_label) ?? null,
  };
}

export async function archiveSessionNote(
  sessionId: string,
  payload: ArchiveSessionNoteInput = {},
): Promise<ArchiveSessionNoteResult> {
  try {
    return await request<ArchiveSessionNoteResult>(
      `/chat/sessions/${id(sessionId)}/archive-note`,
      json("POST", payload),
    );
  } catch (error) {
    if (isUnavailable(error)) return { ok: false, skipped: true, skip_reason: "unavailable" };
    throw error;
  }
}

export async function listRetests(params: { status?: string; subjectId?: string } = {}): Promise<RetestItem[]> {
  const query = new URLSearchParams();
  if (params.status) query.set("status", params.status);
  if (params.subjectId) query.set("subject_id", params.subjectId);
  const qs = query.toString();
  try {
    const raw = await request<unknown>(qs ? `/retests?${qs}` : "/retests");
    const list = Array.isArray(raw) ? recordArray(raw) : recordArray(asRecord(raw)?.items);
    return list.flatMap((item) => {
      const retestId = textValue(item.id ?? item.retest_id) ?? "";
      if (!retestId) return [];
      return [{
        id: retestId,
        subject_id: textValue(item.subject_id) ?? null,
        subject_name: textValue(item.subject_name) ?? null,
        question_id: textValue(item.question_id) ?? null,
        knowledge_point_id: textValue(item.knowledge_point_id) ?? null,
        knowledge_point_name: textValue(item.knowledge_point_name) ?? null,
        title: textValue(item.title) ?? null,
        stem: textValue(item.stem) ?? null,
        status: textValue(item.status) ?? "pending",
        due_at: textValue(item.due_at) ?? null,
        created_at: textValue(item.created_at) ?? null,
      } satisfies RetestItem];
    });
  } catch (error) {
    if (isUnavailable(error)) return [];
    throw error;
  }
}

export async function startRetest(retestId: string): Promise<RetestStartResult> {
  return request<RetestStartResult>(`/retests/${id(retestId)}/start`, json("POST", {}));
}

export interface SubscribeAutomationEventsOptions {
  after?: string | number | null;
  onEvent: (event: AutomationEvent) => void;
  signal?: AbortSignal;
}

/**
 * 订阅 `/api/automation/events` SSE 用户事件流：
 * - 维护 `after` 游标用于断线重连；
 * - 按事件 `id` 去重，避免重连回放重复刷新；
 * - 遇到 401/404/405/501 或网络异常静默降级，绝不抛错或弹红框。
 */
export function subscribeAutomationEvents({
  after = null,
  onEvent,
  signal,
}: SubscribeAutomationEventsOptions): () => void {
  let closed = false;
  let cursor: string | null = after !== null && after !== undefined ? String(after) : null;
  let retryDelay = 2000;
  let timer: ReturnType<typeof setTimeout> | null = null;
  let activeController: AbortController | null = null;
  const seenIds = new Set<string>();

  const rememberId = (eventId: string): boolean => {
    if (!eventId) return true;
    if (seenIds.has(eventId)) return false;
    seenIds.add(eventId);
    if (seenIds.size > 200) {
      const first = seenIds.values().next().value;
      if (first) seenIds.delete(first);
    }
    return true;
  };

  const stop = () => {
    closed = true;
    if (timer) {
      clearTimeout(timer);
      timer = null;
    }
    activeController?.abort();
    activeController = null;
  };

  if (signal) {
    if (signal.aborted) {
      stop();
      return stop;
    }
    signal.addEventListener("abort", stop, { once: true });
  }

  const dispatchBlock = (block: string) => {
    const lines = block.split(/\r?\n/);
    let eventName = "message";
    let eventId = "";
    const dataLines: string[] = [];
    for (const line of lines) {
      if (!line || line.startsWith(":")) continue;
      if (line.startsWith("event:")) eventName = line.slice(6).trim();
      else if (line.startsWith("id:")) eventId = line.slice(3).trim();
      else if (line.startsWith("data:")) dataLines.push(line.slice(5).trimStart());
    }
    if (!dataLines.length) return;
    const rawData = dataLines.join("\n");
    let parsed: Record<string, unknown> | null = null;
    try {
      parsed = asRecord(JSON.parse(rawData));
    } catch {
      /* ignore malformed SSE payload */
    }
    const resolvedId = eventId || textValue(parsed?.id ?? parsed?.seq) || "";
    if (resolvedId) {
      cursor = resolvedId;
      if (!rememberId(resolvedId)) return;
    }
    const resolvedType = textValue(parsed?.kind ?? parsed?.type ?? parsed?.event_type) ?? eventName;
    if (resolvedType === "heartbeat" || resolvedType === "ping") return;
    onEvent({
      id: resolvedId || `${resolvedType}:${Date.now()}`,
      seq: parsed?.seq as string | number | null | undefined,
      type: resolvedType,
      payload: asRecord(parsed?.payload) ?? parsed ?? {},
      created_at: textValue(parsed?.created_at) ?? null,
    });
  };

  const scheduleReconnect = (normalEnd = false) => {
    if (closed) return;
    const wait = normalEnd ? 5000 : retryDelay;
    if (!normalEnd) retryDelay = Math.min(retryDelay * 2, 30_000);
    timer = setTimeout(() => {
      timer = null;
      void connect();
    }, wait);
  };

  const connect = async () => {
    if (closed) return;
    const controller = new AbortController();
    activeController = controller;
    const query = cursor ? `?after=${encodeURIComponent(cursor)}` : "";
    try {
      const response = await fetch(`/api/automation/events${query}`, {
        method: "GET",
        headers: { Accept: "text/event-stream" },
        signal: controller.signal,
      });
      if ([401, 403, 404, 405, 501].includes(response.status)) {
        stop();
        return;
      }
      if (!response.ok || !response.body) {
        scheduleReconnect();
        return;
      }
      retryDelay = 2000;
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      while (!closed) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const parts = buffer.split(/\r?\n\r?\n/);
        buffer = parts.pop() ?? "";
        for (const part of parts) {
          if (part.trim()) dispatchBlock(part);
        }
      }
      if (buffer.trim()) dispatchBlock(buffer);
      scheduleReconnect(true);
    } catch {
      if (!closed) scheduleReconnect();
    }
  };

  void connect();
  return stop;
}

export const automationApi = {
  listTeachingSuggestions,
  acceptTeachingSuggestion,
  dismissTeachingSuggestion,
  updateSubjectExamPolicy,
  archiveSessionNote,
  listRetests,
  startRetest,
  subscribeAutomationEvents,
};
