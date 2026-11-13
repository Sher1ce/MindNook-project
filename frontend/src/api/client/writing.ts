// API 客户端：writing 域。由 ../client（barrel）统一导出，勿从页面直接引用本文件。
import { ApiError, id, json, request } from "./core";
import type { WritingLevel, WritingReport, WritingStats, WritingSubmission, WritingTask, WritingType } from "../types";

export type WritingTaskInput = Pick<WritingTask, "type" | "level" | "prompt"> & Partial<Pick<WritingTask, "direction">>;

export type WritingInput = { content: string; image_document_id?: string | null } & ({ task_id: string } | WritingTaskInput);

export async function writingRequest<T>(path: string, body: unknown, timeout: number): Promise<T> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeout);
  try {
    return await request<T>(path, { ...json("POST", body), signal: controller.signal });
  } catch (error) {
    if (controller.signal.aborted) throw new ApiError("请求超时，请稍后重试；作答内容已保留。", 408);
    throw error;
  } finally { clearTimeout(timer); }
}
export const writingApi = {
  generateWritingTask: (body: { type: WritingType; level: WritingLevel; topic?: string }) => writingRequest<WritingTask>("/writing/tasks/generate", body, 60000),
  createWritingTask: (body: WritingTaskInput) => request<WritingTask>("/writing/tasks", json("POST", body)),
  submitWriting: (body: WritingInput) => writingRequest<WritingReport>("/writing/submissions", body, 120000),
  listWritingSubmissions: (limit = 20, taskId?: string) => request<WritingSubmission[]>(`/writing/submissions?${new URLSearchParams({ limit: String(limit), ...(taskId ? { task_id: taskId } : {}) })}`),
  getWritingSubmission: (key: string) => request<WritingReport>(`/writing/submissions/${id(key)}`),
  writingStats: () => request<WritingStats>("/writing/stats"),
};
