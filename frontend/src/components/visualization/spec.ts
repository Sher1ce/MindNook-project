// Domain: 教. Runtime boundary for unknown teach JSON; no executable configuration.
export interface VizBaseV1 {
  id: string;
  schema_version: 1;
  fallback_md: string;
  after_paragraph?: number;
  knowledge_point_id?: string;
}
export interface BinomialVizV1 extends VizBaseV1 {
  kind: "binomial";
  params: { n: number; a: number; b: number };
}
export type VisualizationSpecV1 = BinomialVizV1;
export interface VizNoticeV1 { code: "unavailable"; fallback_md: string }
export interface VizTeachExtensionV1 {
  visualizations: VisualizationSpecV1[];
  visualization_notices: VizNoticeV1[];
  teaching_ref?: string;
}
export const UNAVAILABLE = "交互暂不可用，以下为文字说明";
export const SAFE_TEXT = "本附件暂不可用，请继续阅读讲解并完成原有检查点。";
export function record(value: unknown): value is Record<string, unknown> {
  return !!value && typeof value === "object" && !Array.isArray(value);
}
export function safeText(value: unknown): value is string {
  // Match Python/Pydantic's Unicode code-point limits, rather than UTF-16 units.
  return typeof value === "string" && value.trim().length > 0 && [...value.trim()].length <= 1000
    && !/[<>\[\]!]|https?:|\\(?:href|url|include)/.test(value);
}
export function isBinomialParams(value: unknown): value is BinomialVizV1["params"] {
  return record(value) && Object.keys(value).length === 3 && Number.isInteger(value.n)
    && typeof value.n === "number" && value.n >= 0 && value.n <= 12
    && [value.a, value.b].every(v => typeof v === "number" && Number.isFinite(v) && v >= -3 && v <= 3);
}
export function isVisualizationSpecV1(value: unknown): value is VisualizationSpecV1 {
  if (!record(value)) return false;
  try {
    if (new TextEncoder().encode(JSON.stringify(value)).length > 8192) return false;
  } catch { return false; }
  return Object.keys(value).every(key => ["id", "schema_version", "kind", "params", "fallback_md", "after_paragraph", "knowledge_point_id"].includes(key))
    && typeof value.id === "string" && /^[A-Za-z0-9_-]{1,64}$/.test(value.id)
    && value.schema_version === 1 && value.kind === "binomial" && isBinomialParams(value.params)
    && safeText(value.fallback_md)
    && (!("after_paragraph" in value) || (Number.isInteger(value.after_paragraph) && (value.after_paragraph as number) >= 1))
    && (!("knowledge_point_id" in value) || (typeof value.knowledge_point_id === "string"
      && value.knowledge_point_id.trim().length >= 1 && [...value.knowledge_point_id].length <= 128));
}
const notice = (): VizNoticeV1 => ({ code: "unavailable", fallback_md: SAFE_TEXT });
export function normalizeVisualizations(raw: unknown): VizTeachExtensionV1 {
  const data = record(raw) ? raw : {};
  const result: VizTeachExtensionV1 = { visualizations: [], visualization_notices: [] };
  if (typeof data.teaching_ref === "string" && /^sha256:[a-f0-9]{64}$/.test(data.teaching_ref)) result.teaching_ref = data.teaching_ref;
  const specs = data.visualizations === undefined ? [] : data.visualizations;
  const notices = data.visualization_notices === undefined ? [] : data.visualization_notices;
  if (!Array.isArray(specs) || !Array.isArray(notices) || specs.length + notices.length > 2) {
    result.visualization_notices = [notice()];
    return result;
  }
  const ids = specs.filter(record).map(item => item.id);
  for (const spec of specs) {
    if (isVisualizationSpecV1(spec) && ids.filter(id => id === spec.id).length === 1) {
      if (result.teaching_ref) result.visualizations.push(spec);
      else result.visualization_notices.push({ code: "unavailable", fallback_md: spec.fallback_md });
    } else result.visualization_notices.push(notice());
  }
  for (const item of notices) {
    result.visualization_notices.push(record(item) && Object.keys(item).length === 2
      && item.code === "unavailable" && safeText(item.fallback_md)
      ? { code: "unavailable", fallback_md: item.fallback_md } : notice());
  }
  return result;
}
