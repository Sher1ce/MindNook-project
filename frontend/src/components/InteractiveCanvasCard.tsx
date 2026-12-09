import { createContext, useContext, useEffect, useId, useRef, useState } from "react";
import { Download, Maximize2, RotateCcw, Save, Sparkles, TriangleAlert } from "lucide-react";
import { api } from "../api/client";
import { Modal } from "./Modal";
import { useToast } from "./Toast";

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

const THEME_TOKENS = ["--canvas", "--surface", "--ground", "--text", "--muted", "--accent", "--accent-ink", "--border", "--line"] as const;

function readThemeState(): { css: string; isDark: boolean; tokens: Record<string, string> } {
  const style = getComputedStyle(document.documentElement);
  const tokens: Record<string, string> = {};
  for (const name of THEME_TOKENS) {
    const val = style.getPropertyValue(name).trim();
    if (val) tokens[name] = val;
  }
  if (!tokens["--line"] && tokens["--border"]) tokens["--line"] = tokens["--border"];
  const ground = tokens["--ground"] || "#ffffff";
  const rgb = ground.match(/[a-f\d]{2}/gi)?.map((part) => parseInt(part, 16));
  const isDark = Boolean(rgb?.length === 3 && rgb[0] * 0.299 + rgb[1] * 0.587 + rgb[2] * 0.114 < 128);
  const vars = Object.entries(tokens).map(([k, v]) => `${k}:${v}`).join(";");
  return { css: `:root{color-scheme:${isDark ? "dark" : "light"}${vars ? ";" + vars : ""}}`, isDark, tokens };
}

function buildPreviewStyle(themeCss: string): string {
  return [
    themeCss,
    "html,body{margin:0;padding:12px;overflow:hidden;background:transparent!important;color:var(--text,#141413)!important;font:14px/1.6 system-ui,sans-serif;font-variant-numeric:tabular-nums}",
    "*,*::before,*::after{box-sizing:border-box}",
    "canvas,svg{max-width:100%;height:auto;vertical-align:middle}",
    ".mn-card{background:var(--surface,#f5f0e8);border:1px solid var(--line,var(--border,#e6dfd8));border-radius:10px;padding:12px;color:var(--text,#141413)}",
    ".mn-btn{display:inline-flex;align-items:center;gap:6px;padding:6px 12px;border-radius:999px;border:1px solid var(--line,var(--border,#e6dfd8));background:var(--ground,#fff);color:var(--text,#141413);font:inherit;font-size:12px;cursor:pointer}",
    ".mn-btn:hover{border-color:var(--accent,#2f5d50);color:var(--accent,#2f5d50)}",
    ".mn-btn-primary{background:var(--accent,#2f5d50);color:var(--accent-ink,#fff);border-color:var(--accent,#2f5d50)}",
    ".mn-slider{accent-color:var(--accent,#2f5d50);cursor:pointer}",
    'html[data-mn-light="1"] [style*="background:#0"],html[data-mn-light="1"] [style*="background: #0"],html[data-mn-light="1"] [style*="background:#1"],html[data-mn-light="1"] [style*="background: #1"],html[data-mn-light="1"] [style*="background-color:#0"],html[data-mn-light="1"] [style*="background-color: #0"],html[data-mn-light="1"] [style*="background-color:#1"],html[data-mn-light="1"] [style*="background-color: #1"],html[data-mn-light="1"] [style*="background:black"],html[data-mn-light="1"] [style*="background: black"]{background:var(--surface,#f5f0e8)!important;color:var(--text,#141413)!important}',
    "@media(prefers-reduced-motion:reduce){*,*::before,*::after{animation:none!important;transition:none!important}}",
  ].join("");
}

function buildSdkAndObserverScript(canvasId: string, tokens: Record<string, string>, isDark: boolean): string {
  const serializedId = JSON.stringify(canvasId);
  const serializedTokens = JSON.stringify(tokens);
  return `<script>(function(){var id=${serializedId};`
    + `var t=${serializedTokens};`
    + `window.MindNookViz={tokens:t,isDark:${isDark ? "true" : "false"},`
    + `theme:"${isDark ? "dark" : "light"}",getPalette:function(){return t;},reportHeight:measure,onThemeChange:function(){},`
    + `themeVar:function(n,f){return t[n]||getComputedStyle(document.documentElement).getPropertyValue(n).trim()||f||"";},`
    + `setupCanvas:function(c,w,h){if(!c)return null;var r=c.getBoundingClientRect();var cw=w||r.width||c.width||600;var ch=h||r.height||c.height||260;var d=Math.min(window.devicePixelRatio||1,2);c.width=Math.round(cw*d);c.height=Math.round(ch*d);if(!c.style.width)c.style.width=cw+"px";if(!c.style.height)c.style.height=ch+"px";var ctx=c.getContext("2d");if(ctx&&ctx.setTransform)ctx.setTransform(d,0,0,d,0,0);return{ctx:ctx,width:cw,height:ch,dpr:d};}};`
    + `function post(tp,x){try{var m={type:tp,id:id};if(x){for(var k in x)m[k]=x[k];}window.parent.postMessage(m,"*");}catch(e){}}`
    + `function reportError(e){post("mindnook:canvas-error",{message:String((e&&(e.message||e.reason))||"脚本运行错误").slice(0,240)});}`
    + `window.addEventListener("error",reportError);`
    + `window.addEventListener("unhandledrejection",reportError);`
    + `function measure(){var d=document.documentElement,b=document.body;var h=Math.max(d?d.scrollHeight:0,b?b.scrollHeight:0);if(h>0)post("mindnook:canvas-height",{height:h});}`
    + `function attach(){if(typeof ResizeObserver!=="undefined"&&document.body){new ResizeObserver(measure).observe(document.body);}measure();}`
    + `if(document.readyState==="loading"){document.addEventListener("DOMContentLoaded",attach);}else{attach();}`
    + `window.addEventListener("load",measure);setTimeout(measure,60);})();</script>`;
}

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
  const theme = readThemeState();
  const html = `<!doctype html><html lang="zh-CN"${theme.isDark ? "" : ' data-mn-light="1"'}><head><meta charset="utf-8">`
    + '<meta http-equiv="Content-Security-Policy" content="' + CSP + '"><style>' + buildPreviewStyle(theme.css)
    + "</style>" + buildSdkAndObserverScript(canvasId, theme.tokens, theme.isDark) + "</head><body>" + template.innerHTML + "</body></html>";
  return { html, title };
}

type Preview = { html: string; title: string };
type PreviewAttempt = { source: string; key: number; preview: Preview | null };

export function InteractiveCanvasCard({ source, rawScript = false }: { source: string; rawScript?: boolean }) {
  const notify = useToast();
  const canvasId = useId();
  const { streaming, regenerate, sendFixPrompt } = useContext(CanvasPreviewContext);
  const frame = useRef<HTMLIFrameElement>(null);
  const zoomFrame = useRef<HTMLIFrameElement>(null);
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
    const themeObserver = new MutationObserver(render);
    themeObserver.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme", "class", "style"] });
    return () => {
      preference.removeEventListener("change", render);
      themeObserver.disconnect();
    };
  }, [source, runKey, rawScript, streaming, canvasId]);

  useEffect(() => {
    const onMessage = (event: MessageEvent) => {
      if (!event.source || (event.source !== frame.current?.contentWindow && event.source !== zoomFrame.current?.contentWindow)) return;
      const data = event.data as { type?: string; id?: string; height?: unknown; message?: unknown } | null;
      if (!data || data.id !== canvasId) return;
      if (data.type === "mindnook:canvas-error") {
        setRuntimeError((typeof data.message === "string" && data.message.slice(0, 240)) || "脚本运行错误");
        setZoom(false);
        return;
      }
      if (data.type === "mindnook:canvas-height") {
        const raw = Number(data.height);
        if (Number.isFinite(raw) && raw > 0) {
          setFrameHeight(Math.min(MAX_FRAME_HEIGHT, Math.max(MIN_FRAME_HEIGHT, Math.ceil(raw))));
        }
      }
    };
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, [canvasId]);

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

  const pillBtn = "inline-flex h-7 items-center gap-1 rounded-full px-2 text-[12px] text-muted transition-colors hover:bg-surface hover:text-text disabled:opacity-50";
  if (failed) {
    return (
      <div role="status" className="my-3 flex flex-wrap items-center gap-3 rounded-panel border border-line bg-ground p-3 text-sm">
        <TriangleAlert size={16} className="shrink-0 text-warning" aria-hidden="true" />
        <div className="min-w-0 flex-1">
          <p className="font-medium text-text">演示暂时无法预览</p>
          <p className="break-words text-[13px] text-muted">{renderError || "请重新生成可直接预览的 HTML 或 SVG 动画。"}</p>
        </div>
        {renderError && sendFixPrompt && (
          <button type="button" className={pillBtn} onClick={() => sendFixPrompt(
            "刚才生成的交互画板运行报错：" + renderError + "，请修复这段代码并重新输出。",
          )}>
            把报错发给 AI 修复
          </button>
        )}
        <button type="button" className={pillBtn} onClick={regenerate ?? (() => setRunKey((key) => key + 1))}
          disabled={rawScript && !regenerate}>
          <RotateCcw size={13} aria-hidden="true" />{regenerate ? "重新生成" : "重试预览"}
        </button>
      </div>
    );
  }

  if (streaming || !preview) {
    return (
      <div role="status" className="my-3 rounded-panel border border-line bg-ground p-4">
        <div className="mb-3 flex items-center gap-2 text-[13px] text-muted">
          <Sparkles size={14} className="animate-pulse text-accent" aria-hidden="true" />
          <span>正在构建交互演示…</span>
        </div>
        <div className="space-y-2.5 animate-pulse">
          <div className="h-4 w-1/3 rounded bg-surface" />
          <div className="h-32 w-full rounded-lg bg-surface" />
        </div>
      </div>
    );
  }

  return (
    <div className="group/canvas relative my-3 overflow-hidden rounded-panel border border-line bg-ground">
      <div className="pointer-events-none absolute right-2.5 top-2.5 z-10 flex items-center gap-0.5 rounded-full border border-line bg-ground/90 px-1.5 py-0.5 opacity-0 shadow-sm backdrop-blur-sm transition-opacity duration-150 group-hover/canvas:pointer-events-auto group-hover/canvas:opacity-100 group-focus-within/canvas:pointer-events-auto group-focus-within/canvas:opacity-100">
        <button type="button" className={pillBtn} onClick={() => setRunKey((key) => key + 1)}>
          <RotateCcw size={12} aria-hidden="true" />重播
        </button>
        <button type="button" className={pillBtn} aria-label="放大查看" onClick={() => setZoom(true)}>
          <Maximize2 size={12} aria-hidden="true" />放大
        </button>
        <button type="button" className={pillBtn} onClick={exportHtml}>
          <Download size={12} aria-hidden="true" />导出 HTML
        </button>
        <button type="button" className={pillBtn} disabled={saving} onClick={() => void save()}>
          <Save size={12} aria-hidden="true" />存工作区
        </button>
      </div>
      <iframe
        key={runKey}
        ref={frame}
        title={preview.title}
        sandbox="allow-scripts"
        referrerPolicy="no-referrer"
        srcDoc={preview.html}
        onError={() => setLoadFailed(true)}
        style={{ height: `${frameHeight}px` }}
        className="block w-full overflow-hidden border-0 transition-[height] duration-200 ease-out motion-reduce:transition-none"
      />
      {zoom && (
        <Modal title={preview.title} onClose={() => setZoom(false)}>
          <iframe
            ref={zoomFrame}
            title={preview.title + "（放大）"}
            sandbox="allow-scripts"
            referrerPolicy="no-referrer"
            srcDoc={preview.html}
            onError={() => { setLoadFailed(true); setZoom(false); }}
            className="block h-[65dvh] w-full border-0"
          />
        </Modal>
      )}
    </div>
  );
}
