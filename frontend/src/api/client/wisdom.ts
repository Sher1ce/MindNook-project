// API 客户端：wisdom 域（智慧库概览、脉络重建、资料用途画像与单步微检验）。由 ../client（barrel）统一导出。
import { id, json, normalizeMicroCheckOptions, request } from "./core";
import type {
  DocumentProfileUpdateInput,
  DocumentProfileView,
  WisdomMicroCheckHintResponse,
  WisdomMicroCheckIssueInput,
  WisdomMicroCheckPublic,
  WisdomMicroCheckSkipResponse,
  WisdomMicroCheckSubmitInput,
  WisdomMicroCheckSubmitResponse,
  WisdomOverviewResponse,
  WisdomRebuildSpineResponse,
} from "../types";

export const wisdomApi = {
  wisdomOverview: (subjectId?: string | null) => {
    const qs = subjectId ? `?subject_id=${id(subjectId)}` : "";
    return request<WisdomOverviewResponse>(`/wisdom/overview${qs}`);
  },
  rebuildWisdomSpine: (subjectId: string) =>
    request<WisdomRebuildSpineResponse>(`/wisdom/subjects/${id(subjectId)}/rebuild-spine`, json("POST")),
  getDocumentProfile: (documentId: string) =>
    request<DocumentProfileView>(`/wisdom/documents/${id(documentId)}/profile`),
  updateDocumentProfile: (documentId: string, body: DocumentProfileUpdateInput) =>
    request<DocumentProfileView>(`/wisdom/documents/${id(documentId)}/profile`, json("PUT", body)),
  issueMicroCheck: async (body: WisdomMicroCheckIssueInput) => {
    const res = await request<WisdomMicroCheckPublic>("/wisdom/micro-checks/issue", json("POST", body));
    return { ...res, options: normalizeMicroCheckOptions(res.options) };
  },
  submitMicroCheck: (checkId: string, body: WisdomMicroCheckSubmitInput) =>
    request<WisdomMicroCheckSubmitResponse>(`/wisdom/micro-checks/${id(checkId)}/submit`, json("POST", body)),
  hintMicroCheck: (checkId: string) =>
    request<WisdomMicroCheckHintResponse>(`/wisdom/micro-checks/${id(checkId)}/hint`, json("POST")),
  skipMicroCheck: (checkId: string) =>
    request<WisdomMicroCheckSkipResponse>(`/wisdom/micro-checks/${id(checkId)}/skip`, json("POST")),
};
