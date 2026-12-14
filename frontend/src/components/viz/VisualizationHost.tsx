import { Suspense, lazy } from "react";
import { Sparkles, TriangleAlert } from "lucide-react";
import type { VizHostInboundMessage, VizPhase } from "../vizHostRuntime";

export const VIZ_HOST_WHITELIST = ["viz-scene", "viz-html", "viz-script"] as const;
export type VizHostMode = (typeof VIZ_HOST_WHITELIST)[number];

const VIZ_HOST_MODE_SET = new Set<string>(VIZ_HOST_WHITELIST);

const LazyVizSceneCard = lazy(() =>
  import("./VizSceneCard").then((m) => ({ default: m.VizSceneCard })),
);
const LazyInteractiveCanvasCard = lazy(() =>
  import("../InteractiveCanvasCard").then((m) => ({ default: m.InteractiveCanvasCard })),
);

export function isVisualizationHtml(source: string) {
  return /<(?:canvas|svg|script)\b/i.test(source);
}

export function isVisualizationScript(source: string) {
  return /\bgetContext\s*\(\s*["'](?:2d|webgl2?)["']|\brequestAnimationFrame\s*\(|createElement(?:NS)?\([^)]*["'](?:canvas|svg)["']/i.test(
    source,
  );
}

/**
 * 白名单解析代码块是否属于受支持的交互可视化宿主模式。
 * 未命中白名单的模式返回 null，回退为普通代码块渲染。
 */
export function resolveVisualizationMode(
  language: string,
  classList: string[],
  raw: string,
): VizHostMode | null {
  if (language === "viz-scene") return "viz-scene";
  if (
    language === "interactive-html" ||
    language === "viz-html" ||
    ((["html", "svg", "xml"].includes(language) ||
      classList.includes("html") ||
      classList.includes("svg")) &&
      isVisualizationHtml(raw))
  ) {
    return "viz-html";
  }
  if (["", "js", "javascript"].includes(language) && isVisualizationScript(raw)) {
    return "viz-script";
  }
  return null;
}

function VizHostFallback() {
  return (
    <div
      role="status"
      className="my-3 flex items-center gap-2 rounded-panel border border-line bg-ground px-3.5 py-3 text-[13px] text-muted"
    >
      <Sparkles size={14} className="animate-pulse text-accent" aria-hidden="true" />
      <span>正在加载交互可视化引擎…</span>
    </div>
  );
}

export function VisualizationHost({
  mode,
  source,
  streaming,
  regenerate,
  phase,
  onProtocolMessage,
  hideWorkspaceSave,
}: {
  mode: VizHostMode | string;
  source: string;
  streaming?: boolean;
  regenerate?: () => void;
  phase?: VizPhase;
  onProtocolMessage?: (message: VizHostInboundMessage) => void;
  hideWorkspaceSave?: boolean;
}) {
  if (!VIZ_HOST_MODE_SET.has(mode)) {
    return (
      <div
        role="status"
        className="my-3 flex items-center gap-2.5 rounded-panel border border-line bg-ground p-3 text-sm text-muted"
      >
        <TriangleAlert size={16} className="shrink-0 text-warning" aria-hidden="true" />
        <span>已拦截未列入白名单的可视化类型：{String(mode)}</span>
      </div>
    );
  }

  return (
    <Suspense fallback={<VizHostFallback />}>
      {mode === "viz-scene" ? (
        <LazyVizSceneCard source={source} streaming={streaming} regenerate={regenerate} />
      ) : (
        <LazyInteractiveCanvasCard
          source={source}
          rawScript={mode === "viz-script"}
          phase={phase}
          onProtocolMessage={onProtocolMessage}
          hideWorkspaceSave={hideWorkspaceSave}
        />
      )}
    </Suspense>
  );
}
