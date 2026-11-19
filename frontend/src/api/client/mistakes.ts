// API 客户端：mistakes 域。由 ../client（barrel）统一导出，勿从页面直接引用本文件。
import { ApiError, asRecord, booleanValue, id, json, numberValue, request, stringList, textValue } from "./core";
import type { AttemptRef, MistakeCorrectionInput, MistakeCorrectionResult, MistakeState, MistakeStateList, MistakeStatus, MistakeTransition, SourceRef } from "../types";

export function normalizeSourceRef(value: unknown): SourceRef | null {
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

export function normalizeAttemptRef(value: unknown): AttemptRef | null {
  const record = asRecord(value);
  if (!record) return null;
  const ref: AttemptRef = {
    kind: textValue(record.kind),
    id: textValue(record.id),
    question_key: textValue(record.question_key),
  };
  return ref.kind || ref.id ? ref : null;
}

export function normalizeMistakeTransition(value: unknown): MistakeTransition | null {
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

export function normalizeMistakeState(value: unknown, fallbackId = ""): MistakeState | null {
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
    error_tag: textValue(record.error_tag),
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

export function normalizeMistakeList(value: unknown): MistakeStateList {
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
export const mistakesApi = {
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
};
