// API 客户端：learning 域。由 ../client（barrel）统一导出，勿从页面直接引用本文件。
import { ApiError, asRecord, booleanValue, id, json, numberValue, request, stringList, textValue } from "./core";
import { normalizeAttemptRef, normalizeSourceRef } from "./mistakes";
import type { AttemptRef, DailyPlan, DailyPlanTask, PlanTaskCompleteInput, PlanTaskCompleteResult, LearningAssistant, LearningBlockDetail, LearningCheckpointResult, LearningDailyInsight, LearningDepth, LearningDraft, LearningDraftDecision, LearningDraftStatus, LearningDraftsConfirmation, LearningEvent, LearningEventFilters, LearningEventsPage, LearningReport, LearningStart, LearningStyle, LearningSubmitInput, LearningSubmitResult, LearningSuggestion, LearningSummarizeResult, LearningTeach, LearningWeeklyInsight, LearningWeeklyReport, RetentionScheduleResult, SearchResult } from "../types";

const KNOWN_PLAN_KINDS = new Set(["watch", "practice", "review", "redo", "retention", "word"]);

export function normalizeDailyPlanTask(value: unknown): DailyPlanTask | null {
  const record = asRecord(value);
  if (!record) return null;
  const id = textValue(record.id) ?? textValue(record.task_id);
  if (!id) return null;
  const rawKind = textValue(record.kind) ?? "";
  // R7：未知 kind 原样保留并交由 UI 展示不可执行提示，不再隐式兜底成 practice。
  const kind: DailyPlanTask["kind"] = KNOWN_PLAN_KINDS.has(rawKind) ? rawKind as DailyPlanTask["kind"] : rawKind;
  const refs = Array.isArray(record.question_refs)
    ? record.question_refs.map(normalizeAttemptRef).filter((item): item is AttemptRef => item !== null)
    : undefined;
  const rawAction = asRecord(record.action);
  const action = rawAction && (textValue(rawAction.kind) || textValue(rawAction.ref_id))
    ? { kind: textValue(rawAction.kind) ?? "", ref_id: textValue(rawAction.ref_id) ?? "" }
    : undefined;
  const actionRefs = Array.isArray(record.action_refs)
    ? record.action_refs.map(normalizeAttemptRef).filter((item): item is AttemptRef => item !== null)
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
    token_version: numberValue(record.token_version),
    due_ids: stringList(record.due_ids),
    action,
    obligations: Array.isArray(record.obligations)
      ? record.obligations.filter((entry): entry is Record<string, unknown> => !!asRecord(entry))
      : undefined,
    action_refs: actionRefs,
    slot: numberValue(record.slot),
    cycle: numberValue(record.cycle),
    point_unmapped: booleanValue(record.point_unmapped),
  };
}

export function normalizeDailyPlan(value: unknown): DailyPlan {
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
      subject_id: textValue(item.subject_id),
      course_id: textValue(item.course_id),
      due_ids: stringList(item.due_ids),
    };
  }).filter((item): item is NonNullable<typeof item> => item !== null);
  const dueCounts = asRecord(wrapped.due_counts);
  const quota = asRecord(wrapped.review_quota);
  return {
    day: textValue(wrapped.day),
    timezone: textValue(wrapped.timezone),
    minutes_budget: numberValue(wrapped.minutes_budget),
    total_minutes: numberValue(wrapped.total_minutes),
    completed_minutes: numberValue(wrapped.completed_minutes),
    remaining_minutes: numberValue(wrapped.remaining_minutes),
    tasks,
    deferred,
    mode: textValue(wrapped.mode) ?? "normal",
    generated_at: textValue(wrapped.generated_at),
    policy_version: textValue(wrapped.policy_version),
    due_counts: dueCounts ? {
      srs: numberValue(dueCounts.srs),
      retention: numberValue(dueCounts.retention),
      mistake_redo: numberValue(dueCounts.mistake_redo),
    } : null,
    review_quota: quota ? {
      limit: numberValue(quota.limit),
      used: numberValue(quota.used),
      remaining: numberValue(quota.remaining),
      retries: numberValue(quota.retries),
    } : null,
    unallocated_minutes: numberValue(wrapped.unallocated_minutes),
    repair_summary: asRecord(wrapped.repair_summary) as Record<string, number> | null,
  };
}

/** 计划完成结果归一化：v1 只有三个字段，v2 追加 outcome / verification_state / saved_action_refs。 */
export function normalizePlanCompleteResult(value: unknown): PlanTaskCompleteResult | null {
  const record = asRecord(value);
  if (!record) return null;
  const taskId = textValue(record.task_id);
  if (!taskId) return null;
  const saved = Array.isArray(record.saved_action_refs)
    ? record.saved_action_refs.map(normalizeAttemptRef).filter((item): item is AttemptRef => item !== null)
    : null;
  return {
    task_id: taskId,
    completed_minutes: numberValue(record.completed_minutes) ?? 0,
    remaining_minutes: numberValue(record.remaining_minutes) ?? 0,
    outcome: textValue(record.outcome) ?? undefined,
    verification_state: textValue(record.verification_state) ?? undefined,
    saved_action_refs: saved,
  };
}
export const learningApi = {
  learningWeeklyReport: (subjectId?: string, signal?: AbortSignal) => {
    const query = new URLSearchParams();
    if (subjectId) query.set("subject_id", subjectId);
    return request<LearningWeeklyReport>(`/learning/insights/weekly-report?${query}`, { signal });
  },
  learningSuggest: (signal?: AbortSignal) => request<{ suggestion: LearningSuggestion | null }>("/learning/suggest", { signal }),
  /** B2/R7：只读预览每日计划；reason/source/minutes 由服务端调度生成。mode=normal|cram。 */
  learningPlan: async (params: { day?: string; subjectId?: string; courseId?: string; mode?: "normal" | "cram" } = {}, signal?: AbortSignal) => {
    const query = new URLSearchParams();
    if (params.day) query.set("day", params.day);
    if (params.subjectId) query.set("subject_id", params.subjectId);
    if (params.courseId) query.set("course_id", params.courseId);
    if (params.mode) query.set("mode", params.mode);
    const suffix = query.toString();
    return normalizeDailyPlan(await request<unknown>(`/learning/plan${suffix ? `?${suffix}` : ""}`, { signal }));
  },
  /** R7：计划完成记账（幂等）。action_refs 为 v2 动作回执，旧路径允许缺省。 */
  planComplete: async (body: PlanTaskCompleteInput) => {
    const result = normalizePlanCompleteResult(await request<unknown>(
      "/learning/plan/complete", json("POST", body)));
    if (!result) throw new ApiError("服务响应异常：完成记账返回格式不正确，请稍后重试。", 200);
    return result;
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
};
