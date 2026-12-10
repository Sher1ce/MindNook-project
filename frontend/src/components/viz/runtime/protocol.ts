export type VizPhase = "predict" | "manipulate" | "transfer" | "review";

export type VizHostInboundMessage =
  | { type: "mindnook:canvas-error"; id: string; message: string }
  | { type: "mindnook:canvas-height"; id: string; height: number }
  | { type: "mindnook:canvas-interact"; id: string; action: string; params?: Record<string, number | string | boolean> }
  | { type: "mindnook:canvas-outcome"; id: string; summary: string; values?: Record<string, number | string | boolean> }
  | { type: "mindnook:canvas-state"; id: string; state: Record<string, number | string | boolean> }
  | { type: "mindnook:canvas-escape"; id: string };

export type VizHostOutboundMessage =
  | { type: "mindnook:theme-change"; id: string; tokens: Record<string, string>; isDark: boolean }
  | { type: "mindnook:phase"; id: string; phase: VizPhase };

function isPlainRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value) && typeof value === "object" && !Array.isArray(value);
}

function sanitizeScalarRecord(raw: unknown): Record<string, number | string | boolean> | undefined {
  if (!isPlainRecord(raw)) return undefined;
  const out: Record<string, number | string | boolean> = {};
  for (const [k, v] of Object.entries(raw).slice(0, 16)) {
    const key = String(k).slice(0, 64);
    if (typeof v === "number" && Number.isFinite(v)) out[key] = v;
    else if (typeof v === "boolean") out[key] = v;
    else if (typeof v === "string") out[key] = v.slice(0, 200);
  }
  return out;
}

/**
 * 严格校验 iframe 发往宿主的协议消息：
 * 1. 验证 event.source 严格等于预期 sandboxed iframe 的 contentWindow；
 * 2. 验证 sandboxed null-origin（不信任跨源消息）；
 * 3. 白名单过滤消息类型与标量字段；iframe 消息仅用于本地 UI 反馈，严禁作掌握度证据。
 */
export function parseVizHostMessage(
  event: MessageEvent,
  expectedSource: Window | null | undefined,
  expectedCanvasId: string,
): VizHostInboundMessage | null {
  if (!expectedSource || event.source !== expectedSource) return null;
  if (event.origin !== "null" && event.origin !== window.location.origin) return null;
  if (!isPlainRecord(event.data) || event.data.id !== expectedCanvasId) return null;

  const { type } = event.data;
  if (type === "mindnook:canvas-error") {
    const message = typeof event.data.message === "string" && event.data.message.trim()
      ? event.data.message.trim().slice(0, 240)
      : "脚本运行错误";
    return { type, id: expectedCanvasId, message };
  }
  if (type === "mindnook:canvas-height") {
    const height = Number(event.data.height);
    if (!Number.isFinite(height) || height <= 0) return null;
    return { type, id: expectedCanvasId, height };
  }
  if (type === "mindnook:canvas-interact") {
    const action = typeof event.data.action === "string" ? event.data.action.trim().slice(0, 64) : "";
    if (!action) return null;
    return {
      type,
      id: expectedCanvasId,
      action,
      params: sanitizeScalarRecord(event.data.params),
    };
  }
  if (type === "mindnook:canvas-outcome") {
    const summary = typeof event.data.summary === "string" ? event.data.summary.trim().slice(0, 240) : "";
    if (!summary) return null;
    return {
      type,
      id: expectedCanvasId,
      summary,
      values: sanitizeScalarRecord(event.data.values),
    };
  }
  if (type === "mindnook:canvas-state") {
    const state = sanitizeScalarRecord(event.data.state);
    if (!state) return null;
    return { type, id: expectedCanvasId, state };
  }
  if (type === "mindnook:canvas-escape") {
    return { type, id: expectedCanvasId };
  }
  return null;
}

export function postVizOutboundMessage(target: Window | null | undefined, message: VizHostOutboundMessage): void {
  if (!target) return;
  target.postMessage(message, "*");
}
