import type {
  GoodQuestion, GoodQuestionCategory, GoodQuestionScan,
  UnderstandingStatus, KnowledgeEvidence, EvidenceContext, MasteryMap, MasteryStatus, ExplainAnchors, ExplainResult,
  PaperAnalysis, PaperChecks, PaperComparison,
  TodaySummary,
  LearnerProfile, ProfileInsights,
  KnowledgePack, PackPreview, PackInstallResult,
  ArchiveJob,
  Chapter, Classification, ClassificationSelection, Question,
  WritingTask, WritingType, WritingLevel, WritingReport, WritingSubmission, WritingStats,
  WordEntry, UserWord, WordbookStats, TodayWord, WordLookupResult, WordReviewResult, WordExamplesResult,
  KnowledgePoint, KpDetail, CramToday, DocumentSummary, MistakeInput, MistakeResult,
  Health,
  OcrPreview,
  Subject,
  Stats,
  Document,
  DocumentDetail,
  ChatSession,
  ChatMessage,
  Citation,
  ChatContext,
  SendMessageInput,
  SendMessageResponse,
  LegacyWebSearchMode,
  LegacySendMessageInput,
  ResearchMeta,
  ResearchMode,
  ResearchStage,
  SuggestIngest,
  ResearchIngestInput,
  ResearchIngestResult,
  WebCitation,
  Quiz,
  QuestionVariant,
  QuizSummary,
  QuizResult,
  QuestionType,
  ReviewItem,
  ReviewStats,
  ReviewAttempt,
  ReviewSubject, ReviewHistory,
  Card,
  WebResult,
  ArxivResult,
  Course,
  CourseGenerateInput,
  CourseLessonState,
  CourseProgress,
  CourseTutorInput,
  CourseTutorReply,
  QuoteCategoryFilter,
  QuotePreferences,
  TodayQuote,
  QuoteFavoriteResult,
  LearningAssistant,
  LearningReport,
  LearningWeeklyReport,
  LearningSuggestion,
  LearningBlockDetail,
  LearningDailyInsight,
  LearningDraft,
  LearningEvent,
  LearningDraftDecision,
  LearningDraftStatus,
  LearningDraftsConfirmation,
  LearningStart,
  LearningSubmitInput,
  LearningSubmitResult,
  LearningSummarizeResult,
  LearningTeach,
  LearningDepth,
  LearningStyle,
  LearningCheckpointResult,
  LearningWeeklyInsight,
  RetentionAnswer,
  RetentionDueItem,
  RetentionScheduleInput,
  RetentionScheduleResult,
  RetentionSummary,
  MistakeState,
  MistakeStateList,
  MistakeStatus,
  MistakeTransition,
  MistakeCorrectionInput,
  MistakeCorrectionResult,
  MistakeRedoVerificationInput,
  MistakeRedoVerificationResult,
  DailyPlan,
  DailyPlanTask,
  SourceRef,
  AttemptRef,
} from "./types";
import { normalizeCourse, normalizeCourseList, normalizeExercise, normalizeLessonState } from "../utils/courses";
import { normalizeUserWord, normalizeWordEntry, normalizeWordExamples } from "../utils/words";
import { registerSubjectColors } from "../utils/colors";
import type { SearchResult, LearningEventFilters, LearningEventsPage } from "./types";
export class ApiError extends Error {
  constructor(
    public detail: string,
    public status: number,
    options?: ErrorOptions,
  ) {
    super(detail, options);
    this.name = "ApiError";
  }
}
export async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, init);
  } catch (cause) {
    if (init.signal?.aborted || (cause instanceof Error && cause.name === "AbortError")) throw cause;
    throw new ApiError("无法连接后端，请检查服务是否已启动。", 0);
  }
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
    if (data && typeof data === "object" && "detail" in data) {
      const raw = (data as { detail: unknown }).detail;
      if (typeof raw === "string" && raw.trim()) detail = raw;
      else if (raw && typeof raw === "object") {
        const record = raw as Record<string, unknown>;
        if (typeof record.message === "string" && record.message.trim()) detail = record.message;
        else if (typeof record.code === "string" && record.code.trim()) detail = `请求失败（${record.code}）`;
      }
    }
    throw new ApiError(detail, response.status);
  }
  if (data === null || typeof data !== "object") {
    throw new ApiError("服务响应异常：返回的数据格式不正确，请稍后重试。", response.status);
  }
  return data as T;
}
export function checkDocumentImport(document: Document): Document {
  if (document.status === "failed") {
    throw new ApiError(`资料导入失败：${document.error || "处理失败，请重试。"}`, 200);
  }
  return document;
}
const json = (method: string, body?: unknown): RequestInit => ({
  method,
  ...(body === undefined ? {} : { headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
});
const id = encodeURIComponent;
const remove = (path: string) => request<{ ok: boolean }>(path, json("DELETE"));

/** 流式接口不可用（旧后端 / 非 SSE 环境）时抛出，调用方回退到非流式接口。 */
export class StreamUnsupportedError extends Error {
  constructor() {
    super("当前服务或浏览器不支持流式回答。");
    this.name = "StreamUnsupportedError";
  }
}

export interface ChatStreamResult {
  content: string;
  citations: Citation[];
  web_citations: WebCitation[];
  meta: ResearchMeta | null;
  message_id: string | null;
  done: boolean;
}

export interface ChatStreamHandlers {
  onStage?: (stage: ResearchStage) => void;
  onDelta?: (text: string) => void;
  onCitations?: (data: { citations?: Citation[]; web_citations?: WebCitation[] }) => void;
  onMeta?: (meta: ResearchMeta) => void;
  onDone?: (data: { message_id: string | null }) => void;
  onError?: (detail: string) => void;
}

function numberOrUndefined(value: unknown): number | undefined {
  const number = typeof value === "number" ? value : typeof value === "string" ? Number(value) : Number.NaN;
  return Number.isFinite(number) ? number : undefined;
}

function recordArray(value: unknown): Record<string, unknown>[] {
  if (!Array.isArray(value)) return [];
  return value.filter((item): item is Record<string, unknown> => !!item && typeof item === "object" && !Array.isArray(item));
}

function normalizeCitations(value: unknown): Citation[] {
  return recordArray(value).flatMap((item) => {
    const index = numberOrUndefined(item.index);
    if (index === undefined) return [];
    return [{
      index,
      document_id: typeof item.document_id === "string" ? item.document_id : "",
      document_title: typeof item.document_title === "string" && item.document_title ? item.document_title : "资料",
      locator: typeof item.locator === "string" || item.locator === null ? item.locator : "",
      quote: typeof item.quote === "string" ? item.quote : "",
    } satisfies Citation];
  });
}

function normalizeWebCitations(value: unknown): WebCitation[] {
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

function normalizeSuggestIngest(value: unknown): SuggestIngest[] | undefined {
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

function normalizeMeta(data: Record<string, unknown>): ResearchMeta {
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
  };
}

function parseJsonObject(raw: string): Record<string, unknown> {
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

  return consumeEventStream(response, handlers, signal);
}

/** 课程 tutor 与对话共用同一套 SSE 事件解析。 */
async function consumeEventStream(
  response: Response,
  handlers: ChatStreamHandlers,
  signal?: AbortSignal,
  options: { requireMessageId?: boolean; allowEofWithContent?: boolean } = {},
): Promise<ChatStreamResult> {
  const requireMessageId = options.requireMessageId ?? true;
  if (!response.body) throw new StreamUnsupportedError();
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  const result: ChatStreamResult = {
    content: "",
    citations: [],
    web_citations: [],
    meta: null,
    message_id: null,
    done: false,
  };
  let buffer = "";
  let skipLF = false;
  let eventType = "message";
  let dataLines: string[] = [];

  function dispatch(): void {
    const type = eventType || "message";
    const raw = dataLines.join("\n");
    const hasData = dataLines.length > 0;
    eventType = "message";
    dataLines = [];
    if (!hasData && type === "message") return;
    const data = raw.trim() ? parseJsonObject(raw) : {};
    switch (type) {
      case "stage": {
        const stage: ResearchStage = {
          stage: typeof data.stage === "string" && data.stage ? data.stage : "generate",
          detail: typeof data.detail === "string" ? data.detail : undefined,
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
        break;
      }
      case "done": {
        if (requireMessageId && (typeof data.message_id !== "string" || !data.message_id.trim())) {
          throw new ApiError("服务响应异常：缺少完整回答的消息编号。", 200);
        }
        result.done = true;
        result.message_id = typeof data.message_id === "string" ? data.message_id : null;
        handlers.onDone?.({ message_id: result.message_id });
        break;
      }
      case "error": {
        const detail = typeof data.detail === "string" && data.detail.trim()
          ? data.detail
          : typeof data.message === "string" && data.message.trim()
            ? data.message
            : "研究助理暂时无法回答，请稍后重试。";
        handlers.onError?.(detail);
        throw new ApiError(detail, 200);
      }
      default:
        break;
    }
  }

  function consumeLine(rawLine: string): void {
    const line = rawLine.endsWith("\r") ? rawLine.slice(0, -1) : rawLine;
    if (line === "") {
      dispatch();
      return;
    }
    if (line.startsWith(":")) return;
    const colon = line.indexOf(":");
    const field = colon === -1 ? line : line.slice(0, colon);
    let value = colon === -1 ? "" : line.slice(colon + 1);
    if (value.startsWith(" ")) value = value.slice(1);
    if (field === "event") eventType = value;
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

// ---- 课程生成（S2） ----
const coursePath = (courseId: string) => `/courses/${id(courseId)}`;

export async function listCourses(signal?: AbortSignal): Promise<Course[]> {
  return normalizeCourseList(await request<unknown>("/courses", { signal }));
}

export async function listCoursePage(after?: string, signal?: AbortSignal) {
  const raw = await request<{ items: unknown[]; total: number; has_more: boolean; next_cursor: string | null }>(
    `/courses/page?limit=50${after ? `&after=${id(after)}` : ""}`, { signal });
  return { ...raw, items: normalizeCourseList(raw.items) };
}

export async function getCourse(courseId: string, signal?: AbortSignal): Promise<Course> {
  const course = normalizeCourse(await request<unknown>(coursePath(courseId), { signal }));
  if (!course) throw new ApiError("课程数据异常：缺少课程编号，请稍后重试。", 200);
  if (course.id !== courseId) throw new ApiError("课程数据与当前地址不匹配，请刷新后重试。", 200);
  return course;
}

export async function getCourseGeneration(requestId: string, signal?: AbortSignal): Promise<Course> {
  const course = normalizeCourse(await request<unknown>(`/courses/generation/${id(requestId)}`, { signal }));
  if (!course) throw new ApiError("生成结果数据异常，请使用原请求重试。", 200);
  return course;
}

/** 大纲与课时内容由 LLM 生成，可能耗时 1–2 分钟；调用方可传 signal 取消等待。 */
export async function generateCourse(input: CourseGenerateInput, signal?: AbortSignal): Promise<Course> {
  const course = normalizeCourse(await request<unknown>("/courses/generate", { ...json("POST", input), signal }));
  if (!course) throw new ApiError("课程生成失败：服务未返回课程信息，请稍后重试。", 200);
  return course;
}

export async function startCourseLesson(courseId: string, lessonId: string, expectedVersion?: number): Promise<CourseLessonState> {
  return normalizeLessonState(
    await request<unknown>(`${coursePath(courseId)}/lessons/${id(lessonId)}/start`, json("POST", { expected_version: expectedVersion })),
  );
}

export async function completeCourseLesson(courseId: string, lessonId: string, score?: number, selfCompleted = false, expectedVersion?: number): Promise<CourseLessonState> {
  return normalizeLessonState(
    await request<unknown>(
      `${coursePath(courseId)}/lessons/${id(lessonId)}/complete`,
      json("POST", { score, self_completed: selfCompleted, expected_version: expectedVersion }),
    ),
  );
}

/** 生成随堂练习：返回可直接作答的 Quiz；若后端只回 quiz_id，则再取一次题目。 */
export async function generateCourseExercise(courseId: string, lessonId: string, regenerate = false, expectedQuizId?: string): Promise<Quiz> {
  const exercise = normalizeExercise(
    await request<unknown>(`${coursePath(courseId)}/lessons/${id(lessonId)}/exercise`, json("POST", { regenerate, expected_quiz_id: expectedQuizId })),
  );
  if (!exercise) throw new ApiError("练习生成失败：服务未返回题目，请稍后重试。", 200);
  let quiz = exercise.quiz;
  if (!quiz && exercise.quiz_id) quiz = await request<Quiz>(`/quizzes/${id(exercise.quiz_id)}`);
  if (!quiz || !quiz.questions.length) throw new ApiError("练习生成失败：服务未返回题目，请稍后重试。", 200);
  if (!quiz.id) throw new ApiError("练习已生成，但缺少试卷编号，无法提交判分，请重新生成。", 200);
  return quiz;
}

export async function getCourseProgress(courseId: string): Promise<CourseProgress> {
  return request<CourseProgress>(`${coursePath(courseId)}/progress`);
}

/**
 * 以本节课为范围向 AI 提问，复用对话的 SSE 协议。
 * 服务不支持流式（404/405/501、非 SSE、环境不支持）时抛 StreamUnsupportedError，调用方回退非流式。
 */
export async function streamCourseTutor(
  courseId: string,
  body: CourseTutorInput,
  handlers: ChatStreamHandlers = {},
  signal?: AbortSignal,
): Promise<ChatStreamResult> {
  if (typeof fetch !== "function" || typeof ReadableStream === "undefined" || typeof TextDecoder === "undefined") {
    throw new StreamUnsupportedError();
  }
  let response: Response;
  try {
    response = await fetch(`/api${coursePath(courseId)}/tutor`, {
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
    let detail = `请求失败（${response.status}）`;
    try {
      const data: unknown = await response.json();
      if (data && typeof data === "object" && "detail" in data && typeof data.detail === "string") detail = data.detail;
    } catch {
      // 错误体不是 JSON 时保留状态码文案。
    }
    throw new ApiError(detail, response.status);
  }
  const contentType = (response.headers.get("content-type") ?? "").toLowerCase();
  if (!response.body || !contentType.includes("text/event-stream")) {
    void response.body?.cancel().catch(() => {});
    throw new StreamUnsupportedError();
  }
  return consumeEventStream(response, handlers, signal, { requireMessageId: false, allowEofWithContent: true });
}

function extractTutorReply(payload: Record<string, unknown>): CourseTutorReply {
  const pick = (value: unknown): string => (typeof value === "string" ? value : "");
  const nested = payload.message && typeof payload.message === "object" && !Array.isArray(payload.message)
    ? payload.message as Record<string, unknown>
    : null;
  const answer = pick(payload.answer) || pick(payload.content) || (nested ? pick(nested.content) : "");
  if (!answer.trim()) throw new ApiError("AI 暂时没有给出回答，请稍后重试。", 200);
  return {
    answer,
    citations: Array.isArray(payload.citations) ? normalizeCitations(payload.citations) : [],
  };
}

/** 服务端即使忽略 stream=false 仍返回 SSE 时，按整段文本取出完整回答。 */
function parseTutorStreamText(raw: string): CourseTutorReply {
  let content = "";
  let citations: Citation[] = [];
  let errorDetail = "";
  let event = "message";
  let dataLines: string[] = [];
  const dispatch = () => {
    if (dataLines.length) {
      const text = dataLines.join("\n").trim();
      let data: Record<string, unknown> = {};
      if (text) {
        try {
          const parsed: unknown = JSON.parse(text);
          if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) data = parsed as Record<string, unknown>;
        } catch {
          // 非法数据行忽略，不影响已解析内容。
        }
      }
      if (event === "delta" && typeof data.text === "string") content += data.text;
      else if (event === "citations" && Array.isArray(data.citations)) citations = normalizeCitations(data.citations);
      else if (event === "error") {
        errorDetail = typeof data.detail === "string" && data.detail.trim() ? data.detail : "课程答疑失败，请稍后重试。";
      } else if (event === "message" && typeof data.answer === "string") content += data.answer;
    }
    event = "message";
    dataLines = [];
  };
  for (const line of raw.split(/\r?\n/)) {
    if (line === "") {
      dispatch();
      continue;
    }
    if (line.startsWith(":")) continue;
    const colon = line.indexOf(":");
    const field = colon === -1 ? line : line.slice(0, colon);
    let value = colon === -1 ? "" : line.slice(colon + 1);
    if (value.startsWith(" ")) value = value.slice(1);
    if (field === "event") event = value;
    else if (field === "data") dataLines.push(value);
  }
  dispatch();
  if (errorDetail) throw new ApiError(errorDetail, 200);
  if (!content.trim()) throw new ApiError("AI 暂时没有给出回答，请稍后重试。", 200);
  return { answer: content, citations };
}

/**
 * 非流式回退：同一路径带 stream=false 再请求一次。
 * 兼容服务端返回 JSON（CourseTutorOut）或仍返回 SSE 两种情况。
 */
export async function generateLessonBlocks(courseId: string, lessonId: string): Promise<{ id: string; title: string; order_index: number; has_teaching: boolean }[]> {
  return request(`${coursePath(courseId)}/lessons/${id(lessonId)}/blocks`, json("POST"));
}

export async function courseTutor(courseId: string, body: CourseTutorInput, signal?: AbortSignal): Promise<CourseTutorReply> {
  if (typeof fetch !== "function") throw new ApiError("当前浏览器不支持该功能，请更换浏览器。", 0);
  let response: Response;
  try {
    response = await fetch(`/api${coursePath(courseId)}/tutor`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "text/event-stream, application/json" },
      body: JSON.stringify({ ...body, stream: false }),
      signal,
    });
  } catch (cause) {
    if (signal?.aborted || (cause instanceof Error && cause.name === "AbortError")) throw cause;
    throw new ApiError("无法连接后端，请检查服务是否已启动。", 0);
  }
  if (!response.ok) {
    let detail = `请求失败（${response.status}）`;
    try {
      const data: unknown = await response.json();
      if (data && typeof data === "object" && "detail" in data && typeof data.detail === "string") detail = data.detail;
    } catch {
      // 错误体不是 JSON 时保留状态码文案。
    }
    throw new ApiError(detail, response.status);
  }
  const text = await response.text();
  const contentType = (response.headers.get("content-type") ?? "").toLowerCase();
  if (contentType.includes("text/event-stream")) return parseTutorStreamText(text);
  let payload: Record<string, unknown> = {};
  try {
    const parsed: unknown = JSON.parse(text);
    if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) payload = parsed as Record<string, unknown>;
  } catch {
    throw new ApiError("服务响应异常：无法解析回答内容，请稍后重试。", response.status);
  }
  return extractTutorReply(payload);
}

type WritingTaskInput = Pick<WritingTask, "type" | "level" | "prompt"> & Partial<Pick<WritingTask, "direction">>;
type WritingInput = { content: string; image_document_id?: string | null } & ({ task_id: string } | WritingTaskInput);
async function writingRequest<T>(path: string, body: unknown, timeout: number): Promise<T> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeout);
  try {
    return await request<T>(path, { ...json("POST", body), signal: controller.signal });
  } catch (error) {
    if (controller.signal.aborted) throw new ApiError("请求超时，请稍后重试；作答内容已保留。", 408);
    throw error;
  } finally { clearTimeout(timer); }
}
export async function paperRequest<T>(path: string, body: unknown, timeout = 100000): Promise<T> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeout);
  try {
    return await request<T>(path, { ...json("POST", body), signal: controller.signal });
  } catch (error) {
    if (controller.signal.aborted) throw new ApiError("论文处理超时，请稍后重试，或先上传 PDF 后再分析。", 408);
    throw error;
  } finally { clearTimeout(timer); }
}
export const documentRawUrl = (key: string) => `/api/documents/${id(key)}/raw`;
export const archiveMarkdownUrl = (key: string) => `/api/archive/jobs/${id(key)}/markdown`;
export const startSubjectArchive = (subjectId: string, maxBatches?: number) =>
  request<ArchiveJob>(`/subjects/${id(subjectId)}/archive`, json("POST", maxBatches === undefined ? {} : { max_batches: maxBatches }));
export const getArchiveJob = (jobId: string) => request<ArchiveJob>(`/archive/jobs/${id(jobId)}`);
export const listSubjectArchives = (subjectId: string) => request<ArchiveJob[]>(`/subjects/${id(subjectId)}/archives`);
export const deleteArchiveJob = (jobId: string) => remove(`/archive/jobs/${id(jobId)}`);
export const ocrPreview = (file: File): Promise<OcrPreview> => {
  const body = new FormData();
  body.append("file", file);
  return request<OcrPreview>("/ocr/preview", { method: "POST", body });
};
type SubjectInput = Pick<Subject, "name"> & Partial<Pick<Subject, "description" | "color" | "icon">>;
type KpInput = Pick<KnowledgePoint, "name"> & Partial<Pick<KnowledgePoint, "summary" | "detail" | "importance" | "subject_id">>;
export type KnowledgeSort = "mastery" | "importance" | "recent";
export const listDocuments = (params: { q?: string; tag?: string; subjectId?: string } = {}) => {
  const query = new URLSearchParams();
  if (params.q) query.set("q", params.q);
  if (params.tag) query.set("tag", params.tag);
  if (params.subjectId) query.set("subject_id", params.subjectId);
  return request<Document[]>(`/documents?${query}`);
};
export async function documentContent(id: string): Promise<{ text: string; char_count: number; chunk_count: number; truncated: boolean; source_type: string; filename: string | null }> {
  return request(`/documents/${id}/content`);
}

/* ---------------- B2：错题三态 / 每日计划 归一化 ---------------- *
 * 接口由后端并行实现，前端只依赖契约字段；缺失字段保留 undefined，
 * 未知结构尽量降级成可渲染对象，不因单个字段缺失打断整页。 */

function asRecord(value: unknown): Record<string, unknown> | null {
  return value && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : null;
}

function textValue(value: unknown): string | null {
  return typeof value === "string" && value.trim() ? value : null;
}

function numberValue(value: unknown): number | null {
  const number = typeof value === "number" ? value : typeof value === "string" ? Number(value) : Number.NaN;
  return Number.isFinite(number) ? number : null;
}

function booleanValue(value: unknown): boolean | null {
  return typeof value === "boolean" ? value : null;
}

function stringList(value: unknown): string[] | undefined {
  if (!Array.isArray(value)) return undefined;
  return value.filter((item): item is string => typeof item === "string" && item.trim().length > 0);
}

function normalizeSourceRef(value: unknown): SourceRef | null {
  const record = asRecord(value);
  if (!record) return null;
  const source: SourceRef = {
    doc_id: textValue(record.doc_id),
    doc_title: textValue(record.doc_title) ?? textValue(record.document_title),
    chunk_id: textValue(record.chunk_id),
    page_no: numberValue(record.page_no),
    url: textValue(record.url) ?? textValue(record.href),
    label: textValue(record.label),
  };
  return Object.values(source).some((item) => item !== null && item !== undefined) ? source : null;
}

function normalizeAttemptRef(value: unknown): AttemptRef | null {
  const record = asRecord(value);
  if (!record) return null;
  const ref: AttemptRef = {
    kind: textValue(record.kind),
    id: textValue(record.id),
    question_key: textValue(record.question_key),
  };
  return ref.kind || ref.id ? ref : null;
}

function normalizeMistakeTransition(value: unknown): MistakeTransition | null {
  const record = asRecord(value);
  if (!record) return null;
  return {
    id: textValue(record.id),
    from: textValue(record.from) ?? textValue(record.from_status),
    to: textValue(record.to),
    at: textValue(record.at) ?? textValue(record.created_at),
    created_at: textValue(record.created_at),
    cause: textValue(record.cause),
    fix: textValue(record.fix),
    note: textValue(record.note),
    rejection_reason: textValue(record.rejection_reason),
  };
}

function normalizeMistakeState(value: unknown, fallbackId = ""): MistakeState | null {
  const record = asRecord(value);
  if (!record) return null;
  const id = textValue(record.id) ?? textValue(record.item_key) ?? fallbackId;
  if (!id) return null;
  const snapshotRecord = asRecord(record.origin_snapshot);
  const snapshot = snapshotRecord ? {
    stem: textValue(snapshotRecord.stem),
    answer: textValue(snapshotRecord.answer),
    reference_answer: textValue(snapshotRecord.reference_answer),
    explanation: textValue(snapshotRecord.explanation),
    graded: booleanValue(snapshotRecord.graded),
    correct: booleanValue(snapshotRecord.correct),
    independent: booleanValue(snapshotRecord.independent),
    source: textValue(snapshotRecord.source),
    occurred_at: textValue(snapshotRecord.occurred_at),
    attempt_key: textValue(snapshotRecord.attempt_key),
  } : null;
  const transitions = Array.isArray(record.transitions)
    ? record.transitions.map(normalizeMistakeTransition).filter((item): item is MistakeTransition => item !== null)
    : undefined;
  return {
    id,
    item_key: textValue(record.item_key) ?? undefined,
    status: textValue(record.status) ?? undefined,
    question_id: textValue(record.question_id),
    block_id: textValue(record.block_id),
    question_key: textValue(record.question_key),
    subject_id: textValue(record.subject_id),
    subject_name: textValue(record.subject_name),
    point_ids: stringList(record.point_ids),
    point_names: stringList(record.point_names),
    stem: textValue(record.stem),
    cause: textValue(record.cause),
    fix: textValue(record.fix),
    cycle: numberValue(record.cycle),
    version: numberValue(record.version),
    origin_ref: normalizeAttemptRef(record.origin_ref),
    last_attempt_ref: normalizeAttemptRef(record.last_attempt_ref),
    last_wrong_ref: normalizeAttemptRef(record.last_wrong_ref),
    last_wrong_at: textValue(record.last_wrong_at),
    source: normalizeSourceRef(record.source),
    origin_snapshot: snapshot,
    corrected_at: textValue(record.corrected_at),
    redo_at: textValue(record.redo_at),
    redone_at: textValue(record.redone_at),
    calibration_reason: textValue(record.calibration_reason),
    transitions,
    created_at: textValue(record.created_at),
    updated_at: textValue(record.updated_at),
  };
}

function normalizeMistakeList(value: unknown): MistakeStateList {
  if (Array.isArray(value)) {
    const items = value.map((item) => normalizeMistakeState(item)).filter((item): item is MistakeState => item !== null);
    return { items, total: items.length };
  }
  const record = asRecord(value);
  const rows = Array.isArray(record?.items) ? record.items
    : Array.isArray(record?.mistakes) ? record.mistakes
    : [];
  const items = rows.map((item) => normalizeMistakeState(item)).filter((item): item is MistakeState => item !== null);
  return { items, total: numberValue(record?.total) ?? items.length };
}

function normalizeDailyPlanTask(value: unknown): DailyPlanTask | null {
  const record = asRecord(value);
  if (!record) return null;
  const id = textValue(record.id) ?? textValue(record.task_id);
  if (!id) return null;
  const rawKind = textValue(record.kind);
  const kind: DailyPlanTask["kind"] = rawKind === "watch" || rawKind === "practice" || rawKind === "review" || rawKind === "redo"
    ? rawKind
    : "practice";
  const refs = Array.isArray(record.question_refs)
    ? record.question_refs.map(normalizeAttemptRef).filter((item): item is AttemptRef => item !== null)
    : undefined;
  return {
    id,
    kind,
    pair_id: textValue(record.pair_id),
    reason: textValue(record.reason),
    source: normalizeSourceRef(record.source),
    target_point: textValue(record.target_point) ?? textValue(record.target_point_id),
    target_point_name: textValue(record.target_point_name) ?? textValue(record.point_name),
    point_name: textValue(record.point_name),
    minutes: numberValue(record.minutes),
    course_id: textValue(record.course_id),
    lesson_id: textValue(record.lesson_id),
    block_id: textValue(record.block_id),
    subject_id: textValue(record.subject_id),
    question_refs: refs,
    level: textValue(record.level),
    due_at: textValue(record.due_at),
    prerequisite_point_ids: stringList(record.prerequisite_point_ids),
    task_token: textValue(record.task_token),
    status: textValue(record.status) ?? undefined,
    completed: booleanValue(record.completed) ?? undefined,
    stage: textValue(record.stage),
    current_stage: textValue(record.current_stage),
    target_stage: textValue(record.target_stage),
    stage_warning: typeof record.stage_warning === "string" || typeof record.stage_warning === "boolean" ? record.stage_warning : null,
    over_stage: booleanValue(record.over_stage),
    stage_exceeded: booleanValue(record.stage_exceeded),
    completed_minutes: numberValue(record.completed_minutes),
  };
}

function normalizeDailyPlan(value: unknown): DailyPlan {
  const record = asRecord(value) ?? {};
  const wrapped = asRecord(record.plan) ?? record;
  const rows = Array.isArray(wrapped.tasks) ? wrapped.tasks
    : Array.isArray(wrapped.items) ? wrapped.items
    : [];
  const tasks = rows.map(normalizeDailyPlanTask).filter((item): item is DailyPlanTask => item !== null);
  const deferredRows = Array.isArray(wrapped.deferred) ? wrapped.deferred : [];
  const deferred = deferredRows.map((row) => {
    const item = asRecord(row);
    if (!item) return null;
    return {
      candidate_id: textValue(item.candidate_id),
      reason_code: textValue(item.reason_code),
      required_minutes: numberValue(item.required_minutes),
      reason: textValue(item.reason),
    };
  }).filter((item): item is NonNullable<typeof item> => item !== null);
  return {
    day: textValue(wrapped.day),
    timezone: textValue(wrapped.timezone),
    minutes_budget: numberValue(wrapped.minutes_budget),
    total_minutes: numberValue(wrapped.total_minutes),
    completed_minutes: numberValue(wrapped.completed_minutes),
    remaining_minutes: numberValue(wrapped.remaining_minutes),
    tasks,
    deferred,
  };
}

export const api = {
  learningWeeklyReport: (subjectId?: string, signal?: AbortSignal) => {
    const query = new URLSearchParams();
    if (subjectId) query.set("subject_id", subjectId);
    return request<LearningWeeklyReport>(`/learning/insights/weekly-report?${query}`, { signal });
  },
  learningSuggest: (signal?: AbortSignal) => request<{ suggestion: LearningSuggestion | null }>("/learning/suggest", { signal }),
  /** B2：只读预览每日计划；reason/source/minutes 由服务端调度生成。 */
  learningPlan: async (params: { day?: string; subjectId?: string; courseId?: string } = {}, signal?: AbortSignal) => {
    const query = new URLSearchParams();
    if (params.day) query.set("day", params.day);
    if (params.subjectId) query.set("subject_id", params.subjectId);
    if (params.courseId) query.set("course_id", params.courseId);
    const suffix = query.toString();
    return normalizeDailyPlan(await request<unknown>(`/learning/plan${suffix ? `?${suffix}` : ""}`, { signal }));
  },
  /** B2：错题三态列表。筛选交给页面本地完成，便于同时显示三态计数。 */
  listMistakeStates: async (params: { status?: MistakeStatus; subjectId?: string; offset?: number; limit?: number } = {}, signal?: AbortSignal) => {
    const query = new URLSearchParams();
    if (params.status) query.set("status", params.status);
    if (params.subjectId) query.set("subject_id", params.subjectId);
    if (params.offset !== undefined) query.set("offset", String(params.offset));
    query.set("limit", String(params.limit ?? 200));
    return normalizeMistakeList(await request<unknown>(`/mistakes?${query}`, { signal }));
  },
  getMistakeState: async (key: string, signal?: AbortSignal) => {
    const mistake = normalizeMistakeState(await request<unknown>(`/mistakes/${id(key)}`, { signal }), key);
    if (!mistake) throw new ApiError("错题详情返回格式异常，请稍后重试。", 200);
    return mistake;
  },
  correctMistake: async (key: string, body: MistakeCorrectionInput): Promise<MistakeCorrectionResult> => {
    const data = asRecord(await request<unknown>(`/mistakes/${id(key)}/correction`, json("POST", body)));
    const mistake = normalizeMistakeState(data?.mistake ?? data, key);
    if (!mistake) throw new ApiError("订正结果返回格式异常，请稍后重试。", 200);
    return { mistake, transition_id: textValue(data?.transition_id) };
  },
  verifyMistakeRedo: async (key: string, body: MistakeRedoVerificationInput): Promise<MistakeRedoVerificationResult> => {
    const data = asRecord(await request<unknown>(`/mistakes/${id(key)}/redo-verification`, json("POST", body)));
    const mistake = normalizeMistakeState(data?.mistake ?? data, key);
    if (!mistake) throw new ApiError("复做核验结果返回格式异常，请稍后重试。", 200);
    return {
      mistake,
      verified: data?.verified === true,
      rejection_reason: textValue(data?.rejection_reason),
      evidence_ids: stringList(data?.evidence_ids),
    };
  },
  learningReport: (subjectId: string, since: string, until: string, signal?: AbortSignal) => {
    const query = new URLSearchParams({ subject_id: subjectId, since, until });
    return request<LearningReport>(`/learning/report?${query}`, { signal });
  },
  learningReportPdf: async (subjectId: string, since: string, until: string, signal?: AbortSignal) => {
    const query = new URLSearchParams({ subject_id: subjectId, since, until });
    let response: Response;
    try {
      response = await fetch(`/api/learning/report.pdf?${query}`, { signal });
    } catch (cause) {
      if (signal?.aborted || (cause instanceof Error && cause.name === "AbortError")) throw cause;
      throw new ApiError("无法连接后端，请检查服务是否已启动。", 0);
    }
    if (!response.ok) {
      const data: unknown = await response.json().catch(() => null);
      const detail = data && typeof data === "object" && "detail" in data && typeof data.detail === "string"
        ? data.detail : `报告导出失败（${response.status}），请重试。`;
      throw new ApiError(detail, response.status);
    }
    const contentType = response.headers.get("Content-Type")?.split(";")[0].trim();
    const fallback = contentType === "text/html" && response.headers.get("X-Export-Fallback") === "html";
    if (contentType !== "application/pdf" && !fallback) {
      throw new ApiError("报告导出失败：服务返回了未知文件格式。", response.status);
    }
    return { blob: await response.blob(), extension: fallback ? "html" as const : "pdf" as const };
  },
  goodQuestions: (category?: GoodQuestionCategory, subjectId?: string) => {
    const params = new URLSearchParams();
    if (category) params.set("category", category);
    if (subjectId) params.set("subject_id", subjectId);
    return request<GoodQuestion[]>(`/good-questions?${params}`);
  },
  scanGoodQuestions: () => request<GoodQuestionScan>("/good-questions/scan", json("POST")),
  acceptGoodQuestion: (key: string) => request<GoodQuestion>(`/good-questions/${id(key)}/accept`, json("POST")),
  rejectGoodQuestion: (key: string) => request<GoodQuestion>(`/good-questions/${id(key)}/reject`, json("POST")),
  listPaperAnalyses: (offset = 0) => request<{ items: PaperAnalysis[]; total: number }>(`/papers?limit=100&offset=${offset}`),
  comparePapers: (analysisIds: string[]) => paperRequest<PaperComparison>("/papers/compare", { paper_analysis_ids: analysisIds, save_as_note: false }, 130000),
  paperComparison: (key: string) => request<PaperComparison>(`/papers/comparisons/${id(key)}`),
  saveComparisonNote: (key: string, subjectId: string) => request<{ comparison_id: string; note_document_id: string; subject_id: string | null }>(`/papers/comparisons/${id(key)}/note`, json("POST", { subject_id: subjectId })),
  analyzePaper: (body: { document_id: string } | { url: string }) => paperRequest<PaperAnalysis>("/papers/analyze", body),
  paperAnalysis: (key: string) => request<PaperAnalysis>(`/papers/${id(key)}`),
  paperChecks: (key: string, count: number, saveAsQuiz = false) => paperRequest<PaperChecks>(`/papers/${id(key)}/questions`, { count, save_as_quiz: saveAsQuiz }),
  today: () => request<TodaySummary>("/today"),
  completeTodayKnowledge: (key: string) => request<{ ok: boolean }>(`/today/knowledge/${id(key)}/complete`, json("POST")),
  todayQuote: (category?: QuoteCategoryFilter) => request<TodayQuote>(`/quotes/today${category ? `?${new URLSearchParams({ category })}` : ""}`),
  favoriteQuote: (quoteId: string) => request<QuoteFavoriteResult>(`/quotes/${id(quoteId)}/favorite`, json("POST")),
  unfavoriteQuote: (quoteId: string) => request<QuoteFavoriteResult>(`/quotes/${id(quoteId)}/favorite`, json("DELETE")),
  quotePreferences: () => request<QuotePreferences>("/quotes/preferences"),
  updateQuotePreferences: (body: Partial<QuotePreferences>) => request<QuotePreferences>("/quotes/preferences", json("PUT", body)),
  listPacks: () => request<KnowledgePack[]>("/packs"),
  previewPack: (key: string) => request<PackPreview>(`/packs/${id(key)}/preview`),
  installPack: (key: string, subjectId: string | null) => request<PackInstallResult>(`/packs/${id(key)}/install`, json("POST", { subject_id: subjectId })),
  startSubjectArchive, getArchiveJob, listSubjectArchives, deleteArchiveJob, archiveMarkdownUrl,
  listChapters: (subjectId?: string) => request<Chapter[]>(`/chapters${subjectId ? `?${new URLSearchParams({ subject_id: subjectId })}` : ""}`),
  createChapter: (body: { subject_id: string; name: string }) => request<Chapter>("/chapters", json("POST", body)),
  updateChapter: (key: string, body: { name?: string; order_index?: number }) => request<Chapter>(`/chapters/${id(key)}`, json("PATCH", body)),
  deleteChapter: (key: string) => remove(`/chapters/${id(key)}`),
  classifyText: (body: { text: string; hint: "document" | "question" | "image" }) => request<Classification>("/classify", json("POST", body)),
  updateQuestion: (key: string, body: Partial<ClassificationSelection>) => request<Question>(`/questions/${id(key)}`, json("PATCH", body)),
  generateWritingTask: (body: { type: WritingType; level: WritingLevel; topic?: string }) => writingRequest<WritingTask>("/writing/tasks/generate", body, 60000),
  createWritingTask: (body: WritingTaskInput) => request<WritingTask>("/writing/tasks", json("POST", body)),
  listWritingTasks: (params: { type?: WritingType; level?: WritingLevel; limit?: number } = {}) => {
    const query = new URLSearchParams();
    Object.entries(params).forEach(([key, value]) => { if (value !== undefined) query.set(key, String(value)); });
    return request<WritingTask[]>(`/writing/tasks?${query}`);
  },
  submitWriting: (body: WritingInput) => writingRequest<WritingReport>("/writing/submissions", body, 120000),
  listWritingSubmissions: (limit = 20, taskId?: string) => request<WritingSubmission[]>(`/writing/submissions?${new URLSearchParams({ limit: String(limit), ...(taskId ? { task_id: taskId } : {}) })}`),
  getWritingSubmission: (key: string) => request<WritingReport>(`/writing/submissions/${id(key)}`),
  writingStats: () => request<WritingStats>("/writing/stats"),
  searchWords: async (q: string, limit = 20) => {
    const data = await request<{ local: WordEntry[]; source: string }>(`/words/search?${new URLSearchParams({ q, limit: String(limit) })}`);
    return { ...data, local: Array.isArray(data.local) ? data.local.map(normalizeWordEntry) : [] };
  },
  getWord: async (word: string) => normalizeWordEntry(await request<WordEntry>(`/words/${id(word)}`)),
  lookupWord: async (word: string) => {
    const data = await request<WordLookupResult>("/words/lookup", json("POST", { word }));
    return { ...data, local: data.local ? normalizeWordEntry(data.local) : null, web: Array.isArray(data.web) ? data.web : [] };
  },
  listWordbook: async (params: { status?: UserWord["status"]; due?: boolean; word?: string } = {}) => {
    const query = new URLSearchParams();
    if (params.word) query.set("word", params.word);
    if (params.status) query.set("status", params.status);
    if (params.due !== undefined) query.set("due", String(params.due));
    const data = await request<UserWord[]>(`/wordbook?${query}`);
    return Array.isArray(data) ? data.map(normalizeUserWord) : [];
  },
  addWordbook: async (word: string) => normalizeUserWord(await request<UserWord>("/wordbook", json("POST", { word }))),
  removeWordbook: (word: string) => remove(`/wordbook/${id(word)}`),
  reviewWord: (word: string, result: "known" | "fuzzy" | "forgot") => request<WordReviewResult>(`/wordbook/${id(word)}/review`, json("POST", { result })),
  wordbookStats: () => request<WordbookStats>("/wordbook/stats"),
  wordbookToday: async (newLimit = 10, reviewLimit = 20) => {
    const data = await request<TodayWord[]>(`/wordbook/today?${new URLSearchParams({ new: String(newLimit), review: String(reviewLimit) })}`);
    return (Array.isArray(data) ? data : []).map((item) => ({
      ...item,
      word: normalizeWordEntry(item.word),
      user_word: item.user_word ? normalizeUserWord(item.user_word) : null,
    }));
  },
  generateWordExamples: async (word: string) => {
    const data = await request<{ word?: unknown; examples?: unknown; cached?: unknown }>(`/words/${id(word)}/examples`, json("POST", {}));
    return {
      word: typeof data.word === "string" && data.word.trim() ? data.word : word,
      examples: normalizeWordExamples(data.examples),
      cached: data.cached === true,
    } satisfies WordExamplesResult;
  },
  getMasteryMap: (subjectId?: string) => request<MasteryMap>(`/mastery/map${subjectId ? `?${new URLSearchParams({ subject_id: subjectId })}` : ""}`),
  listKnowledgePoints: (params: { q?: string; subject_id?: string; sort?: KnowledgeSort; status?: MasteryStatus } = {}) => {
    const query = new URLSearchParams();
    Object.entries(params).forEach(([key, value]) => { if (value) query.set(key, value); });
    return request<KnowledgePoint[]>(`/knowledge-points?${query}`);
  },
  getKnowledgePoint: (key: string) => request<KpDetail>(`/knowledge-points/${id(key)}`),
  knowledgeEvidence: (key: string) => request<KnowledgeEvidence[]>(`/knowledge-points/${id(key)}/evidence`),
  explainKnowledgePoint: (key: string, body: ExplainAnchors) => request<ExplainResult>(`/knowledge-points/${id(key)}/explain`, json("POST", body)),
  recomputeKnowledgePoint: (key: string) => request<{ knowledge_point_id: string; understanding_status: UnderstandingStatus; score: number; independent_correct_count: number; evidence_count: number }>(`/knowledge-points/${id(key)}/recompute`, json("POST")),
  createKp: (body: KpInput) => request<KnowledgePoint>("/knowledge-points", json("POST", body)),
  updateKp: (key: string, body: Partial<KpInput>) => request<KnowledgePoint>(`/knowledge-points/${id(key)}`, json("PATCH", body)),
  deleteKp: (key: string) => remove(`/knowledge-points/${id(key)}`),
  getDocumentSummary: (key: string) => request<DocumentSummary>(`/documents/${id(key)}/summary`),
  summarizeDocument: (key: string) => request<{ document_id: string; summary: string; knowledge_points: KnowledgePoint[]; elapsed_ms: number }>(`/documents/${id(key)}/summarize`, json("POST")),
  createMistake: (body: MistakeInput) => request<MistakeResult>("/mistakes", json("POST", body)),
  getCramToday: (limit?: number) => request<CramToday>(`/cram/today${limit === undefined ? "" : `?limit=${limit}`}`),
  courses: listCourses,
  coursePage: listCoursePage,
  courseGeneration: getCourseGeneration,
  course: getCourse,
  generateCourse,
  startLesson: startCourseLesson,
  completeLesson: completeCourseLesson,
  lessonExercise: generateCourseExercise,
  courseProgress: getCourseProgress,
  courseTutor,
  learningStart: (subjectId: string, courseId?: string, lessonId?: string) => {
    const query = new URLSearchParams({ subject_id: subjectId });
    if (courseId) query.set("course_id", courseId);
    if (lessonId) query.set("lesson_id", lessonId);
    return request<LearningStart>(`/learning/start?${query}`);
  },
  learningTeach: (blockId: string, depth?: LearningDepth, style: LearningStyle = "default") =>
    request<LearningTeach>(`/learning/blocks/${id(blockId)}/teach`, json("POST", { depth, style })),
  learningCheckpointAnswer: (blockId: string, checkpointId: string, answer: string) =>
    request<LearningCheckpointResult>(
      `/learning/blocks/${id(blockId)}/checkpoint/answer`,
      json("POST", { checkpoint_id: checkpointId, answer }),
    ),
  learningBlock: (blockId: string) =>
    request<LearningBlockDetail>(`/learning/blocks/${id(blockId)}`),
  learningSubmit: async (blockId: string, body: LearningSubmitInput) => {
    const result = await request<LearningSubmitResult>(`/learning/blocks/${id(blockId)}/submit`, json("POST", body));
    // 错题自动排复测：判分返回答错且题目可关联时，异步排一条 3 天后的复测。
    // 失败不影响本次作答，后端按来源题+知识点幂等，重复答错只保留一条排期。
    if (result.correct === false && body.question_id) {
      void request<RetentionScheduleResult>("/retention/from-wrong", json("POST", {
        block_id: blockId, question_id: body.question_id,
      })).catch(() => undefined);
    }
    return result;
  },
  search: (q: string, signal?: AbortSignal) =>
    request<{ results: SearchResult[] }>(`/search?${new URLSearchParams({ q })}`, { signal }),
  learningEvents: (subjectId: string, limit = 50, filters: LearningEventFilters = {}) => {
    const query = new URLSearchParams({ subject_id: subjectId, limit: String(limit) });
    for (const [key, value] of Object.entries(filters)) {
      if (Array.isArray(value)) value.forEach(item => query.append(key, item));
      else if (value !== undefined && value !== "") query.set(key, String(value));
    }
    return request<LearningEventsPage>(`/learning/events?${query}`);
  },
  recordLearningLecture: (subjectId: string, blockId: string, title: string) =>
    request<LearningEvent>("/learning/events", json("POST", {
      subject_id: subjectId, kind: "lecture", block_id: blockId, detail: { title },
    })),
  learningSummarize: (subjectId: string, since?: string, auto = false) =>
    request<LearningSummarizeResult>(
      "/learning/summarize",
      json("POST", { subject_id: subjectId, ...(since ? { since } : {}), auto }),
    ),
  learningDrafts: (subjectId: string, status: LearningDraftStatus = "draft") =>
    request<LearningDraft[]>(`/learning/drafts?${new URLSearchParams({ subject_id: subjectId, status })}`),
  confirmAllLearningDrafts: (subjectId: string) =>
    request<LearningDraftsConfirmation>("/learning/drafts/confirm-all", json("POST", { subject_id: subjectId })),
  confirmLearningDraft: (draftId: string) =>
    request<LearningDraftDecision>(`/learning/drafts/${id(draftId)}/confirm`, json("POST")),
  rejectLearningDraft: (draftId: string) =>
    request<LearningDraftDecision>(`/learning/drafts/${id(draftId)}/reject`, json("POST")),
  learningDailyInsight: (subjectId: string, day?: string) => {
    const query = new URLSearchParams({ subject_id: subjectId });
    if (day) query.set("day", day);
    return request<LearningDailyInsight>(`/learning/insights/daily?${query}`);
  },
  learningWeeklyInsight: (subjectId: string) =>
    request<LearningWeeklyInsight>(`/learning/insights/weekly?${new URLSearchParams({ subject_id: subjectId })}`),
  learningAssistant: (subjectId: string) =>
    request<LearningAssistant>(`/subjects/${id(subjectId)}/assistant`),
  updateLearningAssistant: (subjectId: string, body: Partial<Pick<LearningAssistant, "persona" | "style" | "contract">>) =>
    request<LearningAssistant>(`/subjects/${id(subjectId)}/assistant`, json("PUT", body)),
  listSubjects: async () => {
    const subjects = await request<Subject[]>("/subjects");
    registerSubjectColors(subjects);
    return subjects;
  },
  createSubject: (body: SubjectInput) => request<Subject>("/subjects", json("POST", body)),
  updateSubject: (key: string, body: Partial<SubjectInput>) => request<Subject>(`/subjects/${id(key)}`, json("PATCH", body)),
  deleteSubject: (key: string) => remove(`/subjects/${id(key)}`),
  listDocuments,
  getProfile: () => request<LearnerProfile>("/profile"),
  updateProfile: (body: LearnerProfile) => request<LearnerProfile>("/profile", json("PUT", body)),
  profileInsights: () => request<ProfileInsights>("/profile/insights"),
  health: () => request<Health>("/health"),
  stats: () => request<Stats>("/stats"),
  documents: (q = "", tag = "") => listDocuments({ q, tag }),
  document: (key: string) => request<DocumentDetail>(`/documents/${id(key)}`),
  upload: (file: File, tags = "", subjectId?: string, options: { chapter_id?: string; auto_classify?: boolean } = {}) => {
    const body = new FormData();
    body.append("file", file);
    body.append("tags", tags);
    if (options.auto_classify !== undefined) body.append("auto_classify", String(options.auto_classify));
    if (options.chapter_id) body.append("chapter_id", options.chapter_id);
    if (subjectId && subjectId !== "none") body.append("subject_id", subjectId);
    return request<Document>("/documents/upload", { method: "POST", body }).then(checkDocumentImport);
  },
  text: (title: string, text: string, tags: string[] = [], subjectId?: string, options: { chapter_id?: string; auto_classify?: boolean; source_url?: string } = {}) => request<Document>("/documents/text", json("POST", { title, text, tags, subject_id: subjectId, ...options })).then(checkDocumentImport),
  ingestUrl: (url: string, tags: string[] = [], subjectId?: string, options: { chapter_id?: string; auto_classify?: boolean } = {}) => request<Document>("/documents/ingest-url", json("POST", { url, tags, subject_id: subjectId, ...options })).then(checkDocumentImport),
  ingestArxiv: (pdf_url: string, title?: string, subjectId?: string) => request<Document>("/documents/ingest-arxiv", json("POST", { pdf_url, title, subject_id: subjectId })).then(checkDocumentImport),
  updateDocument: (key: string, { subjectId, ...body }: { title?: string; tags?: string[]; subjectId?: string | null } & Partial<ClassificationSelection>) =>
    request<Document>(`/documents/${id(key)}`, json("PATCH", { ...body, ...(subjectId === undefined ? {} : { subject_id: subjectId }) })),
  reindex: (key: string) => request<Document>(`/documents/${id(key)}/reindex`, json("POST")).then(checkDocumentImport),
  reparse: (key: string) => request<Document>(`/documents/${id(key)}/reparse`, json("POST")).then(checkDocumentImport),
  deleteDocument: (key: string) => remove(`/documents/${id(key)}`),
  sessions: () => request<ChatSession[]>("/chat/sessions"),
  createSession: (document_ids: string[] = [], title = "新对话") =>
    request<ChatSession>("/chat/sessions", json("POST", { title, document_ids })),
  session: (key: string) => request<ChatSession>(`/chat/sessions/${id(key)}`),
  messages: (key: string) => request<ChatMessage[]>(`/chat/sessions/${id(key)}/messages`),
  saveChatMessage: (sessionId: string, messageId: string, body: {
    target: "note" | "knowledge_point"; subject_id?: string; name?: string; knowledge_point_id?: string;
  }) => request<{ event_id: string; knowledge_point_id: string | null }>(
    `/chat/sessions/${id(sessionId)}/messages/${id(messageId)}/save`, json("POST", body),
  ),
  send: (key: string, content: string, document_ids: string[], webSearch: LegacyWebSearchMode = "off", mode?: ResearchMode, context?: ChatContext, signal?: AbortSignal) =>
    request<SendMessageResponse>(
      `/chat/sessions/${id(key)}/messages`,
      { ...json("POST", { content, document_ids, web_search: webSearch, ...(mode ? { mode } : {}), ...(context ? { context } : {}) } satisfies LegacySendMessageInput), signal },
    ),
  researchIngest: (body: ResearchIngestInput) => request<ResearchIngestResult>("/research/ingest", json("POST", body)),
  renameSession: (key: string, title: string) => request<ChatSession>(`/chat/sessions/${id(key)}`, json("PATCH", { title })),
  deleteSession: (key: string) => remove(`/chat/sessions/${id(key)}`),
  generateQuiz: (document_ids: string[], count: number, types: QuestionType[], difficulty: "easy" | "medium" | "hard") =>
    request<Quiz>("/quizzes/generate", json("POST", { document_ids, count, types, difficulty })),
  quizzes: (subjectId?: string) => request<QuizSummary[]>(subjectId ? `/quizzes?subject_id=${id(subjectId)}` : "/quizzes"),
  quiz: (key: string, signal?: AbortSignal) => request<Quiz>(`/quizzes/${id(key)}`, { signal }),
  submitQuiz: (key: string, answers: ({ question_id: string; answer: string } & EvidenceContext)[], source: "quiz" | "variant" = "quiz") =>
    request<QuizResult>(`/quizzes/${id(key)}/submit`, json("POST", { answers, source })),
  generateVariant: (quizId: string, questionId: string) =>
    request<QuestionVariant>(`/quizzes/${id(quizId)}/questions/${id(questionId)}/variant`, json("POST")),
  variant: (key: string) => request<QuestionVariant>(`/variants/${id(key)}`),
  quizAttemptAnswers: (key: string, attemptId: string) =>
    request<{ quiz_id: string; attempt_id: string; results: QuizResult["results"]; snapshot_available: boolean }>(`/quizzes/${id(key)}/attempts/${id(attemptId)}/answers`),
  correctQuizAnswer: (key: string, questionId: string, answer: string, reason?: string) =>
    request<Partial<QuizResult["results"][number]>>(`/quizzes/${id(key)}/questions/${id(questionId)}/answer-correction`, json("POST", { answer, reason })),
  deleteQuiz: (key: string) => remove(`/quizzes/${id(key)}`),
  reviewItems: async (due = true, limit = 50, itemId?: string, subjectId?: string, ignoreQuota = false, quota?: number) => {
    const items = await request<ReviewItem[]>(`/review/items?${new URLSearchParams({ due: String(due), limit: String(limit), ignore_quota: String(ignoreQuota), ...(itemId ? { item_id: itemId } : {}), ...(subjectId ? { subject_id: subjectId } : {}), ...(quota === undefined ? {} : { quota: String(quota) }) })}`);
    return items;
  },
  reviewStats: () => request<ReviewStats>("/review/stats"),
  reviewSubjects: () => request<ReviewSubject[]>("/review/subjects"),
  reviewHistory: (key: string) => request<ReviewHistory[]>(`/review/items/${id(key)}/history`),
  retentionSummary: (subjectId?: string, signal?: AbortSignal) => {
    const query = new URLSearchParams();
    if (subjectId) query.set("subject_id", subjectId);
    return request<RetentionSummary>(`/retention/summary?${query}`, { signal });
  },
  retentionDue: (subjectId?: string, signal?: AbortSignal) => {
    const query = new URLSearchParams();
    if (subjectId) query.set("subject_id", subjectId);
    return request<RetentionDueItem[]>(`/retention/due?${query}`, { signal });
  },
  answerRetention: (key: string, answer: string) =>
    request<RetentionAnswer>(`/retention/${id(key)}/answer`, json("POST", { answer })),
  /** 错题出现时调用：同一来源题+知识点只排一次 3 天后复测。 */
  retentionFromWrong: (body: RetentionScheduleInput) =>
    request<RetentionScheduleResult>("/retention/from-wrong", json("POST", body)),
  reviewQuota: (review_daily_quota: number) => request<{ review_daily_quota: number }>("/review/settings", json("PUT", { review_daily_quota })),
  deferReviews: (subject_id?: string) => request<{ ok: boolean }>("/review/defer", json("POST", { subject_id })),
  checkReview: (key: string, answer: string) => request<{ correct: boolean }>(`/review/items/${id(key)}/check`, json("POST", { answer })),
  attempt: async (key: string, answer: string, quality?: 5 | 3 | 1 | 0, evidence: EvidenceContext = {}) => {
    const result = await request<ReviewAttempt>(`/review/items/${id(key)}/attempt`, json("POST", { answer, ...(quality === undefined ? {} : { quality }), ...evidence }));
    return result;
  },
  deleteReview: (key: string) => remove(`/review/items/${id(key)}`),
  cards: (document_id = "") => request<Card[]>(`/cards?${new URLSearchParams({ document_id })}`),
  generateCards: (document_ids: string[], count: number) => request<Card[]>("/cards/generate", json("POST", { document_ids, count })),
  deleteCard: (key: string) => remove(`/cards/${id(key)}`),
  searchWeb: (query: string) => request<{ results: WebResult[] }>("/search/web", json("POST", { query, max_results: 5 })),
  searchArxiv: (query: string) => request<{ results: ArxivResult[] }>("/search/arxiv", json("POST", { query, max_results: 5 })),
};
