import { useContext, useMemo, useState } from "react";
import { Download, Maximize2, RotateCcw, Sparkles, TriangleAlert } from "lucide-react";
import { CanvasPreviewContext } from "../InteractiveCanvasCard";
import { Modal } from "../Modal";
import { FunctionPlotViz } from "./FunctionPlotViz";
import { MatrixAttentionViz } from "./MatrixAttentionViz";
import { StepperFlowViz } from "./StepperFlowViz";
import { parseVizScene, sceneToStandaloneHtml, type VizScene } from "./types";

function SceneBody({ scene, runKey }: { scene: VizScene; runKey: number }) {
  if (scene.kind === "matrix-attention") {
    return <MatrixAttentionViz key={runKey} scene={scene} />;
  }
  if (scene.kind === "stepper-flow") {
    return <StepperFlowViz key={runKey} scene={scene} />;
  }
  return <FunctionPlotViz key={runKey} scene={scene} />;
}

export function VizSceneCard({
  source,
  streaming,
  regenerate,
}: {
  source: string;
  streaming?: boolean;
  regenerate?: () => void;
}) {
  const ctx = useContext(CanvasPreviewContext);
  const isStreaming = streaming ?? ctx.streaming ?? false;
  const onRegenerate = regenerate ?? ctx.regenerate;
  const [runKey, setRunKey] = useState(0);
  const [zoom, setZoom] = useState(false);

  const scene = useMemo(() => (isStreaming ? null : parseVizScene(source)), [source, isStreaming]);

  const handleExportHtml = () => {
    if (!scene) return;
    const html = sceneToStandaloneHtml(scene);
    const safeName = scene.title.replace(/[\\/:*?"<>|\s]+/g, "_").replace(/^[._]+|[._]+$/g, "") || "交互演示";
    const blob = new Blob([html], { type: "text/html;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${safeName}.html`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const pillBtn = "inline-flex h-7 items-center gap-1 rounded-full px-2 text-[12px] text-muted transition-colors hover:bg-surface hover:text-text disabled:opacity-50";

  if (isStreaming) {
    return (
      <div role="status" className="my-3 rounded-panel border border-line bg-ground p-4">
        <div className="mb-3 flex items-center gap-2 text-[13px] text-muted">
          <Sparkles size={14} className="animate-pulse text-accent" aria-hidden="true" />
          <span>正在构建交互可视化…</span>
        </div>
        <div className="space-y-2.5 animate-pulse">
          <div className="h-4 w-2/5 rounded bg-surface" />
          <div className="h-28 w-full rounded-lg bg-surface" />
          <div className="flex gap-2">
            <div className="h-6 w-16 rounded-full bg-surface" />
            <div className="h-6 w-20 rounded-full bg-surface" />
          </div>
        </div>
      </div>
    );
  }

  if (!scene) {
    return (
      <div role="status" className="my-3 flex flex-wrap items-center gap-3 rounded-panel border border-line bg-ground p-3 text-sm">
        <TriangleAlert size={16} className="shrink-0 text-warning" aria-hidden="true" />
        <div className="min-w-0 flex-1">
          <p className="font-medium text-text">可视化数据解析失败</p>
          <p className="text-[13px] text-muted">当前场景 JSON 格式不完整，可尝试重新生成。</p>
        </div>
        <button
          type="button"
          className={pillBtn}
          onClick={onRegenerate ?? (() => setRunKey((k) => k + 1))}
        >
          <RotateCcw size={13} aria-hidden="true" />
          {onRegenerate ? "重新生成" : "重试"}
        </button>
      </div>
    );
  }

  return (
    <div className="group/viz relative my-3 rounded-panel border border-line bg-ground p-4">
      <div className="pointer-events-none absolute right-2.5 top-2.5 z-10 flex items-center gap-0.5 rounded-full border border-line bg-ground/90 px-1.5 py-0.5 opacity-0 shadow-sm backdrop-blur-sm transition-opacity duration-150 group-hover/viz:pointer-events-auto group-hover/viz:opacity-100 group-focus-within/viz:pointer-events-auto group-focus-within/viz:opacity-100">
        <button type="button" className={pillBtn} onClick={() => setRunKey((k) => k + 1)}>
          <RotateCcw size={12} aria-hidden="true" />重播
        </button>
        <button type="button" className={pillBtn} aria-label="放大查看" onClick={() => setZoom(true)}>
          <Maximize2 size={12} aria-hidden="true" />放大查看
        </button>
        <button type="button" className={pillBtn} onClick={handleExportHtml}>
          <Download size={12} aria-hidden="true" />导出 HTML
        </button>
      </div>

      <SceneBody scene={scene} runKey={runKey} />

      {zoom && (
        <Modal title={scene.title} onClose={() => setZoom(false)}>
          <div className="p-2">
            <SceneBody scene={scene} runKey={runKey} />
          </div>
        </Modal>
      )}
    </div>
  );
}
