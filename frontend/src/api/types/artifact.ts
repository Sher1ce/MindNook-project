// 共享类型：artifact 域（MindNook Canvas 持久化产出与版本历史）。统一由 ../types（barrel）对外导出。

export type ArtifactKind =
  | "workspace-document"
  | "note-draft"
  | "lecture"
  | "interactive-html"
  | "viz-scene";

export type ArtifactContent = string | Record<string, unknown>;

export interface ArtifactSummary {
  id: string;
  kind: ArtifactKind;
  title: string;
  current_revision_id: string;
}

export interface ArtifactRevisionMeta {
  id: string;
  base_revision_id: string | null;
  created_at: string;
}

export interface ArtifactRevisionDetail extends ArtifactRevisionMeta {
  content: ArtifactContent;
}

export interface ArtifactRevisionsResponse extends ArtifactSummary {
  revisions: ArtifactRevisionMeta[];
}

export interface ArtifactCreateInput {
  kind: ArtifactKind;
  title: string;
  content: ArtifactContent;
}

export interface ArtifactSaveInput {
  base_revision_id: string;
  content: ArtifactContent;
}
