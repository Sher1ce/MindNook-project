import { createContext, useContext, useEffect, useId, useRef, useState } from "react";
import { Download, HelpCircle, Maximize2, Minimize2, RotateCcw, Save, Sparkles, TriangleAlert } from "lucide-react";
import { api } from "../api/client";
import { useToast } from "./Toast";
import {
  buildVizPreviewStyle,
  buildVizSdkScript,
  parseVizHostMessage,
  postVizOutboundMessage,
  readVizThemeState,
  type VizHostInboundMessage,
  type VizPhase,
} from "./vizHostRuntime";

export const CanvasPreviewContext = createContext<{
  streaming?: boolean;
  regenerate?: () => void;
  sendFixPrompt?: (prompt: string) => void;
}>({});

const HTML_ELEMENTS = new Set("title style script div section article header footer main span p br hr h1 h2 h3 h4 strong em small sub sup ol ul li dl dt dd figure figcaption table thead tbody tr th td details summary label input output button select option canvas".split(" "));
const SVG_ELEMENTS = new Set("svg title desc defs g rect circle ellipse line polyline polygon path text tspan lineargradient radialgradient stop pattern clippath mask marker use animate animatetransform animatemotion mpath".split(" "));
const SVG_ANIMATIONS = new Set(["animate", "animatetransform", "animatemotion", "mpath"]);
const CSP = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; connect-src 'none'; form-action 'none'; base-uri 'none';";
const MIN_FRAME_HEIGHT = 180;
const MAX_FRAME_HEIGHT = 760;
const DEFAULT_FRAME_HEIGHT = 260;

export function isVisualizationHtml(source: string) {
  return /<(?:canvas|svg|script)\b/i.test(source);
}

export function isVisualizationScript(source: string) {
  return /\bgetContext\s*\(\s*["'](?:2d|webgl2?)["']|\brequestAnimationFrame\s*\(|createElement(?:NS)?\([^)]*["'](?:canvas|svg)["']/i.test(source);
}

function parsePreview(source: string, reduce: boolean, canvasId: string): { html: string; title: string } | null {
  const template = document.createElement("template");
  template.innerHTML = source;
  const title = (source.match(/<!--\s*title:\s*(.*?)\s*-->/i)?.[1]
    ?? template.content.querySelector("title")?.textContent)?.trim().slice(0, 60) || "交互演示";

  if (template.content.querySelector("iframe, object, embed, link, script[src]")) return null;
  if (/<svg\b/i.test(source) && !/<\/svg\s*>/i.test(source) && !/<svg\b[^>]*\/\s*>/i.test(source)) return null;

  for (const scriptEl of template.content.querySelectorAll("script")) {
    const scriptType = (scriptEl.getAttribute("type") ?? "").trim().toLowerCase();
    if (scriptType && !["text/javascript", "application/javascript", "text/ecmascript"].includes(scriptType)) {
      return null;
    }
    const code = scriptEl.textContent ?? "";
    if (code.trim()) {
      try {
        // Pre-validate inline script syntax before mounting into the sandboxed iframe.
        new Function(code);
      } catch {
        return null;
      }
    }
  }

  for (const element of template.content.querySelectorAll("*")) {
    const tag = element.localName.toLowerCase();
    const svg = element.namespaceURI === "http://www.w3.org/2000/svg";
    if (!(svg ? SVG_ELEMENTS : HTML_ELEMENTS).has(tag) || (reduce && svg && SVG_ANIMATIONS.has(tag))) {
      element.remove();
      continue;
    }
    if (tag === "script") {
      for (const attribute of Array.from(element.attributes)) {
        if (attribute.name.toLowerCase() !== "type") element.removeAttributeNode(attribute);
      }
      continue;
    }
    for (const attribute of Array.from(element.attributes)) {
      const name = attribute.name.toLowerCase();
      if (name === "href" || name === "xlink:href") {
        if (!svg || !/^#[\w.:-]+$/.test(attribute.value)) element.removeAttributeNode(attribute);
      } else if (name.startsWith("on") || /^(?:src|srcset|action|formaction|data|poster|ping|target|background|xml:base)$/.test(name)) {
        element.removeAttributeNode(attribute);
      }
    }
  }

  if (!template.content.querySelector("svg, canvas, style, script") || !template.content.querySelector(":not(style, title)")) return null;
  const theme = readVizThemeState();
  const html = `<!doctype html><html lang="zh-CN"${theme.isDark ? "" : ' data-mn-light="1"'}><head><meta charset="utf-8">`
    + '<meta http-equiv="Content-Security-Policy" content="' + CSP + '"><style>' + buildVizPreviewStyle(theme.css)
    + "</style>" + buildVizSdkScript(canvasId, theme.tokens, theme.isDark) + "</head><body>" + template.innerHTML + "</body></html>";
  return { html, title };
}

type Preview = { html: string; title: string };
type PreviewAttempt = { source: string; key: number; preview: Preview | null };

export function InteractiveCanvasCard({
  source,
  rawScript = false,
  phase,
  onProtocolMessage,
  hideWorkspaceSave = false,
}: {
  source: string;
  rawScript?: boolean;
  phase?: VizPhase;
  onProtocolMessage?: (message: VizHostInboundMessage) => void;
  hideWorkspaceSave?: boolean;
}) {
  const notify = useToast();
  const canvasId = useId();
  const { streaming, regenerate, sendFixPrompt } = useContext(CanvasPreviewContext);
  const frame = useRef<HTMLIFrameElement>(null);
  const zoomBtnRef = useRef<HTMLButtonElement>(null);
  const protocolCallbackRef = useRef(onProtocolMessage);
  protocolCallbackRef.current = onProtocolMessage;

  const [attempt, setAttempt] = useState<PreviewAttempt | null>(null);
  const [runKey, setRunKey] = useState(0);
  const [zoom, setZoom] = useState(false);
  const [saving, setSaving] = useState(false);
  const [loadFailed, setLoadFailed] = useState(false);
  const [runtimeError, setRuntimeError] = useState("");
  const [frameHeight, setFrameHeight] = useState(DEFAULT_FRAME_HEIGHT);

  useEffect(() => {
    if (streaming || rawScript) return;
    const preference = window.matchMedia("(prefers-reduced-motion: reduce)");
    function render() {
      setLoadFailed(false);
      setRuntimeError("");
      setFrameHeight(DEFAULT_FRAME_HEIGHT);
      try {
        setAttempt({ source, key: runKey, preview: parsePreview(source, preference.matches, canvasId) });
      } catch {
        setAttempt({ source, key: runKey, preview: null });
      }
    }
    render();
    preference.addEventListener("change", render);
    const syncTheme = () => {
      const next = readVizThemeState();
      postVizOutboundMessage(frame.current?.contentWindow, {
        type: "mindnook:theme-change",
        id: canvasId,
        tokens: next.tokens,
        isDark: next.isDark,
      });
    };
    const themeObserver = new MutationObserver(syncTheme);
    themeObserver.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme", "class", "style"] });
    return () => {
      preference.removeEventListener("change", render);
      themeObserver.disconnect();
    };
  }, [source, runKey, rawScript, streaming, canvasId]);

  useEffect(() => {
    if (!phase) return;
    postVizOutboundMessage(frame.current?.contentWindow, {
      type: "mindnook:phase",
      id: canvasId,
      phase,
    });
  }, [phase, canvasId]);

  useEffect(() => {
    const onMessage = (event: MessageEvent) => {
      const msg = parseVizHostMessage(event, frame.current?.contentWindow, canvasId);
      if (!msg) return;
      if (msg.type === "mindnook:canvas-error") {
        setRuntimeError(msg.message);
        setZoom(false);
        return;
      }
      if (msg.type === "mindnook:canvas-height") {
        setFrameHeight(Math.min(MAX_FRAME_HEIGHT, Math.max(MIN_FRAME_HEIGHT, Math.ceil(msg.height))));
        return;
      }
      if (msg.type === "mindnook:canvas-escape") {
        setZoom(false);
        requestAnimationFrame(() => zoomBtnRef.current?.focus({ preventScroll: true }));
        return;
      }
      protocolCallbackRef.current?.(msg);
    };
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, [canvasId]);

  useEffect(() => {
    if (!zoom) return;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setZoom(false);
        requestAnimationFrame(() => zoomBtnRef.current?.focus({ preventScroll: true }));
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      document.body.style.overflow = prevOverflow;
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [zoom]);

  const current = attempt?.source === source && attempt.key === runKey ? attempt : null;
  const preview = current?.preview;
  const renderError = runtimeError || (loadFailed ? "渲染失败" : "");
  const failed = !streaming && (rawScript || (current !== null && !preview) || renderError);

  const save = async () => {
    if (!preview) return;
    const name = preview.title.replace(/[\\/:*?"<>|\s]+/g, "_").replace(/^[._]+|[._]+$/g, "") || "交互演示";
    setSaving(true);
    try {
      await api.workspaceWrite("交互演示/" + name + ".html", preview.html);
      notify("已存入工作区：交互演示/" + name + ".html", "success");
    } catch (error) {
      notify(error instanceof Error ? "保存失败：" + error.message : "保存失败");
    } finally {
      setSaving(false);
    }
  };

  const exportHtml = () => {
    if (!preview) return;
    const name = preview.title.replace(/[\\/:*?"<>|\s]+/g, "_").replace(/^[._]+|[._]+$/g, "") || "交互演示";
    const blob = new Blob([preview.html], { type: "text/html;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${name}.html`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const toggleZoom = () => {
    setZoom((prev) => {
      const next = !prev;
      if (!next) requestAnimationFrame(() => zoomBtnRef.current?.focus({ preventScroll: true }));
      return next;
    });
  };

  const pillBtn = "mn-press inline-flex h-7 items-center gap-1 rounded-full px-2 text-[12px] text-muted transition-colors hover:bg-surface hover:text-text disabled:opacity-50";
  if (failed) {
    return (
      <div role="status" className="my-3 flex flex-wrap items-center gap-3 rounded-panel border border-line bg-ground p-3 text-sm">
        <TriangleAlert size={16} className="shrink-0 text-warning" aria-hidden="true" />
        <div className="min-w-0 flex-1">
          <p className="font-medium text-text">演示暂时无法预览</p>
          <p className="break-words text-[13px] text-muted">{renderError || "请重新生成可直接预览的 HTML 或 SVG 动画。"}</p>
        </div>
        {renderError && sendFixPrompt && (
          <button
            type="button"
            className={pillBtn}
            onClick={() => sendFixPrompt("刚才生成的交互画板运行报错：" + renderError + "，请修复这段代码并重新输出。")}
          >
            把报错发给 AI 修复
          </button>
        )}
        <button
          type="button"
          className={pillBtn}
          onClick={regenerate ?? (() => setRunKey((key) => key + 1))}
          disabled={rawScript && !regenerate}
        >
          <RotateCcw size={13} aria-hidden="true" />{regenerate ? "重新生成" : "重试预览"}
        </button>
      </div>
    );
  }

  if (streaming || !preview) {
    return (
      <div role="status" className="my-3 rounded-panel border border-line bg-ground p-4" style={{ minHeight: `${DEFAULT_FRAME_HEIGHT}px` }}>
        <div className="mb-3 flex items-center gap-2 text-[13px] text-muted">
          <Sparkles size={14} className="animate-pulse text-accent" aria-hidden="true" />
          <span>正在构建交互演示…</span>
        </div>
        <div className="progress-indeterminate mb-3 h-1 w-full overflow-hidden rounded-full bg-surface">
          <span className="block h-full w-1/3 rounded-full bg-accent" />
        </div>
        <div className="mn-skeleton space-y-2.5">
          <div className="h-4 w-1/3 rounded bg-surface" />
          <div className="h-[172px] w-full rounded-lg bg-surface" />
        </div>
      </div>
    );
  }

  return (
    <div className="relative my-3" style={zoom ? { minHeight: `${frameHeight}px` } : undefined}>
      {zoom && (
        <div
          className="fixed inset-0 z-40 bg-text/35 backdrop-blur-[2px]"
          onClick={toggleZoom}
          aria-hidden="true"
        />
      )}
      <div
        role={zoom ? "dialog" : undefined}
        aria-modal={zoom ? true : undefined}
        aria-label={zoom ? preview.title : undefined}
        className={
          zoom
            ? "mn-canvas-zoomed fixed inset-3 z-50 flex flex-col overflow-hidden rounded-panel border border-line bg-ground shadow-float sm:inset-6"
            : "group/canvas mn-reveal relative overflow-hidden rounded-panel border border-line bg-ground"
        }
      >
        <div
          className={
            zoom
              ? "flex shrink-0 flex-wrap items-center justify-between gap-2 border-b border-line bg-canvas/90 px-3 py-2"
              : "mb-1 flex flex-wrap items-center justify-end gap-0.5 border-b border-line/70 bg-canvas/80 px-2 py-1 sm:absolute sm:right-2.5 sm:top-2.5 sm:z-10 sm:mb-0 sm:rounded-full sm:border sm:border-line sm:bg-ground/90 sm:px-1.5 sm:py-0.5 sm:opacity-85 sm:shadow-sm sm:backdrop-blur-sm sm:transition-opacity sm:duration-150 sm:group-hover/canvas:opacity-100 sm:group-focus-within/canvas:opacity-100"
          }
        >
          {zoom && <span className="min-w-0 truncate text-sm font-medium text-text">{preview.title}</span>}
          <div className="flex flex-wrap items-center gap-0.5">
            {sendFixPrompt && (
              <button
                type="button"
                className={pillBtn}
                onClick={() => sendFixPrompt(`请结合刚才「${preview.title}」的交互演示，出 1 道概念理解小题检验我是否真正掌握了。`)}
              >
                <HelpCircle size={12} aria-hidden="true" />出题检验
              </button>
            )}
            <button type="button" className={pillBtn} onClick={() => setRunKey((key) => key + 1)}>
              <RotateCcw size={12} aria-hidden="true" />重播
            </button>
            <button
              ref={zoomBtnRef}
              type="button"
              className={pillBtn}
              aria-label={zoom ? "退出放大" : "放大查看"}
              onClick={toggleZoom}
            >
              {zoom ? <Minimize2 size={12} aria-hidden="true" /> : <Maximize2 size={12} aria-hidden="true" />}
              {zoom ? "退出放大" : "放大"}
            </button>
            <button type="button" className={pillBtn} onClick={exportHtml}>
              <Download size={12} aria-hidden="true" />导出 HTML
            </button>
            {!hideWorkspaceSave && (
              <button type="button" className={pillBtn} disabled={saving} onClick={() => void save()}>
                <Save size={12} aria-hidden="true" />存工作区
              </button>
            )}
          </div>
        </div>

        {/* 同一个 iframe 实例原地切换样式，放大/退出放大均保留内部操纵与动画状态 */}
        <iframe
          key={runKey}
          ref={frame}
          title={preview.title}
          sandbox="allow-scripts"
          referrerPolicy="no-referrer"
          srcDoc={preview.html}
          onError={() => setLoadFailed(true)}
          style={zoom ? undefined : { height: `${frameHeight}px` }}
          className={zoom ? "block min-h-0 w-full flex-1 border-0" : "block w-full overflow-hidden border-0"}
        />
      </div>
    </div>
  );
}
