// API 客户端：courses 域。由 ../client（barrel）统一导出，勿从页面直接引用本文件。
import { ApiError, StreamUnsupportedError, consumeEventStream, id, json, normalizeCitations, remove, request } from "./core";
import type { ChatStreamHandlers, ChatStreamResult } from "./core";
import type {
  AttachMaterialOut,
  Citation,
  Course,
  CourseBlockRegenerateInput,
  CourseBootstrapInput,
  CourseBootstrapOut,
  CourseDiscussion,
  CourseGenerateInput,
  CourseGenerationRetryOut,
  CourseGenerationSnapshot,
  CourseLesson,
  CourseLessonState,
  CourseSpecDraft,
  CourseSpecDraftConfirmInput,
  CourseTutorInput,
  CourseTutorReply,
  Quiz,
  SlopeTransferAttemptIn,
  SlopeTransferAttemptOut,
  SlopeTransferKind,
  SlopeTransferStartOut,
} from "../types";
import {
  normalizeCourse,
  normalizeCourseList,
  normalizeCourseSpecDraft,
  normalizeExercise,
  normalizeGenerationSnapshot,
  normalizeLesson,
  normalizeLessonGeneration,
  normalizeLessonState,
} from "../../utils/courses";

// ---- 课程生成（S2） ----
export const coursePath = (courseId: string) => `/courses/${id(courseId)}`;
const courseLessonPath = (courseId: string, lessonId: string) => `${coursePath(courseId)}/lessons/${id(lessonId)}`;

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

export async function getCourseGenerationStatus(courseId: string, signal?: AbortSignal): Promise<CourseGenerationSnapshot> {
  const snapshot = normalizeGenerationSnapshot(await request<unknown>(`${coursePath(courseId)}/generation`, { signal }));
  if (!snapshot) throw new ApiError("生成状态数据异常，请稍后重试。", 200);
  if (snapshot.course_id !== courseId) throw new ApiError("生成状态与当前课程不匹配，请刷新后重试。", 200);
  return snapshot;
}

function readCourseLesson(raw: unknown, courseId: string, lessonId: string): CourseLesson {
  const lesson = normalizeLesson(raw);
  if (!lesson || lesson.id !== lessonId || lesson.course_id !== courseId) {
    throw new ApiError("课时数据异常，请稍后重试。", 200);
  }
  return lesson;
}

export async function getCourseLesson(courseId: string, lessonId: string, signal?: AbortSignal): Promise<CourseLesson> {
  return readCourseLesson(await request<unknown>(courseLessonPath(courseId, lessonId), { signal }), courseId, lessonId);
}

export async function regenerateLessonBlock(
  courseId: string, lessonId: string, blockId: string, body: CourseBlockRegenerateInput, signal?: AbortSignal,
): Promise<CourseLesson> {
  const raw = await request<unknown>(`${courseLessonPath(courseId, lessonId)}/blocks/${id(blockId)}/regenerate`, {
    ...json("POST", body), signal,
  });
  return readCourseLesson(raw, courseId, lessonId);
}

function isCourseDiscussion(value: unknown): value is CourseDiscussion {
  if (!value || typeof value !== "object") return false;
  const row = value as Record<string, unknown>;
  return typeof row.id === "string" && typeof row.lesson_id === "string"
    && (row.block_id === null || typeof row.block_id === "string")
    && typeof row.question === "string" && typeof row.answer === "string" && typeof row.created_at === "string";
}

export async function listCourseDiscussions(courseId: string, lessonId?: string, signal?: AbortSignal): Promise<CourseDiscussion[]> {
  const query = lessonId ? `?lesson_id=${id(lessonId)}` : "";
  const raw = await request<{ items?: unknown } | null>(`${coursePath(courseId)}/discussions${query}`, { signal });
  if (!Array.isArray(raw?.items) || !raw.items.every(isCourseDiscussion)) {
    throw new ApiError("讨论记录数据异常，请重试。", 200);
  }
  return raw.items.filter(item => item.answer.trim() && (!lessonId || item.lesson_id === lessonId));
}

export async function retryLessonGeneration(
  courseId: string,
  lessonId: string,
  expectedAttempt: number,
): Promise<CourseGenerationRetryOut> {
  const raw = await request<Record<string, unknown>>(
    `${coursePath(courseId)}/lessons/${id(lessonId)}/generation/retry`,
    json("POST", { expected_attempt: expectedAttempt }),
  );
  const lesson = normalizeLessonGeneration(raw.lesson);
  if (lesson?.lesson_id !== lessonId || typeof raw.generation_version !== "number") {
    throw new ApiError("重试状态数据异常，请刷新课程。", 200);
  }
  return { generation_version: raw.generation_version, lesson };
}

export async function getCourseSpecDraft(draftId: string, signal?: AbortSignal): Promise<CourseSpecDraft> {
  const draft = normalizeCourseSpecDraft(await request<unknown>(`/courses/spec-drafts/${id(draftId)}`, { signal }));
  if (draft?.id !== draftId) throw new ApiError("建课草稿数据异常，请重试。", 200);
  return draft;
}

export async function confirmCourseSpecDraft(draftId: string, body: CourseSpecDraftConfirmInput): Promise<Course> {
  const course = normalizeCourse(await request<unknown>(`/courses/spec-drafts/${id(draftId)}/confirm`, json("POST", body)));
  if (!course) throw new ApiError("确认建课失败：服务未返回课程信息，请重试。", 200);
  return course;
}

export async function deleteCourse(courseId: string): Promise<void> {
  await remove(coursePath(courseId));
}

export async function regenerateCourse(courseId: string): Promise<Course> {
  const course = normalizeCourse(await request<unknown>(`${coursePath(courseId)}/regenerate`, json("POST")));
  if (course?.id !== courseId) {
    throw new ApiError("课程响应与当前课程不匹配，请刷新后重试。", 200);
  }
  return course;
}

/** 大纲与课时内容由 LLM 生成，可能耗时 1–2 分钟；调用方可传 signal 取消等待。 */
export async function generateCourse(input: CourseGenerateInput, signal?: AbortSignal): Promise<Course> {
  const course = normalizeCourse(await request<unknown>("/courses/generate", {
    ...json("POST", { ...input, allow_reading_draft: input.document_ids.length > 0 }), signal,
  }));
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
    let code: string | undefined;
    let payload: unknown;
    try {
      const data: unknown = await response.json();
      if (data && typeof data === "object" && "detail" in data) {
        const raw = (data as { detail: unknown }).detail;
        if (typeof raw === "string" && raw.trim()) detail = raw;
        else if (raw && typeof raw === "object") {
          payload = raw;
          const record = raw as Record<string, unknown>;
          if (typeof record.code === "string" && record.code.trim()) code = record.code;
          if (typeof record.message === "string" && record.message.trim()) detail = record.message;
          else if (code === "LESSON_NOT_READY") detail = "本节讲义尚未生成就绪，请等待生成完成。";
        }
      }
    } catch {
      // 错误体不是 JSON 时保留状态码文案。
    }
    throw new ApiError(detail, response.status, { code, payload });
  }
  const contentType = (response.headers.get("content-type") ?? "").toLowerCase();
  if (!response.body || !contentType.includes("text/event-stream")) {
    void response.body?.cancel().catch(() => {});
    throw new StreamUnsupportedError();
  }
  return consumeEventStream(response, handlers, signal, { requireMessageId: false, allowEofWithContent: true });
}

export function extractTutorReply(payload: Record<string, unknown>): CourseTutorReply {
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
export function parseTutorStreamText(raw: string): CourseTutorReply {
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
    let code: string | undefined;
    let payload: unknown;
    try {
      const data: unknown = await response.json();
      if (data && typeof data === "object" && "detail" in data) {
        const raw = (data as { detail: unknown }).detail;
        if (typeof raw === "string" && raw.trim()) detail = raw;
        else if (raw && typeof raw === "object") {
          payload = raw;
          const record = raw as Record<string, unknown>;
          if (typeof record.code === "string" && record.code.trim()) code = record.code;
          if (typeof record.message === "string" && record.message.trim()) detail = record.message;
          else if (code === "LESSON_NOT_READY") detail = "本节讲义尚未生成就绪，请等待生成完成。";
        }
      }
    } catch {
      // 错误体不是 JSON 时保留状态码文案。
    }
    throw new ApiError(detail, response.status, { code, payload });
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
export async function bootstrapCourse(input: CourseBootstrapInput, signal?: AbortSignal): Promise<CourseBootstrapOut> {
  return request<CourseBootstrapOut>("/courses/bootstrap", { ...json("POST", input), signal });
}

export async function attachLessonMaterial(courseId: string, lessonId: string, documentIds: string[]): Promise<AttachMaterialOut> {
  return request<AttachMaterialOut>(
    `${coursePath(courseId)}/lessons/${id(lessonId)}/attach-material`,
    json("POST", { document_ids: documentIds, append_content: true }),
  );
}

export async function regenerateLesson(
  courseId: string,
  lessonId: string,
  body?: { mode?: "rewrite" | "expand_examples"; instruction?: string },
): Promise<CourseLesson> {
  const lesson = normalizeLesson(await request<unknown>(
    `${coursePath(courseId)}/lessons/${id(lessonId)}/regenerate`,
    json("POST", body),
  ));
  if (lesson?.id !== lessonId || lesson.course_id !== courseId) {
    throw new ApiError("讲义响应与当前课时不匹配，请刷新后重试。", 200);
  }
  return lesson;
}

export interface MicroCheckGradeResult {
  passed: boolean;
  score: number;
  feedback: string;
  key_points_covered: string[];
  missing_points: string[];
  evidence_recorded: number;
}

export async function gradeLessonMicroCheck(
  courseId: string,
  lessonId: string,
  body: { question: string; answer: string },
): Promise<MicroCheckGradeResult> {
  return request(`${coursePath(courseId)}/lessons/${id(lessonId)}/micro-check`, json("POST", body));
}

export async function startSlopeTransfer(
  courseId: string,
  kind: SlopeTransferKind,
): Promise<SlopeTransferStartOut> {
  return request<SlopeTransferStartOut>(
    `${coursePath(courseId)}/slope-transfer/start`,
    json("POST", { kind }),
  );
}

export async function attemptSlopeTransfer(
  courseId: string,
  body: SlopeTransferAttemptIn,
): Promise<SlopeTransferAttemptOut> {
  return request<SlopeTransferAttemptOut>(
    `${coursePath(courseId)}/slope-transfer/attempt`,
    json("POST", body),
  );
}

export const coursesApi = {
  courses: listCourses,
  coursePage: listCoursePage,
  courseGeneration: getCourseGeneration,
  courseGenerationStatus: getCourseGenerationStatus,
  courseLesson: getCourseLesson,
  regenerateLessonBlock,
  courseDiscussions: listCourseDiscussions,
  retryLessonGeneration,
  courseSpecDraft: getCourseSpecDraft,
  confirmCourseSpecDraft,
  course: getCourse,
  deleteCourse,
  regenerateCourse,
  generateCourse,
  bootstrapCourse,
  attachLessonMaterial,
  regenerateLesson,
  gradeLessonMicroCheck,
  startSlopeTransfer,
  attemptSlopeTransfer,
  startLesson: startCourseLesson,
  completeLesson: completeCourseLesson,
  lessonExercise: generateCourseExercise,
  courseTutor,
};
