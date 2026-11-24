import { useEffect, useId, useMemo, useRef, useState } from "react";
import { Code2, Eye, Maximize2, RotateCcw, Save, TriangleAlert } from "lucide-react";
import { api } from "../api/client";
import { Modal } from "./Modal";
import { useToast } from "./Toast";

const CSP = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; connect-src 'none'; form-action 'none'; base-uri 'none';";
const SKIN = `:root{--bg:#faf9f5;--surface:#ffffff;--accent:#3d6b4f;--accent-soft:#e8f1ec;--text:#1f2937;--muted:#6b7280;--line:#e5e7eb;--warn:#d97706;--danger:#dc2626}
*{box-sizing:border-box}
body{margin:0;padding:16px;background:var(--bg);color:var(--text);font:14px/1.6 -apple-system,"PingFang SC","Microsoft YaHei","Noto Sans SC",system-ui,sans-serif;transition:background .2s,color .2s}
.card{background:var(--surface);border:1px solid var(--line);border-radius:12px;padding:16px;transition:box-shadow .2s,border-color .2s}
.controls{display:flex;flex-wrap:wrap;align-items:center;gap:8px;margin:8px 0}
.btn{border:1px solid var(--line);background:var(--surface);color:var(--text);border-radius:8px;padding:6px 12px;font:inherit;cursor:pointer;transition:all .15s}
.btn:hover{border-color:var(--accent);color:var(--accent)}
.btn-primary{background:var(--accent);border-color:var(--accent);color:#fff}
.btn-primary:hover{background:#2f553e;color:#fff}
.badge{display:inline-block;padding:2px 8px;border-radius:999px;background:var(--accent-soft);color:var(--accent);font-size:12px}
.stage{background:var(--surface);border:1px dashed var(--line);border-radius:12px;padding:12px;min-height:120px}`;
const SCRIPT = (id: string) => `<script>(function(){var id=${JSON.stringify(id)};function h(){var b=document.body,e=document.documentElement;return Math.ceil(Math.max(b?b.scrollHeight:0,e.scrollHeight));}
function send(){try{window.parent.postMessage({type:"mindnook-viz-height",id:id,height:h()},"*")}catch(_){}}
function err(m){try{window.parent.postMessage({type:"mindnook-viz-error",id:id,message:String(m)},"*")}catch(_){}}
window.addEventListener("load",send);
if(window.ResizeObserver){new ResizeObserver(send).observe(document.documentElement)}
window.onerror=function(m){err(m)};
window.addEventListener("unhandledrejection",function(e){err(e.reason&&e.reason.message||e.reason||"Unhandled rejection")});
})();</script>`;

export function wrapHtml(source: string, id: string, includeBridge = true): string {
  const head = `<meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="${CSP}"><style>${SKIN}</style>`;
  const tail = includeBridge ? SCRIPT(id) : "";
  let html = source;
  if (/<head[^>]*>/i.test(html)) html = html.replace(/<head[^>]*>/i, (m) => `${m}${head}`);
  else if (/<html[^>]*>/i.test(html)) html = html.replace(/<html[^>]*>/i, (m) => `${m}<head>${head}</head>`);
  else return `<!doctype html><html><head>${head}</head><body>${html}${tail}</body></html>`;
  if (!tail) return html;
  return /<\/body>/i.test(html) ? html.replace(/<\/body>/i, `${tail}</body>`) : `${html}${tail}`;
}

function extractTitle(source: string): string {
  const m = source.match(/<!--\s*title:\s*(.*?)\s*-->/i) ?? source.match(/<title[^>]*>([\s\S]*?)<\/title>/i);
  return m?.[1]?.trim().slice(0, 60) || "交互式演示画板";
}

export function InteractiveCanvasCard({ source }: { source: string }) {
  const instanceId = useId();
  const notify = useToast();
  const iframeRef = useRef<HTMLIFrameElement>(null);
  const [stable, setStable] = useState(source);
  const [runKey, setRunKey] = useState(0);
  const [height, setHeight] = useState(260);
  const [error, setError] = useState("");
  const [showSource, setShowSource] = useState(false);
  const [zoom, setZoom] = useState(false);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    const timer = setTimeout(() => { setStable(source); setError(""); }, 260);
    return () => clearTimeout(timer);
  }, [source]);

  useEffect(() => {
    const onMessage = (event: MessageEvent) => {
      if (event.source !== iframeRef.current?.contentWindow) return;
      const data = event.data as { type?: string; id?: string; height?: number; message?: string } | null;
      if (!data || data.id !== instanceId) return;
      if (data.type === "mindnook-viz-height" && Number.isFinite(data.height)) {
        setHeight(Math.min(680, Math.max(180, Math.ceil(data.height as number))));
      } else if (data.type === "mindnook-viz-error") {
        setError(String(data.message ?? "未知错误").slice(0, 200));
      }
    };
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, [instanceId]);

  const title = useMemo(() => extractTitle(stable), [stable]);
  const wrapped = useMemo(() => wrapHtml(stable, instanceId), [stable, instanceId]);

  const save = async () => {
    const safe = title.replace(/[\\/:*?"<>|\s]+/g, "_").replace(/^[._]+|[._]+$/g, "") || "交互演示画板";
    setSaving(true);
    try {
      const standalone = wrapHtml(source, "standalone", false);
      await api.workspaceWrite(`交互演示/${safe}.html`, standalone);
      notify(`已存入工作区：交互演示/${safe}.html`, "success");
    } catch (e) {
      notify(e instanceof Error ? `保存失败：${e.message}` : "保存失败");
    } finally {
      setSaving(false);
    }
  };

  const tool = "inline-flex h-7 items-center gap-1 rounded-row px-2 text-xs text-muted transition-colors hover:bg-line/40 hover:text-text disabled:opacity-50";
  const frame = (h: number) => (
    <iframe
      key={runKey}
      ref={iframeRef}
      title={title}
      sandbox="allow-scripts"
      referrerPolicy="no-referrer"
      srcDoc={wrapped}
      style={{ width: "100%", height: h, border: 0, display: "block", background: "#faf9f5" }}
    />
  );

  return (
    <div className="my-3 overflow-hidden rounded-row border border-line bg-ground">
      <div className="flex flex-wrap items-center gap-1 border-b border-line px-3 py-1.5">
        <span className="mr-auto min-w-0 truncate text-sm font-medium text-text">{title}</span>
        <button type="button" className={tool} onClick={() => { setError(""); setRunKey((k) => k + 1); }}><RotateCcw size={14} />重置</button>
        <button type="button" className={tool} onClick={() => setShowSource((v) => !v)}>
          {showSource ? <Eye size={14} /> : <Code2 size={14} />}{showSource ? "预览" : "源码"}
        </button>
        <button type="button" className={tool} onClick={() => setZoom(true)}><Maximize2 size={14} />放大</button>
        <button type="button" className={tool} disabled={saving} onClick={() => void save()}><Save size={14} />存入工作区</button>
      </div>
      {error && (
        <div role="alert" className="flex items-center gap-2 border-b border-line bg-amber-50 px-3 py-1.5 text-xs text-amber-700">
          <TriangleAlert size={14} className="shrink-0" />
          <span className="min-w-0 flex-1 truncate">演示运行时出了点小问题：{error}</span>
          <button type="button" className="underline" onClick={() => setShowSource(true)}>查看源码</button>
        </div>
      )}
      {showSource
        ? <pre className="m-0 max-h-[680px] overflow-auto p-3 text-xs text-text"><code>{source}</code></pre>
        : frame(height)}
      {zoom && (
        <Modal title={title} onClose={() => setZoom(false)}>
          <iframe title={`${title}（放大）`} sandbox="allow-scripts" referrerPolicy="no-referrer" srcDoc={wrapHtml(stable, `${instanceId}-zoom`)} style={{ width: "100%", height: "70vh", border: 0 }} />
        </Modal>
      )}
    </div>
  );
}
