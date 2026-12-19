// API 客户端：core 域。由 ../client（barrel）统一导出，勿从页面直接引用本文件。
import { asRecord, booleanValue, normalizeRetrievalSnapshot, numberValue, stringList, textValue } from "./normalize";
import { consumeWithResume, createEmptyStreamResult, type StreamCursor } from "./sseResume";
import type {
  AgentConfirmationRequired,
  Citation,
  DiagnosisClosureStatus,
  DiagnosisPhase,
  Document,
  MicroCheckOption,
  ResearchMeta,
  ResearchStage,
  RetrievalSnapshot,
  SendMessageInput,
  SuggestIngest,
  WebCitation,
  WisdomDiagnosisSummary,
  WisdomMicroCheckPublic,
  WisdomStreamEvent,
} from "../types";
export class ApiError extends Error {
  public code?: string | null;
  public payload?: unknown;
  constructor(
    public detail: string,
    public status: number,
    options?: ErrorOptions & { code?: string; payload?: unknown },
  ) {
    super(detail, options);
    this.name = "ApiError";
    this.code = options?.code;
    this.payload = options?.payload;
  }
}
const unauthorizedListeners = new Set<() => void>();
export function onUnauthorized(listener: () => void): () => void {
  unauthorizedListeners.add(listener);
  return () => {
    unauthorizedListeners.delete(listener);
  };
}
function notifyUnauthorized(path: string, status: number): void {
  if (status === 401 && !path.startsWith("/auth/")) {
    unauthorizedListeners.forEach((listener) => listener());
  }
}

async function fetchJson(path: string, init: RequestInit = {}): Promise<{ data: unknown; status: number }> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, init);
  } catch (cause) {
    if (init.signal?.aborted || (cause instanceof Error && cause.name === "AbortError")) throw cause;
    throw new ApiError("无法连接后端，请检查服务是否已启动。", 0);
  }
  notifyUnauthorized(path, response.status);
  let data: unknown;
  try {
    data = await response.json();
  } catch (cause) {
    throw new ApiError(
      response.ok ? "服务响应异常：无法解析 JSON 数据，请稍后重试。" : `请求失败（${response.status}）：服务未返回有效 JSON，请稍后重试。`,
      response.status,
      { cause },
    );
  }
  if (!response.ok) {
    // B2 新接口的错误体为 {detail:{code,message}}；旧接口仍是 {detail:"..."}。
    let detail = `请求失败（${response.status}）`;
    let code: string | undefined;
    let payload: unknown;
    if (data && typeof data === "object" && "detail" in data) {
      const raw = (data as { detail: unknown }).detail;
      if (typeof raw === "string" && raw.trim()) detail = raw;
      else if (raw && typeof raw === "object") {
        const record = raw as Record<string, unknown>;
        payload = record;
        if (typeof record.code === "string" && record.code.trim()) code = record.code;
        if (typeof record.message === "string" && record.message.trim()) detail = record.message;
        else if (code === "GENERATION_CONFLICT") detail = "课时生成状态已更新，请查看最新状态。";
        else if (code === "LESSON_NOT_READY") detail = "本节讲义尚未生成就绪，请等待生成完成。";
        else if (code) detail = `请求失败（${code}）`;
      }
    }
    throw new ApiError(detail, response.status, { code, payload: payload ?? data });
  }
  return { data, status: response.status };
}

export async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const { data, status } = await fetchJson(path, init);
  if (data === null || typeof data !== "object") {
    throw new ApiError("服务响应异常：返回的数据格式不正确，请稍后重试。", status);
  }
  return data as T;
}

/** 允许服务端返回 JSON null 的请求封装（如查询当前会话活跃诊断）。 */
export async function requestNullable<T>(path: string, init: RequestInit = {}): Promise<T | null> {
  const { data, status } = await fetchJson(path, init);
  if (data === null) return null;
  if (typeof data !== "object") {
    throw new ApiError("服务响应异常：返回的数据格式不正确，请稍后重试。", status);
  }
  return data as T;
}

export function checkDocumentImport(document: Document): Document {
  if (document.status === "failed") {
    throw new ApiError(`资料导入失败：${document.error || "处理失败，请重试。"}`, 200);
  }
  return document;
}

export const json = (method: string, body?: unknown): RequestInit => ({
  method,
  ...(body === undefined ? {} : { headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
});

export const id = encodeURIComponent;

export const remove = (path: string) => request<{ ok: boolean }>(path, json("DELETE"));

/** 流式接口不可用（旧后端 / 非 SSE 环境）时抛出，调用方回退到非流式接口。 */
export class StreamUnsupportedError extends Error {
  constructor() {
    super("当前服务或浏览器不支持流式回答。");
    this.name = "StreamUnsupportedError";
  }
}

export interface ChatStreamResult {
  micro_lesson_proposal?: import("../types/automation").MicroLessonProposal;
  content: string;
  citations: Citation[];
  web_citations: WebCitation[];
  meta: ResearchMeta | null;
  wisdom: WisdomStreamEvent | null;
  message_id: string | null;
  user_message_id?: string | null;
  session_title?: string;
  done: boolean;
}

export interface ChatStreamHandlers {
  onStage?: (stage: ResearchStage) => void;
  onDelta?: (text: string) => void;
  onCitations?: (data: { citations?: Citation[]; web_citations?: WebCitation[] }) => void;
  onMeta?: (meta: ResearchMeta) => void;
  onRetrievalSnapshot?: (snapshot: RetrievalSnapshot) => void;
  onWisdom?: (wisdom: WisdomStreamEvent) => void;
  onDrills?: (data: { message_id: string; items: unknown[] }) => void;
  onActions?: (data: { message_id: string; items: unknown[] }) => void;
  onConfirmationRequired?: (data: AgentConfirmationRequired) => void;
  onTurnProgress?: (progress: { turnId?: string; seq: number }) => void;
  onDone?: (data: { message_id: string | null; user_message_id?: string | null; session_title?: string }) => void;
  onError?: (detail: string) => void;
}

export function numberOrUndefined(value: unknown): number | undefined {
  const number = typeof value === "number" ? value : typeof value === "string" ? Number(value) : Number.NaN;
  return Number.isFinite(number) ? number : undefined;
}

export function recordArray(value: unknown): Record<string, unknown>[] {
  if (!Array.isArray(value)) return [];
  return value.filter((item): item is Record<string, unknown> => !!item && typeof item === "object" && !Array.isArray(item));
}

export function normalizeCitations(value: unknown): Citation[] {
  return recordArray(value).flatMap((item) => {
    const index = numberOrUndefined(item.index);
    if (index === undefined) return [];
    return [{
      index,
      document_id: typeof item.document_id === "string" ? item.document_id : typeof item.document_id === "number" ? String(item.document_id) : "",
      document_title: typeof item.document_title === "string" && item.document_title ? item.document_title : "资料",
      locator: typeof item.locator === "string" || item.locator === null ? item.locator : "",
      quote: typeof item.quote === "string" ? item.quote : "",
      chunk_id: typeof item.chunk_id === "string" ? item.chunk_id : null,
      page: numberOrUndefined(item.page) ?? null,
    } satisfies Citation];
  });
}

export function normalizeWebCitations(value: unknown): WebCitation[] {
  return recordArray(value).flatMap((item) => {
    const index = numberOrUndefined(item.index);
    const url = typeof item.url === "string" ? item.url : "";
    if (index === undefined || !url) return [];
    return [{
      index,
      title: typeof item.title === "string" && item.title ? item.title : url,
      url,
      domain: typeof item.domain === "string" && item.domain ? item.domain : "",
      fetched_at: typeof item.fetched_at === "string" ? item.fetched_at : "",
    } satisfies WebCitation];
  });
}

export function normalizeSuggestIngest(value: unknown): SuggestIngest[] | undefined {
  if (!Array.isArray(value)) return undefined;
  const items = recordArray(value).flatMap((item) => {
    const url = typeof item.url === "string" ? item.url : "";
    if (!url) return [];
    return [{
      url,
      title: typeof item.title === "string" ? item.title : undefined,
      domain: typeof item.domain === "string" ? item.domain : undefined,
      snippet: typeof item.snippet === "string" ? item.snippet : undefined,
      reason: typeof item.reason === "string" ? item.reason : undefined,
      subject_id: typeof item.subject_id === "string" ? item.subject_id : undefined,
      subject_name: typeof item.subject_name === "string" ? item.subject_name : undefined,
    } satisfies SuggestIngest];
  });
  return items;
}

export function normalizeMeta(data: Record<string, unknown>): ResearchMeta {
  return {
    web_search_used: typeof data.web_search_used === "boolean" ? data.web_search_used : undefined,
    web_searches: numberOrUndefined(data.web_searches),
    pages_read: numberOrUndefined(data.pages_read),
    coverage: numberOrUndefined(data.coverage),
    skip_reason: typeof data.skip_reason === "string" || data.skip_reason === null ? data.skip_reason : undefined,
    usage_today: numberOrUndefined(data.usage_today),
    usage_limit: numberOrUndefined(data.usage_limit),
    suggest_ingest: normalizeSuggestIngest(data.suggest_ingest),
    mode_used:
      data.mode_used === "auto" || data.mode_used === "material" || data.mode_used === "tutor"
        ? data.mode_used
        : undefined,
    retrieval_snapshot: normalizeRetrievalSnapshot(data.retrieval_snapshot),
  };
}

export function normalizeMicroCheckOptions(value: unknown): MicroCheckOption[] {
  if (!Array.isArray(value)) return [];
  const seen = new Set<string>();
  return value.flatMap((opt, index) => {
    const rec = asRecord(opt);
    let key = "";
    let text = "";
    if (rec) {
      key = typeof rec.key === "string" ? rec.key.trim() : "";
      text = typeof rec.text === "string" ? rec.text.trim() : "";
    } else if (typeof opt === "string" && opt.trim()) {
      const trimmed = opt.trim();
      const match = /^([A-Za-z0-9]+)[.、:：\s]+(.+)$/.exec(trimmed);
      if (match) {
        key = match[1].trim();
        text = match[2].trim();
      } else {
        key = String.fromCharCode(65 + index);
        text = trimmed;
      }
    }
    if (!key || !text || seen.has(key)) return [];
    seen.add(key);
    return [{ key, text } satisfies MicroCheckOption];
  });
}

export function normalizeMicroCheckPublic(value: unknown): WisdomMicroCheckPublic | null {
  const row = asRecord(value);
  if (!row) return null;
  const checkId = typeof row.check_id === "string" ? row.check_id.trim() : "";
  const publicPrompt = typeof row.public_prompt === "string" ? row.public_prompt.trim() : "";
  if (!checkId || !publicPrompt) return null;
  const options = normalizeMicroCheckOptions(row.options);
  return {
    check_id: checkId,
    session_id: typeof row.session_id === "string" ? row.session_id : "",
    knowledge_point_id: typeof row.knowledge_point_id === "string" ? row.knowledge_point_id : null,
    direct_subskill_id: typeof row.direct_subskill_id === "string" ? row.direct_subskill_id : null,
    family_id: typeof row.family_id === "string" ? row.family_id : "",
    prompt_version: typeof row.prompt_version === "string" ? row.prompt_version : "v1",
    public_prompt: publicPrompt,
    kind: typeof row.kind === "string" && row.kind ? row.kind : "material_exact",
    options,
    status: typeof row.status === "string" && row.status ? row.status : "issued",
    outcome: typeof row.outcome === "string" ? (row.outcome as WisdomMicroCheckPublic["outcome"]) : null,
    expires_at: typeof row.expires_at === "string" ? row.expires_at : "",
    created_at: typeof row.created_at === "string" ? row.created_at : undefined,
  };
}

const DIAGNOSIS_PHASES = new Set<DiagnosisPhase>(["probe", "verify", "root_cause_lock", "micro_drill", "closure"]);
const DIAGNOSIS_CLOSURES = new Set<DiagnosisClosureStatus>([
  "pending_verify", "passed_on_spot", "delayed_retest_scheduled", "open_hypothesis", "skipped",
]);

export function normalizeDiagnosisSummary(value: unknown): WisdomDiagnosisSummary | null {
  const row = asRecord(value);
  if (!row) return null;
  const diagId = typeof row.id === "string" ? row.id.trim() : "";
  const rawPhase = typeof row.phase === "string" ? row.phase : "";
  if (!diagId || !DIAGNOSIS_PHASES.has(rawPhase as DiagnosisPhase)) return null;
  const rawClosure = typeof row.closure_status === "string" ? row.closure_status : "";
  return {
    id: diagId,
    phase: rawPhase as DiagnosisPhase,
    version: numberOrUndefined(row.version) ?? 1,
    probe_count: numberOrUndefined(row.probe_count) ?? 0,
    drill_count: numberOrUndefined(row.drill_count) ?? 0,
    active_check_id: typeof row.active_check_id === "string" && row.active_check_id.trim() ? row.active_check_id : null,
    locked_root_cause: typeof row.locked_root_cause === "string" && row.locked_root_cause.trim() ? row.locked_root_cause : null,
    closure_status: DIAGNOSIS_CLOSURES.has(rawClosure as DiagnosisClosureStatus)
      ? (rawClosure as DiagnosisClosureStatus)
      : null,
  };
}

export function normalizeWisdomEvent(data: Record<string, unknown>): WisdomStreamEvent {
  return {
    action: typeof data.action === "string" ? data.action : "DIRECT_EXPLAIN",
    reason_code: typeof data.reason_code === "string" ? data.reason_code : "",
    stage: typeof data.stage === "string" ? data.stage : "unknown",
    subject_id: typeof data.subject_id === "string" ? data.subject_id : null,
    matched_document_ids: stringList(data.matched_document_ids) ?? [],
    degraded: data.degraded === true,
    degraded_reason: typeof data.degraded_reason === "string" && data.degraded_reason.trim() ? data.degraded_reason : null,
    micro_check: normalizeMicroCheckPublic(data.micro_check),
    diagnosis: normalizeDiagnosisSummary(data.diagnosis),
  };
}

export function parseJsonObject(raw: string): Record<string, unknown> {
  const parsed: unknown = JSON.parse(raw);
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    throw new ApiError("服务响应异常：流式数据格式不正确，请稍后重试。", 200);
  }
  return parsed as Record<string, unknown>;
}

/**
 * 用 fetch + ReadableStream 解析 SSE。
 * - 404/405/501、非 SSE Content-Type、缺少流式能力 → StreamUnsupportedError（调用方回退）
 * - HTTP/业务错误 → ApiError（中文 detail）
 * - error 事件 → 先回调 onError，再抛出 ApiError，已收到的增量由调用方保留
 */
export async function streamMessage(
  sessionId: string,
  body: SendMessageInput,
  handlers: ChatStreamHandlers = {},
  signal?: AbortSignal,
): Promise<ChatStreamResult> {
  if (typeof fetch !== "function" || typeof ReadableStream === "undefined" || typeof TextDecoder === "undefined") {
    throw new StreamUnsupportedError();
  }
  let response: Response;
  try {
    response = await fetch(`/api/chat/sessions/${id(sessionId)}/messages/stream`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
      body: JSON.stringify(body),
      signal,
    });
  } catch (error) {
    if (signal?.aborted || (error instanceof DOMException && error.name === "AbortError")) throw error;
    throw new ApiError("无法连接后端，请检查服务是否已启动。", 0, { cause: error });
  }
  if ([404, 405, 501].includes(response.status)) {
    void response.body?.cancel().catch(() => {});
    throw new StreamUnsupportedError();
  }
  if (!response.ok) {
    notifyUnauthorized("/chat/", response.status);
    let detail = `请求失败（${response.status}）`;
    try {
      const data: unknown = await response.json();
      if (data && typeof data === "object" && "detail" in data && typeof data.detail === "string") detail = data.detail;
    } catch {
      // Keep the status-based message when the error body is not JSON.
    }
    throw new ApiError(detail, response.status);
  }
  const contentType = (response.headers.get("content-type") ?? "").toLowerCase();
  if (!response.body || !contentType.includes("text/event-stream")) {
    void response.body?.cancel().catch(() => {});
    throw new StreamUnsupportedError();
  }

  return consumeWithResume(
    response,
    (streamResponse, cursor, accumulator) =>
      consumeEventStream(streamResponse, handlers, signal, { turnId: body.client_turn_id, cursor, accumulator }),
    handlers,
    signal,
  );
}

/** 课程 tutor 与对话共用同一套 SSE 事件解析。 */
export async function consumeEventStream(
  response: Response,
  handlers: ChatStreamHandlers,
  signal?: AbortSignal,
  options: {
    turnId?: string;
    requireMessageId?: boolean;
    allowEofWithContent?: boolean;
    cursor?: StreamCursor;
    accumulator?: ChatStreamResult;
  } = {},
): Promise<ChatStreamResult> {
  const requireMessageId = options.requireMessageId ?? true;
  if (!response.body) throw new StreamUnsupportedError();
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  const result: ChatStreamResult = options.accumulator ?? createEmptyStreamResult();
  const cursor = options.cursor;
  let buffer = "";
  let skipLF = false;
  let eventType = "message";
  let eventId: string | null = null;
  let dataLines: string[] = [];

  function dispatch(): void {
    const type = eventType || "message";
    const idField = eventId;
    const raw = dataLines.join("\n");
    const hasData = dataLines.length > 0;
    eventType = "message";
    eventId = null;
    dataLines = [];
    if (!hasData && type === "message") return;
    const data = raw.trim() ? parseJsonObject(raw) : {};
    if (options.turnId && data.client_turn_id != null && data.client_turn_id !== options.turnId) {
      throw new ApiError("收到其他轮次的回答，请刷新对话。", 409, { code: "STREAM_TURN_MISMATCH" });
    }
    if (cursor) {
      const incomingTurnId = typeof data.turn_id === "string" && data.turn_id.trim() ? data.turn_id.trim() : undefined;
      if (incomingTurnId) cursor.turnId = incomingTurnId;
      const incomingSeq = numberOrUndefined(data.seq ?? idField);
      if (incomingSeq !== undefined) {
        if (incomingSeq <= cursor.lastSeq) return;
        cursor.lastSeq = incomingSeq;
        handlers.onTurnProgress?.({ turnId: cursor.turnId, seq: cursor.lastSeq });
      } else if (incomingTurnId) {
        handlers.onTurnProgress?.({ turnId: cursor.turnId, seq: cursor.lastSeq });
      }
    }
    switch (type) {
      case "stage": {
        const stage: ResearchStage = {
          stage: typeof data.stage === "string" && data.stage ? data.stage : "generate",
          detail: typeof data.detail === "string" ? data.detail : undefined,
          tools: Array.isArray(data.tools) ? data.tools.filter((tool): tool is string => typeof tool === "string") : undefined,
          status: typeof data.status === "string" ? data.status : undefined,
          reason_code: typeof data.reason_code === "string" ? data.reason_code : undefined,
          current: numberOrUndefined(data.current ?? data.i ?? data.index ?? data.search_index),
          total: numberOrUndefined(data.total ?? data.n ?? data.count ?? data.search_total),
          page: numberOrUndefined(data.page ?? data.page_number),
        };
        handlers.onStage?.(stage);
        break;
      }
      case "delta": {
        const text = typeof data.text === "string" ? data.text : "";
        if (text) {
          result.content += text;
          handlers.onDelta?.(text);
        }
        break;
      }
      case "citations": {
        const citations = Array.isArray(data.citations) ? normalizeCitations(data.citations) : undefined;
        const webCitations = Array.isArray(data.web_citations) ? normalizeWebCitations(data.web_citations) : undefined;
        if (citations) result.citations = citations;
        if (webCitations) result.web_citations = webCitations;
        handlers.onCitations?.({ citations, web_citations: webCitations });
        break;
      }
      case "meta": {
        const meta = normalizeMeta(data);
        result.meta = meta;
        handlers.onMeta?.(meta);
        if (meta.retrieval_snapshot) handlers.onRetrievalSnapshot?.(meta.retrieval_snapshot);
        break;
      }
      case "retrieval_snapshot": {
        const snapshot = normalizeRetrievalSnapshot(data.retrieval_snapshot ?? data);
        if (snapshot) {
          result.meta = { ...(result.meta ?? {}), retrieval_snapshot: snapshot };
          handlers.onRetrievalSnapshot?.(snapshot);
        }
        break;
      }
      case "wisdom": {
        const wisdom = normalizeWisdomEvent(data);
        result.wisdom = wisdom;
        handlers.onWisdom?.(wisdom);
        break;
      }
      case "drills": {
        const items = Array.isArray(data.items) ? data.items : [];
        const messageId = typeof data.message_id === "string" ? data.message_id : "";
        handlers.onDrills?.({ message_id: messageId, items });
        break;
      }
      case "actions": {
        const items = Array.isArray(data.items) ? data.items : [];
        const messageId = typeof data.message_id === "string" ? data.message_id : "";
        handlers.onActions?.({ message_id: messageId, items });
        break;
      }
      case "confirmation_required": {
        if (typeof data.run_id === "string" && typeof data.confirmation_id === "string") {
          handlers.onConfirmationRequired?.(data as unknown as AgentConfirmationRequired);
        }
        break;
      }
      case "done": {
        if (requireMessageId && (typeof data.message_id !== "string" || !data.message_id.trim())) {
          throw new ApiError("服务响应异常：缺少完整回答的消息编号。", 200);
        }
        result.done = true;
        const proposal = asRecord(data.micro_lesson_proposal);
        if (typeof proposal?.id === "string" && typeof proposal.title === "string") {
          result.micro_lesson_proposal = { id: proposal.id, title: proposal.title };
        }
        result.message_id = typeof data.message_id === "string" ? data.message_id : null;
        result.user_message_id = typeof data.user_message_id === "string" ? data.user_message_id : null;
        result.session_title = typeof data.session_title === "string" && data.session_title.trim() ? data.session_title : undefined;
        handlers.onDone?.({
          message_id: result.message_id,
          user_message_id: result.user_message_id,
          session_title: result.session_title,
        });
        break;
      }
      case "error": {
        const detail = typeof data.detail === "string" && data.detail.trim()
          ? data.detail
          : typeof data.message === "string" && data.message.trim()
            ? data.message
            : "研究助理暂时无法回答，请稍后重试。";
        handlers.onError?.(detail);
        throw new ApiError(detail, 200, { code: "STREAM_SERVER_ERROR" });
      }
      default:
        break;
    }
  }

  function consumeLine(rawLine: string): void {
    const line = rawLine.endsWith("\r") ? rawLine.slice(0, -1) : rawLine;
    if (line === "") return dispatch();
    if (line.startsWith(":")) return;
    const colon = line.indexOf(":");
    const field = colon === -1 ? line : line.slice(0, colon);
    let value = colon === -1 ? "" : line.slice(colon + 1);
    if (value.startsWith(" ")) value = value.slice(1);
    if (field === "event") eventType = value;
    else if (field === "id") eventId = value;
    else if (field === "data") dataLines.push(value);
  }

  const cancelRead = () => { void reader.cancel().catch(() => {}); };
  signal?.addEventListener("abort", cancelRead, { once: true });
  try {
    while (!result.done) {
      signal?.throwIfAborted();
      const { value, done } = await reader.read();
      signal?.throwIfAborted();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      if (skipLF && buffer) {
        if (buffer.startsWith("\n")) buffer = buffer.slice(1);
        skipLF = false;
      }
      let newline = buffer.search(/[\r\n]/);
      while (newline >= 0 && !result.done) {
        const isCR = buffer[newline] === "\r";
        consumeLine(buffer.slice(0, newline));
        buffer = buffer.slice(newline + 1);
        if (isCR) {
          if (buffer.startsWith("\n")) buffer = buffer.slice(1);
          else if (!buffer) skipLF = true;
        }
        newline = buffer.search(/[\r\n]/);
      }
    }
    // EOF 中未以空行结束的事件不完整，不能把半截 done 当作成功。
    if (!result.done) {
      // 课程 tutor 兼容后端直接收流（未发 done）但已输出正文的情况。
      if (options.allowEofWithContent && result.content.trim()) return result;
      throw new ApiError("流式连接中断，回答可能不完整，请重试。", 200);
    }
  } finally {
    signal?.removeEventListener("abort", cancelRead);
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
  return result;
}

export { asRecord, booleanValue, numberValue, stringList, textValue };
