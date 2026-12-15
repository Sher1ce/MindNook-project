// API 客户端：memory 域。由 ../client（barrel）统一导出，勿从页面直接引用本文件。
import { id, json, remove, request } from "./core";
import type {
  ArchiveSessionInput,
  ConsolidateOut,
  LearnerMemory,
  LearnerPortrait,
  MemoryCreateInput,
  MemoryListOut,
  MemoryMergeInput,
  MemoryUpdateInput,
  SelfEvalDiagnoseInput,
  SelfEvalDiagnoseOut,
} from "../types";

export const memoryApi = {
  memories: (params: {
    tier?: string;
    event_kind?: string;
    subject_id?: string;
    status?: string;
    q?: string;
    limit?: number;
    offset?: number;
  } = {}) => {
    const query = new URLSearchParams();
    Object.entries(params).forEach(([key, value]) => {
      if (value !== undefined && value !== "") query.set(key, String(value));
    });
    const qs = query.toString();
    return request<MemoryListOut>(qs ? `/memories?${qs}` : "/memories");
  },
  createMemory: (body: MemoryCreateInput) => request<LearnerMemory>("/memories", json("POST", body)),
  updateMemory: (memoryId: string, body: MemoryUpdateInput) =>
    request<LearnerMemory>(`/memories/${id(memoryId)}`, json("PATCH", body)),
  deleteMemory: (memoryId: string) => remove(`/memories/${id(memoryId)}`),
  mergeMemories: (body: MemoryMergeInput) => request<LearnerMemory>("/memories/merge", json("POST", body)),
  memoryPortrait: () => request<LearnerPortrait>("/memories/portrait"),
  refreshMemoryPortrait: () => request<LearnerPortrait>("/memories/portrait/refresh", json("POST", {})),
  consolidateMemories: (subjectId?: string | null) =>
    request<ConsolidateOut>("/memories/consolidate", json("POST", subjectId ? { subject_id: subjectId } : {})),
  archiveSessionMemory: (body: ArchiveSessionInput) =>
    request<LearnerMemory>("/memories/archive-session", json("POST", body)),
  selfEvalDiagnose: (body: SelfEvalDiagnoseInput) =>
    request<SelfEvalDiagnoseOut>("/memories/self-eval-diagnose", json("POST", body)),
};
