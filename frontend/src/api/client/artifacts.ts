// API 客户端：artifacts 域（MindNook Canvas 持久化产出与版本冲突控制）。由 ../client（barrel）统一导出。
import { ApiError, id, json, request } from "./core";
import type {
  ArtifactCreateInput,
  ArtifactRevisionDetail,
  ArtifactRevisionsResponse,
  ArtifactSaveInput,
  ArtifactSummary,
} from "../types";

export function isArtifactConflictError(error: unknown): boolean {
  return error instanceof ApiError && error.status === 409;
}

export const artifactsApi = {
  createArtifact: (body: ArtifactCreateInput) =>
    request<ArtifactSummary>("/artifacts", json("POST", body)),

  saveArtifactRevision: (artifactId: string, body: ArtifactSaveInput) =>
    request<ArtifactSummary>(`/artifacts/${id(artifactId)}/revisions`, json("POST", body)),

  listArtifactRevisions: (artifactId: string) =>
    request<ArtifactRevisionsResponse>(`/artifacts/${id(artifactId)}/revisions`),

  getArtifactRevision: (artifactId: string, revisionId: string) =>
    request<ArtifactRevisionDetail>(`/artifacts/${id(artifactId)}/revisions/${id(revisionId)}`),
};
