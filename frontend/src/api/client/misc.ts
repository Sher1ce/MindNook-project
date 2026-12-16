// API 客户端：misc 域。由 ../client（barrel）统一导出，勿从页面直接引用本文件。
import { id, json, request } from "./core";
import type {
  FeedbackCreateIn, FeedbackItem, FeedbackStatus, Health, KnowledgePack, LLMConfig, LLMConfigUpdate, LearnerProfile,
  PackInstallResult, PackPreview, Stats, TrialStatus, UserLLMConfig, UserLLMConfigUpdate, AvailableModelsOut,
} from "../types";

export const miscApi = {
  submitFeedback: (body: FeedbackCreateIn) => request<FeedbackItem>("/feedback", json("POST", body)),
  listFeedback: () => request<FeedbackItem[]>("/feedback"),
  updateFeedbackStatus: (key: string, status: FeedbackStatus) =>
    request<FeedbackItem>(`/feedback/${id(key)}`, json("PATCH", { status })),
  listPacks: () => request<KnowledgePack[]>("/packs"),
  previewPack: (key: string) => request<PackPreview>(`/packs/${id(key)}/preview`),
  installPack: (key: string, subjectId: string | null) => request<PackInstallResult>(`/packs/${id(key)}/install`, json("POST", { subject_id: subjectId })),
  getProfile: () => request<LearnerProfile>("/profile"),
  updateProfile: (body: LearnerProfile) => request<LearnerProfile>("/profile", json("PUT", body)),
  health: () => request<Health>("/health"),
  stats: () => request<Stats>("/stats"),
  getLLMConfig: () => request<LLMConfig>("/system/llm-config"),
  updateLLMConfig: (body: LLMConfigUpdate) => request<LLMConfig>("/system/llm-config", json("PUT", body)),
  getMyLLMConfig: () => request<UserLLMConfig>("/system/my-llm-config"),
  getAvailableModels: () => request<AvailableModelsOut>("/system/available-models"),
  updateMyLLMConfig: (body: UserLLMConfigUpdate) => request<UserLLMConfig>("/system/my-llm-config", json("PUT", body)),
  deleteMyLLMConfig: () => request<UserLLMConfig>("/system/my-llm-config", { method: "DELETE" }),
  getTrialStatus: () => request<TrialStatus>("/system/trial-status"),
};
