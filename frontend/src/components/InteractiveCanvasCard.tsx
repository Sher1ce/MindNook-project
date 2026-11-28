import { useEffect, useId, useMemo, useRef, useState } from "react";
import { Code2, Eye, Maximize2, RotateCcw, Save, Sparkles, TriangleAlert } from "lucide-react";
import { api } from "../api/client";
import { Modal } from "./Modal";
import { useToast } from "./Toast";

const CSP = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; connect-src 'none'; form-action 'none'; base-uri 'none';";
const SKIN = `:root{color-scheme:light;--bg:#ffffff;--surface:#fafaf8;--accent:#3d6b4f;--accent-soft:#eaf3ee;--text:#1f2937;--muted:#6b7280;--line:#e8e8e4;--warn:#d97706;--danger:#dc2626}
*{box-sizing:border-box}
html,body{margin:0;padding:0;background:transparent;color:var(--text);font:14px/1.6 -apple-system,"PingFang SC","Microsoft YaHei","Noto Sans SC",system-ui,sans-serif}
body{padding:12px 14px}
.card{background:transparent;border:0;border-radius:10px;padding:0}
.controls{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin:0 0 10px 0}
.btn{border:1px solid var(--line);background:#fff;color:var(--text);border-radius:8px;padding:5px 12px;font:13px/1.4 inherit;cursor:pointer;transition:all .15s}
.btn:hover{border-color:var(--accent);color:var(--accent);background:var(--accent-soft)}
.btn:disabled{opacity:.45;cursor:not-allowed}
.btn-primary{background:var(--accent);border-color:var(--accent);color:#fff}
.btn-primary:hover{background:#2f553e;color:#fff}
.num-input{width:76px;height:30px;padding:2px 8px;border:1px solid var(--line);border-radius:8px;background:#fff;color:var(--text);font:13px/1.4 ui-monospace,Consolas,monospace;font-variant-numeric:tabular-nums;outline:none}
.num-input:focus{border-color:var(--accent);box-shadow:0 0 0 2px var(--accent-soft)}
.param-group{display:inline-flex;flex-wrap:wrap;align-items:center;gap:6px;min-width:0;max-width:100%}
.param-group .slider{flex:1 1 5.5rem;min-width:3rem;max-width:9rem;margin:0}
.seg{display:inline-flex;padding:2px;border:1px solid var(--line);border-radius:8px;background:var(--surface);gap:2px}
.seg button{border:0;background:transparent;color:var(--muted);padding:3px 9px;border-radius:6px;font:12px/1.3 inherit;cursor:pointer}
.seg button.active{background:#fff;color:var(--text);font-weight:600;box-shadow:0 1px 2px rgba(0,0,0,.05)}
.badge{display:inline-block;padding:2px 9px;border-radius:999px;background:var(--accent-soft);color:var(--accent);font-size:12px;font-weight:500;font-variant-numeric:tabular-nums}
.stage{background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:12px;min-height:110px}
.legend{display:flex;flex-wrap:wrap;gap:12px;margin-top:8px;font-size:12px;color:var(--muted)}
.legend-item{display:inline-flex;align-items:center;gap:5px}
.legend-dot{width:10px;height:10px;border-radius:999px;display:inline-block}
.step-note{margin-top:8px;padding:8px 11px;border-radius:8px;background:#fff;border:1px solid var(--line);font-size:12.5px;color:var(--text)}
.code-pane{background:#fff;border:1px solid var(--line);border-radius:10px;padding:8px 0;font:12.5px/1.6 ui-monospace,"Cascadia Code",Consolas,monospace;overflow-x:auto}
.code-line{padding:1px 10px;border-left:3px solid transparent;white-space:pre;color:var(--muted)}
.code-line.active{background:var(--accent-soft);border-left-color:var(--accent);color:var(--text);font-weight:600}
input[type="range"],.slider{appearance:none;accent-color:var(--accent);height:28px;min-width:0;max-width:100%;background:transparent;vertical-align:middle;cursor:grab}
input[type="range"]:active{cursor:grabbing}
input[type="range"]:disabled{opacity:.45;cursor:not-allowed}
input[type="range"]::-webkit-slider-runnable-track{height:5px;border-radius:999px;background:var(--line)}
input[type="range"]::-moz-range-track{height:5px;border-radius:999px;background:var(--line)}
input[type="range"]::-webkit-slider-thumb{appearance:none;width:15px;height:15px;margin-top:-5px;border:0;border-radius:50%;background:var(--accent);box-shadow:0 0 0 2px var(--surface)}
input[type="range"]::-moz-range-thumb{width:15px;height:15px;border:0;border-radius:50%;background:var(--accent);box-shadow:0 0 0 2px var(--surface)}
input[type="range"]:focus-visible{outline:2px solid var(--accent);outline-offset:2px;border-radius:8px}
@media (hover:hover) and (pointer:fine){
  input[type="range"]:enabled:hover::-webkit-slider-thumb{box-shadow:0 0 0 4px var(--accent-soft)}
  input[type="range"]:enabled:hover::-moz-range-thumb{box-shadow:0 0 0 4px var(--accent-soft)}
}`;

const SCRIPT = (id: string) => `<script>(function(){var id=${JSON.stringify(id)};
var pending=false, lastHeight=0;
function h(){
  var b=document.body,e=document.documentElement;
  // The root's viewport-height floor would add padding again after each resize.
  var rootHeight=e&&e.scrollHeight>e.clientHeight?e.scrollHeight:0;
  var bodyHeight=b?b.scrollHeight:0;
  if(document.scrollingElement===b&&bodyHeight<=window.innerHeight)bodyHeight=0;
  return Math.max(bodyHeight,rootHeight,Math.ceil(b?b.getBoundingClientRect().height:0))+16;
}
function send(){
  if(pending)return;
  pending=true;
  requestAnimationFrame(function(){
    pending=false;
    var height=h();
    if(height===lastHeight)return;
    lastHeight=height;
    try{window.parent.postMessage({type:"mindnook-viz-height",id:id,height:height},"*")}catch(_){}
  });
}
function bound(input,name){
  var value=input.getAttribute(name);
  return value!==null&&value.trim()!==""&&Number.isFinite(Number(value))?Number(value):null;
}
function addSliders(){
  var unpaired=Array.from(document.querySelectorAll('.card input[type="number"]')).filter(function(input){
    var containers=[input.closest("label"),input.closest(".param-group"),input.parentElement];
    return !containers.some(function(node){return node&&node.querySelector('input[type="range"]');});
  });
  unpaired.forEach(function(input){
    var slider=document.createElement("input");
    slider.type="range";
    slider.className="slider";
    var label=input.labels&&input.labels[0];
    var name=input.getAttribute("aria-label")||(label&&label.textContent.trim())||input.name||"数值";
    slider.setAttribute("aria-label",name+"滑块");
    var labelledBy=input.getAttribute("aria-labelledby");
    if(labelledBy)slider.setAttribute("aria-labelledby",labelledBy);
    input.classList.add("num-input");
    function sync(){
      var value=input.valueAsNumber;
      var current=Number.isFinite(value)?value:0;
      var lower=bound(input,"min"),upper=bound(input,"max"),step=bound(input,"step");
      var integer=Number.isInteger(current)&&(step===null||Number.isInteger(step));
      var effStep=step>0?step:integer?1:0.05;
      var rawLower=integer?Math.min(0,current):current-3;
      var alignedLower=step>0?Number((current-Math.max(0,Math.ceil((current-rawLower)/step))*step).toFixed(6)):rawLower;
      slider.min=lower??Math.min(alignedLower,upper??Infinity);
      slider.max=upper??Math.max(integer?Math.max(12,current*2):current+3,lower??-Infinity);
      slider.step=input.step==="any"?"any":effStep;
      slider.disabled=input.matches(":disabled")||input.readOnly;
      if(Number.isFinite(value))slider.value=input.value;
    }
    sync();
    if(label&&label.contains(input))label.after(slider);
    else input.after(slider);
    ["input","change"].forEach(function(type){
      input.addEventListener(type,sync);
      slider.addEventListener(type,function(){
        input.value=slider.value;
        input.dispatchEvent(new Event(type,{bubbles:true}));
      });
    });
  });
}
function err(m){try{window.parent.postMessage({type:"mindnook-viz-error",id:id,message:String(m)},"*")}catch(_){}}
window.onerror=function(m){err(m)};
window.addEventListener("unhandledrejection",function(e){err(e.reason&&e.reason.message||e.reason||"Unhandled rejection")});
document.addEventListener("DOMContentLoaded",function(){
  setTimeout(addSliders,0);
  send();
  if(window.ResizeObserver)new ResizeObserver(send).observe(document.body);
  if(window.MutationObserver)new MutationObserver(send).observe(document.body,{subtree:true,childList:true,characterData:true,attributes:true});
});
window.addEventListener("resize",send);
window.addEventListener("load",send);
})();</script>`;

const LATEX_MAP: Record<string, string> = {
  pi: "π", omega: "ω", varphi: "φ", phi: "φ", theta: "θ", alpha: "α", beta: "β", gamma: "γ",
  Delta: "Δ", delta: "δ", lambda: "λ", mu: "μ", sigma: "σ", infty: "∞", times: "×", cdot: "·",
  pm: "±", approx: "≈", neq: "≠", ne: "≠", leq: "≤", le: "≤", geq: "≥", ge: "≥",
  rightarrow: "→", to: "→", circ: "°", sqrt: "√", cos: "cos", sin: "sin", tan: "tan",
  ln: "ln", log: "log", lim: "lim", left: "", right: "", text: "", mathrm: "", mathbf: "",
};
const SUB_DIGITS = "₀₁₂₃₄₅₆₇₈₉";
const SUP_MAP: Record<string, string> = {
  "0": "⁰", "1": "¹", "2": "²", "3": "³", "4": "⁴", "5": "⁵", "6": "⁶", "7": "⁷", "8": "⁸", "9": "⁹",
  "+": "⁺", "-": "⁻",
};

function latexToUnicode(expr: string): string {
  let s = expr.trim();
  for (let i = 0; i < 2; i += 1) {
    s = s.replace(/\\frac\s*\{([^{}]+)\}\s*\{([^{}]+)\}/g, "($1)/($2)");
  }
  s = s.replace(/\^\s*(?:\{\s*)?\\circ(?:\s*\})?/g, "°");
  s = s.replace(/\\([a-zA-Z]+)/g, (_, cmd: string) => (cmd in LATEX_MAP ? LATEX_MAP[cmd] : cmd));
  s = s.replace(/_\{([0-9]+)\}|_([0-9])/g, (_, g1: string, g2: string) =>
    (g1 ?? g2).replace(/[0-9]/g, (d) => SUB_DIGITS[Number(d)] ?? d));
  s = s.replace(/\^\{([0-9+-]+)\}|\^([0-9])/g, (_, g1: string, g2: string) =>
    (g1 ?? g2).replace(/[0-9+-]/g, (c) => SUP_MAP[c] ?? c));
  return s.replace(/[{}]/g, "").replace(/\s{2,}/g, " ").trim();
}

export function sanitizeCanvasHtml(source: string): string {
  const parts = source.split(/(<script\b[^>]*>[\s\S]*?<\/script>|<style\b[^>]*>[\s\S]*?<\/style>)/gi);
  for (let i = 0; i < parts.length; i += 2) {
    parts[i] = parts[i]
      .replace(/\$\$([^$<>]{1,160})\$\$/g, (_, inner: string) => latexToUnicode(inner))
      .replace(/\$([^$\n<>]{1,120})\$/g, (match, inner: string) =>
        /[\\_^=+\-*/]|^[a-zA-Z]$/.test(inner.trim()) ? latexToUnicode(inner) : match);
  }
  return parts.join("");
}

export function wrapHtml(source: string, id: string, includeBridge = true): string {
  const clean = sanitizeCanvasHtml(source);
  const bridge = includeBridge ? SCRIPT(id) : "";
  const head = `<meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="${CSP}"><style>${SKIN}</style>${bridge}`;
  if (/<head[^>]*>/i.test(clean)) return clean.replace(/<head[^>]*>/i, (m) => `${m}${head}`);
  if (/<html[^>]*>/i.test(clean)) return clean.replace(/<html[^>]*>/i, (m) => `${m}<head>${head}</head>`);
  return `<!doctype html><html><head>${head}</head><body>${clean}</body></html>`;
}

function extractTitle(source: string): string {
  const clean = sanitizeCanvasHtml(source);
  const m = clean.match(/<!--\s*title:\s*(.*?)\s*-->/i) ?? clean.match(/<title[^>]*>([\s\S]*?)<\/title>/i);
  return m?.[1]?.trim().slice(0, 60) || "交互演示";
}

function isHtmlIncomplete(source: string): boolean {
  const trimmed = source.trim();
  if (trimmed.length < 24) return true;
  const scriptOpens = (trimmed.match(/<script\b/gi) ?? []).length;
  const scriptCloses = (trimmed.match(/<\/script>/gi) ?? []).length;
  if (scriptOpens > scriptCloses) return true;
  const svgOpens = (trimmed.match(/<svg\b/gi) ?? []).length;
  const svgCloses = (trimmed.match(/<\/svg>/gi) ?? []).length;
  return svgOpens > svgCloses;
}

export function InteractiveCanvasCard({ source }: { source: string }) {
  const instanceId = useId();
  const notify = useToast();
  const iframeRef = useRef<HTMLIFrameElement>(null);
  const [stable, setStable] = useState(() => (isHtmlIncomplete(source) ? "" : source));
  const [runKey, setRunKey] = useState(0);
  const [height, setHeight] = useState(280);
  const [ready, setReady] = useState(false);
  const [error, setError] = useState("");
  const [showSource, setShowSource] = useState(false);
  const [zoom, setZoom] = useState(false);
  const [saving, setSaving] = useState(false);

  const incomplete = isHtmlIncomplete(source);

  useEffect(() => {
    if (incomplete || source === stable) return;
    const timer = setTimeout(() => {
      setStable(source);
      setError("");
    }, 240);
    return () => clearTimeout(timer);
  }, [source, incomplete, stable]);

  useEffect(() => {
    const onMessage = (event: MessageEvent) => {
      if (event.source !== iframeRef.current?.contentWindow) return;
      const data = event.data as { type?: string; id?: string; height?: number; message?: string } | null;
      if (!data || data.id !== instanceId) return;
      if (data.type === "mindnook-viz-height" && Number.isFinite(data.height)) {
        setHeight(Math.min(720, Math.max(160, Math.ceil(data.height as number))));
        setReady(true);
      } else if (data.type === "mindnook-viz-error") {
        setError(String(data.message ?? "未知错误").slice(0, 200));
        setReady(true);
      }
    };
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, [instanceId]);

  const title = useMemo(() => extractTitle(stable || source), [stable, source]);
  const wrapped = useMemo(() => (stable ? wrapHtml(stable, instanceId) : ""), [stable, instanceId]);

  const save = async () => {
    const safe = title.replace(/[\\/:*?"<>|\s]+/g, "_").replace(/^[._]+|[._]+$/g, "") || "交互演示";
    setSaving(true);
    try {
      const standalone = wrapHtml(stable || source, "standalone", false);
      await api.workspaceWrite(`交互演示/${safe}.html`, standalone);
      notify(`已存入工作区：交互演示/${safe}.html`, "success");
    } catch (e) {
      notify(e instanceof Error ? `保存失败：${e.message}` : "保存失败");
    } finally {
      setSaving(false);
    }
  };

  if (!stable) {
    return (
      <div role="status" className="my-3 inline-flex items-center gap-2 rounded-full border border-line/70 bg-surface/80 px-3.5 py-1.5 text-xs text-muted">
        <Sparkles size={13} className="animate-pulse text-accent" />
        <span>正在绘制「{title}」…</span>
      </div>
    );
  }

  const tool = "inline-flex h-6 items-center gap-1 rounded-md px-1.5 text-[11px] text-muted transition-colors hover:bg-ground hover:text-text disabled:opacity-50";

  return (
    <div className="group/viz my-3.5 overflow-hidden rounded-2xl border border-line/70 bg-card shadow-[0_1px_4px_rgba(0,0,0,0.03)] transition-all">
      <div className="flex flex-wrap items-center gap-1 px-3.5 pb-1 pt-2.5">
        <Sparkles size={13} className="shrink-0 text-accent/80" />
        <span className="mr-auto min-w-0 truncate text-xs font-medium text-muted">{title}</span>
        <div className="flex items-center gap-0.5 opacity-60 transition-opacity duration-200 group-hover/viz:opacity-100 focus-within:opacity-100">
          <button type="button" className={tool} title="重置演示" onClick={() => { setError(""); setRunKey((k) => k + 1); }}><RotateCcw size={12} />重置</button>
          <button type="button" className={tool} title={showSource ? "返回预览" : "查看源码"} onClick={() => setShowSource((v) => !v)}>
            {showSource ? <Eye size={12} /> : <Code2 size={12} />}{showSource ? "预览" : "源码"}
          </button>
          <button type="button" className={tool} title="放大查看" onClick={() => setZoom(true)}><Maximize2 size={12} /></button>
          <button type="button" className={tool} title="存入学习工作区" disabled={saving} onClick={() => void save()}><Save size={12} />存工作区</button>
        </div>
      </div>

      {error && (
        <div role="alert" className="mx-3 mb-2 flex items-center gap-2 rounded-lg bg-amber-50 px-2.5 py-1.5 text-xs text-amber-700">
          <TriangleAlert size={13} className="shrink-0" />
          <span className="min-w-0 flex-1 truncate">演示渲染遇到小问题：{error}</span>
          <button type="button" className="underline" onClick={() => setShowSource(true)}>查看源码</button>
        </div>
      )}

      {showSource ? (
        <pre className="m-0 max-h-[640px] overflow-auto border-t border-line/50 bg-ground/40 p-3 text-xs text-text"><code>{stable}</code></pre>
      ) : (
        <div className={`transition-opacity duration-300 ${ready ? "opacity-100" : "opacity-90"}`}>
          <iframe
            key={runKey}
            ref={iframeRef}
            title={title}
            sandbox="allow-scripts"
            referrerPolicy="no-referrer"
            srcDoc={wrapped}
            style={{ width: "100%", height, border: 0, display: "block", background: "transparent" }}
          />
        </div>
      )}

      {zoom && (
        <Modal title={title} onClose={() => setZoom(false)}>
          <iframe
            title={`${title}（放大）`}
            sandbox="allow-scripts"
            referrerPolicy="no-referrer"
            srcDoc={wrapHtml(stable, `${instanceId}-zoom`)}
            style={{ width: "100%", height: "72vh", border: 0, background: "#ffffff" }}
          />
        </Modal>
      )}
    </div>
  );
}
