import type { ChatStreamHandlers, ChatStreamResult } from "./core";

export interface StreamCursor {
  turnId?: string;
  lastSeq: number;
}

export function createEmptyStreamResult(): ChatStreamResult {
  return {
    content: "",
    citations: [],
    web_citations: [],
    meta: null,
    wisdom: null,
    message_id: null,
    user_message_id: null,
    done: false,
  };
}

export function isResumableStreamError(error: unknown, signal?: AbortSignal): boolean {
  if (signal?.aborted) return false;
  if (error instanceof DOMException && error.name === "AbortError") return false;
  if (error && typeof error === "object" && "code" in error) {
    const code = (error as { code?: string | null }).code;
    if (code === "STREAM_SERVER_ERROR" || code === "STREAM_TURN_MISMATCH") return false;
  }
  return true;
}

/**
 * 当 SSE 流在收到 `turn_id` 后意外断开时，尝试通过
 * `GET /api/agent/turns/{turn_id}/stream?after={seq}` 补拉续传并按 seq 去重；
 * 若后端尚未部署该接口（404/405/501）或补拉失败，则抛出原始断开错误优雅降级。
 */
export async function consumeWithResume(
  initialResponse: Response,
  consume: (
    response: Response,
    cursor: StreamCursor,
    accumulator: ChatStreamResult,
  ) => Promise<ChatStreamResult>,
  handlers: ChatStreamHandlers,
  signal?: AbortSignal,
  maxResumeAttempts = 2,
): Promise<ChatStreamResult> {
  const headerTurnId = initialResponse.headers.get("x-agent-turn-id")?.trim() || undefined;
  const cursor: StreamCursor = { turnId: headerTurnId, lastSeq: 0 };
  const accumulator = createEmptyStreamResult();

  try {
    return await consume(initialResponse, cursor, accumulator);
  } catch (initialError) {
    if (!cursor.turnId || !isResumableStreamError(initialError, signal)) {
      throw initialError;
    }

    let lastError: unknown = initialError;
    for (let attempt = 1; attempt <= maxResumeAttempts; attempt += 1) {
      if (signal?.aborted) throw initialError;
      handlers.onStage?.({
        stage: "resume",
        detail: `连接中断，正在补拉续传（第 ${attempt} 次）…`,
      });
      let resumeResponse: Response;
      try {
        const url = `/api/agent/turns/${encodeURIComponent(cursor.turnId)}/stream?after=${cursor.lastSeq}`;
        resumeResponse = await fetch(url, {
          method: "GET",
          headers: { Accept: "text/event-stream" },
          signal,
        });
      } catch (fetchErr) {
        if (signal?.aborted || (fetchErr instanceof DOMException && fetchErr.name === "AbortError")) {
          throw fetchErr;
        }
        lastError = fetchErr;
        continue;
      }

      if ([404, 405, 501].includes(resumeResponse.status)) {
        void resumeResponse.body?.cancel().catch(() => {});
        throw initialError;
      }
      const contentType = (resumeResponse.headers.get("content-type") ?? "").toLowerCase();
      if (!resumeResponse.ok || !resumeResponse.body || !contentType.includes("text/event-stream")) {
        void resumeResponse.body?.cancel().catch(() => {});
        throw initialError;
      }

      try {
        return await consume(resumeResponse, cursor, accumulator);
      } catch (resumeErr) {
        if (!isResumableStreamError(resumeErr, signal)) throw resumeErr;
        lastError = resumeErr;
      }
    }
    throw lastError;
  }
}
