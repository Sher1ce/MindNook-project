import { useEffect, useId, useRef, useState } from "react";
import { TriangleAlert } from "lucide-react";
import {
  buildSandboxedCanvasPreview,
  CANVAS_IFRAME_REFERRER_POLICY,
  CANVAS_IFRAME_SANDBOX,
  type CanvasSandboxResult,
} from "../../utils/canvasSandbox";
import {
  parseVizHostMessage,
  postVizOutboundMessage,
  readVizThemeState,
} from "../vizHostRuntime";

interface CanvasHtmlPreviewProps {
  source: string;
  title: string;
}

/**
 * MindNook Canvas 侧栏的受控 HTML 沙箱预览：
 * 与 InteractiveCanvasCard 复用同一套白名单清洗、CSP 限制与主题同步机制。
 */
export function CanvasHtmlPreview({ source, title }: CanvasHtmlPreviewProps) {
  const canvasId = useId();
  const frameRef = useRef<HTMLIFrameElement>(null);
  const [runtimeError, setRuntimeError] = useState("");
  const [loadFailed, setLoadFailed] = useState(false);
  const [result, setResult] = useState<CanvasSandboxResult>(() =>
    buildSandboxedCanvasPreview({
      source,
      canvasId,
      fallbackTitle: title,
      requireVizElement: false,
    }),
  );

  useEffect(() => {
    const preference = window.matchMedia("(prefers-reduced-motion: reduce)");
    const render = () => {
      setRuntimeError("");
      setLoadFailed(false);
      try {
        setResult(
          buildSandboxedCanvasPreview({
            source,
            canvasId,
            reduceMotion: preference.matches,
            fallbackTitle: title,
            requireVizElement: false,
          }),
        );
      } catch {
        setResult({ ok: false, reason: "HTML 解析失败，无法构建安全预览。" });
      }
    };
    render();
    preference.addEventListener("change", render);

    const syncTheme = () => {
      const next = readVizThemeState();
      postVizOutboundMessage(frameRef.current?.contentWindow, {
        type: "mindnook:theme-change",
        id: canvasId,
        tokens: next.tokens,
        isDark: next.isDark,
      });
    };
    const observer = new MutationObserver(syncTheme);
    observer.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["data-theme", "class", "style"],
    });
    return () => {
      preference.removeEventListener("change", render);
      observer.disconnect();
    };
  }, [source, title, canvasId]);

  useEffect(() => {
    const onMessage = (event: MessageEvent) => {
      const msg = parseVizHostMessage(event, frameRef.current?.contentWindow, canvasId);
      if (msg?.type === "mindnook:canvas-error") {
        setRuntimeError(msg.message);
      }
    };
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, [canvasId]);

  const errorMessage = !result.ok ? result.reason : runtimeError || (loadFailed ? "沙箱预览加载失败。" : "");
  if (!result.ok || errorMessage) {
    return (
      <div
        role="status"
        className="flex items-start gap-2 rounded-control border border-cinnabar/35 bg-cinnabar-soft/70 p-3 text-[12px] text-cinnabar"
      >
        <TriangleAlert size={14} className="mt-0.5 shrink-0" aria-hidden="true" />
        <div className="min-w-0 flex-1 space-y-0.5">
          <p className="font-medium">交互画板预览已拦截或报错</p>
          <p className="break-words text-[11px] opacity-90">{errorMessage}</p>
        </div>
      </div>
    );
  }

  return (
    <div className="overflow-hidden rounded-control border border-rule bg-ground">
      <iframe
        ref={frameRef}
        title={result.preview.title}
        sandbox={CANVAS_IFRAME_SANDBOX}
        referrerPolicy={CANVAS_IFRAME_REFERRER_POLICY}
        srcDoc={result.preview.html}
        onError={() => setLoadFailed(true)}
        className="block h-72 w-full border-0"
      />
    </div>
  );
}
