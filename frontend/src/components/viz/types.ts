export interface MatrixAttentionScene {
  kind: "matrix-attention";
  title: string;
  subtitle?: string;
  tokens: string[];
  q?: number[][];
  k?: number[][];
  v?: number[][];
  dk?: number;
  explanation?: string;
}

export interface StepperNode {
  id: string;
  label: string;
  role?: string;
}

export interface StepperStep {
  title: string;
  description: string;
  activeNodes?: string[];
  edge?: { from: string; to: string; label?: string };
}

export interface StepperFlowScene {
  kind: "stepper-flow";
  title: string;
  subtitle?: string;
  nodes: StepperNode[];
  steps: StepperStep[];
}

export interface PlotParam {
  name: string;
  label: string;
  min: number;
  max: number;
  step: number;
  default: number;
}

export interface PlotCurve {
  label: string;
  expr: string;
  color?: "accent" | "secondary" | "muted";
}

export interface FunctionPlotScene {
  kind: "function-plot";
  title: string;
  subtitle?: string;
  xRange?: [number, number];
  yRange?: [number, number];
  params?: PlotParam[];
  curves: PlotCurve[];
}

export type VizScene = MatrixAttentionScene | StepperFlowScene | FunctionPlotScene;

function synthMatrix(tokens: string[], dim: number, seedOffset: number): number[][] {
  return tokens.map((tok, rowIdx) => {
    let h = 2166136261 ^ (rowIdx + 1) * 31 ^ seedOffset * 131;
    for (let i = 0; i < tok.length; i++) {
      h = Math.imul(h ^ tok.charCodeAt(i), 16777619);
    }
    return Array.from({ length: dim }, (_, colIdx) => {
      h = Math.imul(h ^ (colIdx + 7), 16777619);
      const norm = ((h >>> 0) % 200) / 100 - 1;
      return Math.round(norm * 1.4 * 100) / 100;
    });
  });
}

function isNumMatrix(val: unknown, rows: number): val is number[][] {
  return Array.isArray(val) && val.length === rows && val.every((r) => Array.isArray(r) && r.length > 0 && r.every((n) => typeof n === "number" && Number.isFinite(n)));
}

function asStr(v: unknown, fallback = ""): string {
  return typeof v === "string" && v.trim() ? v.trim() : fallback;
}

export function parseVizScene(raw: string): VizScene | null {
  try {
    const cleaned = raw.trim().replace(/^```[\w-]*\s*/i, "").replace(/\s*```$/, "");
    const obj = JSON.parse(cleaned) as Record<string, unknown> | null;
    if (!obj || typeof obj !== "object") return null;
    const title = asStr(obj.title, "交互演示");
    const subtitle = typeof obj.subtitle === "string" ? obj.subtitle.trim() : undefined;

    if (obj.kind === "matrix-attention") {
      if (!Array.isArray(obj.tokens) || obj.tokens.length === 0) return null;
      const tokens = obj.tokens.slice(0, 12).map((t) => String(t).trim()).filter(Boolean);
      if (tokens.length === 0) return null;
      const q = isNumMatrix(obj.q, tokens.length) ? obj.q : undefined;
      const k = isNumMatrix(obj.k, tokens.length) ? obj.k : undefined;
      const v = isNumMatrix(obj.v, tokens.length) ? obj.v : undefined;
      const inferredDim = q?.[0]?.length ?? k?.[0]?.length ?? 4;
      const dk = typeof obj.dk === "number" && obj.dk > 0 ? obj.dk : inferredDim;
      return {
        kind: "matrix-attention",
        title,
        subtitle,
        tokens,
        q: q ?? synthMatrix(tokens, inferredDim, 1),
        k: k ?? synthMatrix(tokens, inferredDim, 2),
        v: v ?? synthMatrix(tokens, 3, 3),
        dk,
        explanation: typeof obj.explanation === "string" ? obj.explanation.trim() : undefined,
      };
    }

    if (obj.kind === "stepper-flow") {
      if (!Array.isArray(obj.nodes) || !Array.isArray(obj.steps) || obj.nodes.length === 0 || obj.steps.length === 0) return null;
      const nodes: StepperNode[] = obj.nodes
        .filter((n): n is Record<string, unknown> => !!n && typeof n === "object" && typeof (n as Record<string, unknown>).id === "string")
        .map((n) => ({ id: String(n.id), label: asStr(n.label, String(n.id)), role: typeof n.role === "string" ? n.role : undefined }));
      const steps: StepperStep[] = obj.steps
        .filter((s): s is Record<string, unknown> => !!s && typeof s === "object")
        .map((s) => ({
          title: asStr(s.title, "步骤"),
          description: asStr(s.description, ""),
          activeNodes: Array.isArray(s.activeNodes) ? s.activeNodes.map(String) : undefined,
          edge: s.edge && typeof s.edge === "object" && typeof (s.edge as Record<string, unknown>).from === "string" && typeof (s.edge as Record<string, unknown>).to === "string"
            ? { from: String((s.edge as Record<string, unknown>).from), to: String((s.edge as Record<string, unknown>).to), label: typeof (s.edge as Record<string, unknown>).label === "string" ? String((s.edge as Record<string, unknown>).label) : undefined }
            : undefined,
        }));
      if (nodes.length === 0 || steps.length === 0) return null;
      return { kind: "stepper-flow", title, subtitle, nodes, steps };
    }

    if (obj.kind === "function-plot") {
      if (!Array.isArray(obj.curves) || obj.curves.length === 0) return null;
      const curves: PlotCurve[] = obj.curves
        .filter((c): c is Record<string, unknown> => !!c && typeof c === "object" && typeof (c as Record<string, unknown>).expr === "string")
        .map((c) => ({
          label: asStr(c.label, String(c.expr)),
          expr: String(c.expr).trim(),
          color: c.color === "secondary" || c.color === "muted" ? c.color : "accent",
        }));
      if (curves.length === 0) return null;
      const xRange: [number, number] = Array.isArray(obj.xRange) && obj.xRange.length === 2 && Number(obj.xRange[0]) < Number(obj.xRange[1])
        ? [Number(obj.xRange[0]), Number(obj.xRange[1])] : [-5, 5];
      const yRange: [number, number] | undefined = Array.isArray(obj.yRange) && obj.yRange.length === 2 && Number(obj.yRange[0]) < Number(obj.yRange[1])
        ? [Number(obj.yRange[0]), Number(obj.yRange[1])] : undefined;
      const params: PlotParam[] | undefined = Array.isArray(obj.params)
        ? obj.params.filter((p): p is Record<string, unknown> => !!p && typeof p === "object" && typeof (p as Record<string, unknown>).name === "string")
          .map((p) => ({
            name: String(p.name), label: asStr(p.label, String(p.name)),
            min: Number.isFinite(Number(p.min)) ? Number(p.min) : -5,
            max: Number.isFinite(Number(p.max)) ? Number(p.max) : 5,
            step: Number(p.step) > 0 ? Number(p.step) : 0.1,
            default: Number.isFinite(Number(p.default)) ? Number(p.default) : 1,
          }))
        : undefined;
      return { kind: "function-plot", title, subtitle, xRange, yRange, params, curves };
    }
    return null;
  } catch {
    return null;
  }
}

const ESC = (s: string) => s.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c] ?? c));

export function sceneToStandaloneHtml(scene: VizScene): string {
  const style = typeof document !== "undefined" ? getComputedStyle(document.documentElement) : null;
  const tokens = ["--canvas", "--surface", "--ground", "--text", "--muted", "--accent", "--line"]
    .map((k) => `${k}:${style?.getPropertyValue(k).trim() || ""}`).filter((s) => !s.endsWith(":")).join(";");
  const body = scene.kind === "matrix-attention"
    ? `<p>Tokens: ${scene.tokens.map(ESC).join(" · ")}</p>${scene.explanation ? `<p class="muted">${ESC(scene.explanation)}</p>` : ""}`
    : scene.kind === "stepper-flow"
      ? `<ol>${scene.steps.map((s) => `<li><strong>${ESC(s.title)}</strong>: ${ESC(s.description)}</li>`).join("")}</ol>`
      : `<ul>${scene.curves.map((c) => `<li><strong>${ESC(c.label)}</strong>: <code>${ESC(c.expr)}</code></li>`).join("")}</ul>`;
  return `<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><title>${ESC(scene.title)}</title><style>:root{${tokens}}body{margin:24px;background:var(--canvas,#faf9f5);color:var(--text,#141413);font:14px/1.6 system-ui,sans-serif}.card{max-width:760px;margin:0 auto;padding:20px;background:var(--ground,#fff);border:1px solid var(--border,#e6dfd8);border-radius:12px}.muted{color:var(--muted,#6c6a64)}</style></head><body><div class="card"><h2>${ESC(scene.title)}</h2>${scene.subtitle ? `<p class="muted">${ESC(scene.subtitle)}</p>` : ""}${body}</div></body></html>`;
}
