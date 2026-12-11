// API 客户端：wisdom 域（智慧库概览、脉络重建、记忆链、诊断状态机、子技能聚类与单步微检验）。由 ../client（barrel）统一导出。
import { id, json, normalizeMicroCheckOptions, request, requestNullable } from "./core";
import type {
  DocumentProfileUpdateInput,
  DocumentProfileView,
  WisdomClusterRunOut,
  WisdomDiagnosisExitOut,
  WisdomDiagnosisOut,
  WisdomDiagnosisStartIn,
  WisdomLinkOut,
  WisdomLinksRecomputeOut,
  WisdomMicroCheckHintResponse,
  WisdomMicroCheckIssueInput,
  WisdomMicroCheckPublic,
  WisdomMicroCheckSkipResponse,
  WisdomMicroCheckSubmitInput,
  WisdomMicroCheckSubmitResponse,
  WisdomOverviewResponse,
  WisdomRebuildSpineResponse,
  WisdomSubskillMergeRevertOut,
} from "../types";

function normalizeDiagnosisOut(diag: WisdomDiagnosisOut | null): WisdomDiagnosisOut | null {
  if (!diag) return null;
  if (!diag.active_check) return diag;
  return {
    ...diag,
    active_check: {
      ...diag.active_check,
      options: normalizeMicroCheckOptions(diag.active_check.options),
    },
  };
}

export const wisdomApi = {
  wisdomOverview: (subjectId?: string | null) => {
    const qs = subjectId ? `?subject_id=${id(subjectId)}` : "";
    return request<WisdomOverviewResponse>(`/wisdom/overview${qs}`);
  },
  rebuildWisdomSpine: (subjectId: string) =>
    request<WisdomRebuildSpineResponse>(`/wisdom/subjects/${id(subjectId)}/rebuild-spine`, json("POST")),
  pruneEmptyWisdomNodes: (subjectId: string) =>
    request<{ deleted_count: number; remaining_count: number }>(`/wisdom/subjects/${id(subjectId)}/prune-empty`, json("POST")),
  deleteWisdomNode: (nodeId: string) =>
    request<{ deleted: boolean; node_id: string }>(`/wisdom/nodes/${id(nodeId)}`, json("DELETE")),
  batchDeleteWisdomNodes: (nodeIds: string[]) =>
    request<{ deleted_count: number }>("/wisdom/nodes/batch-delete", json("POST", { node_ids: nodeIds })),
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
  wisdomLinks: (params: { subject_id?: string | null; node_id?: string | null } = {}) => {
    const query = new URLSearchParams();
    if (params.subject_id) query.set("subject_id", params.subject_id);
    if (params.node_id) query.set("node_id", params.node_id);
    const qs = query.toString();
    return request<WisdomLinkOut[]>(qs ? `/wisdom/links?${qs}` : "/wisdom/links");
  },
  recomputeWisdomLinks: (subjectId: string) =>
    request<WisdomLinksRecomputeOut>(`/wisdom/subjects/${id(subjectId)}/recompute-links`, json("POST")),
  activeWisdomDiagnosis: async (sessionId: string) =>
    normalizeDiagnosisOut(await requestNullable<WisdomDiagnosisOut>(`/wisdom/diagnoses/active?session_id=${id(sessionId)}`)),
  startWisdomDiagnosis: async (body: WisdomDiagnosisStartIn) => {
    const res = await request<WisdomDiagnosisOut>("/wisdom/diagnoses/start", json("POST", body));
    return normalizeDiagnosisOut(res) as WisdomDiagnosisOut;
  },
  exitWisdomDiagnosis: (diagnosisId: string) =>
    request<WisdomDiagnosisExitOut>(`/wisdom/diagnoses/${id(diagnosisId)}/exit`, json("POST")),
  clusterWisdomSubskills: (subjectId: string) =>
    request<WisdomClusterRunOut>(`/wisdom/subjects/${id(subjectId)}/cluster-subskills`, json("POST")),
  revertWisdomSubskillMerge: (mergeId: string) =>
    request<WisdomSubskillMergeRevertOut>(`/wisdom/subskill-merges/${id(mergeId)}/revert`, json("POST")),
};
