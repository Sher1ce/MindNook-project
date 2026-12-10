// Isolated sandbox iframe host CSS + window.MindNookViz animation/interaction SDK.

export const VIZ_THEME_TOKENS = [
  "--ground",
  "--canvas",
  "--surface",
  "--border",
  "--rule",
  "--control-border",
  "--text",
  "--muted",
  "--accent",
  "--accent-ink",
  "--active",
  "--positive",
  "--negative",
  "--warning",
  "--status-positive",
  "--status-negative",
  "--status-warning",
  "--subject-blue",
  "--subject-teal",
  "--subject-ochre",
  "--subject-rose",
  "--radius-panel",
  "--radius-control",
  "--radius-row",
] as const;

export interface ThemeState {
  css: string;
  isDark: boolean;
  tokens: Record<string, string>;
}

export function readVizThemeState(): ThemeState {
  const style = getComputedStyle(document.documentElement);
  const tokens: Record<string, string> = {};
  for (const name of VIZ_THEME_TOKENS) {
    const val = style.getPropertyValue(name).trim();
    if (val) tokens[name] = val;
  }
  if (!tokens["--line"] && tokens["--border"]) tokens["--line"] = tokens["--border"];
  if (!tokens["--bg"] && tokens["--canvas"]) tokens["--bg"] = tokens["--canvas"];
  if (!tokens["--positive"] && tokens["--status-positive"]) tokens["--positive"] = tokens["--status-positive"];
  if (!tokens["--negative"] && tokens["--status-negative"]) tokens["--negative"] = tokens["--status-negative"];
  if (!tokens["--warn"]) tokens["--warn"] = tokens["--warning"] || tokens["--status-warning"] || "";
  if (!tokens["--warning"] && tokens["--status-warning"]) tokens["--warning"] = tokens["--status-warning"];
  const ground = tokens["--ground"] || "#ffffff";
  const rgb = ground.match(/[a-f\d]{2}/gi)?.map((part) => parseInt(part, 16));
  const isDark = Boolean(rgb?.length === 3 && rgb[0] * 0.299 + rgb[1] * 0.587 + rgb[2] * 0.114 < 128);
  const vars = Object.entries(tokens).map(([k, v]) => `${k}:${v}`).join(";");
  return {
    css: `:root{color-scheme:${isDark ? "dark" : "light"};--accent-soft:color-mix(in srgb,var(--accent,#2f5d50) 14%,transparent)${vars ? ";" + vars : ""}}`,
    isDark,
    tokens,
  };
}

export function buildVizPreviewStyle(themeCss: string): string {
  return [
    themeCss,
    "html,body{margin:0;padding:12px;overflow:hidden;background:transparent!important;color:var(--text,#141413)!important;font:14px/1.6 system-ui,-apple-system,sans-serif;font-variant-numeric:tabular-nums}",
    "*,*::before,*::after{box-sizing:border-box}",
    "canvas,svg{max-width:100%;height:auto;vertical-align:middle}",
    ".card,.mn-card{background:var(--surface,#f5f0e8);border:1px solid var(--line,var(--border,#e6dfd8));border-radius:12px;padding:14px;color:var(--text,#141413);display:flex;flex-direction:column;gap:10px}",
    ".controls{display:flex;flex-wrap:wrap;align-items:center;gap:8px 12px}",
    ".param-group{display:inline-flex;flex-wrap:wrap;align-items:center;gap:6px;padding:4px 8px;border-radius:8px;border:1px solid var(--line,var(--border,#e6dfd8));background:var(--bg,var(--canvas,#faf9f5));font-size:13px}",
    ".btn,.mn-btn,.seg button{display:inline-flex;align-items:center;justify-content:center;gap:6px;min-height:30px;padding:5px 12px;border-radius:999px;border:1px solid var(--control-border,var(--line,#e6dfd8));background:var(--ground,#fff);color:var(--text,#141413);font:inherit;font-size:12px;font-weight:500;cursor:pointer;transition:transform .12s ease,border-color .15s,background-color .15s,color .15s}",
    ".btn:active:not(:disabled),.mn-btn:active:not(:disabled),.seg button:active:not(:disabled){transform:scale(.97)}",
    ".btn:hover:not(:disabled),.mn-btn:hover:not(:disabled),.seg button:hover:not(:disabled){border-color:var(--accent,#2f5d50);color:var(--accent,#2f5d50)}",
    ".btn:disabled,.mn-btn:disabled{opacity:.45;cursor:not-allowed}",
    ".btn-primary,.mn-btn-primary,.seg button.active{background:var(--accent,#2f5d50);color:var(--accent-ink,#fff);border-color:var(--accent,#2f5d50)}",
    ".btn-primary:hover:not(:disabled),.mn-btn-primary:hover:not(:disabled){color:var(--accent-ink,#fff);filter:brightness(1.06)}",
    ".seg{display:inline-flex;flex-wrap:wrap;gap:4px}",
    ".slider,.mn-slider{accent-color:var(--accent,#2f5d50);cursor:pointer;min-width:96px}",
    ".num-input{width:72px;padding:3px 6px;border-radius:6px;border:1px solid var(--control-border,var(--line,#e6dfd8));background:var(--ground,#fff);color:var(--text,#141413);font:inherit;font-size:12px}",
    ".badge{display:inline-flex;align-items:center;padding:2px 8px;border-radius:999px;background:var(--accent-soft);color:var(--accent,#2f5d50);font-size:12px;font-weight:500}",
    ".stage{position:relative;border-radius:10px;border:1px solid var(--line,var(--border,#e6dfd8));background:var(--ground,#fff);padding:10px;overflow:hidden}",
    ".stage canvas{display:block;width:100%}",
    ".step-note{padding:8px 10px;border-radius:8px;border:1px solid var(--line,var(--border,#e6dfd8));background:var(--ground,#fff);font-size:13px;line-height:1.55}",
    ".legend{display:flex;flex-wrap:wrap;gap:8px 14px;font-size:12px;color:var(--muted,#6c6a64)}",
    ".code-pane{border-radius:8px;border:1px solid var(--line,var(--border,#e6dfd8));background:var(--ground,#fff);padding:8px;font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:12px;line-height:1.5;overflow-x:auto}",
    ".code-line{padding:1px 6px;border-radius:4px;white-space:pre}",
    ".code-line.active{background:var(--accent-soft);color:var(--accent,#2f5d50);font-weight:600}",
    'html[data-mn-light="1"] [style*="background:#0"],html[data-mn-light="1"] [style*="background: #0"],html[data-mn-light="1"] [style*="background:#1"],html[data-mn-light="1"] [style*="background: #1"],html[data-mn-light="1"] [style*="background-color:#0"],html[data-mn-light="1"] [style*="background-color: #0"],html[data-mn-light="1"] [style*="background-color:#1"],html[data-mn-light="1"] [style*="background-color: #1"],html[data-mn-light="1"] [style*="background:black"],html[data-mn-light="1"] [style*="background: black"]{background:var(--surface,#f5f0e8)!important;color:var(--text,#141413)!important}',
    "@media(prefers-reduced-motion:reduce){*,*::before,*::after{animation:none!important;transition:none!important}}",
  ].join("");
}

export function buildVizSdkScript(canvasId: string, tokens: Record<string, string>, isDark: boolean): string {
  const serializedId = JSON.stringify(canvasId);
  const serializedTokens = JSON.stringify(tokens);
  return `<script>(function(){var id=${serializedId};var t=${serializedTokens};var isDark=${isDark ? "true" : "false"};`
    + "var themeCbs=[];var reduced=window.matchMedia&&window.matchMedia('(prefers-reduced-motion: reduce)').matches;"
    + "function post(tp,x){try{var m={type:tp,id:id};if(x){for(var k in x)m[k]=x[k];}window.parent.postMessage(m,'*');}catch(e){}}"
    + "function reportError(e){post('mindnook:canvas-error',{message:String((e&&(e.message||e.reason))||'脚本运行错误').slice(0,240)});}"
    + "window.addEventListener('error',reportError);window.addEventListener('unhandledrejection',reportError);"
    + "function measure(){var d=document.documentElement,b=document.body;var h=Math.max(d?d.scrollHeight:0,b?b.scrollHeight:0);if(h>0)post('mindnook:canvas-height',{height:h});}"
    + "function applyTheme(nextTokens,nextDark){if(nextTokens){t=nextTokens;var root=document.documentElement;"
    + "for(var k in nextTokens){root.style.setProperty(k,nextTokens[k]);}"
    + "root.style.colorScheme=nextDark?'dark':'light';if(nextDark){root.removeAttribute('data-mn-light');}else{root.setAttribute('data-mn-light','1');}}"
    + "isDark=!!nextDark;MindNookViz.tokens=t;MindNookViz.isDark=isDark;MindNookViz.theme=isDark?'dark':'light';"
    + "for(var i=0;i<themeCbs.length;i++){try{themeCbs[i](t,isDark);}catch(err){reportError(err);}}}"
    + "window.addEventListener('message',function(ev){var d=ev&&ev.data;if(d&&d.type==='mindnook:theme-change'&&d.id===id){applyTheme(d.tokens,d.isDark);}});"
    + "function setupCanvas(c,w,h){if(!c)return null;var r=c.getBoundingClientRect();var cw=Math.max(120,Math.round(w||r.width||c.width||600));"
    + "var ch=Math.max(80,Math.round(h||r.height||c.height||260));var d=Math.min(window.devicePixelRatio||1,2);"
    + "c.width=Math.round(cw*d);c.height=Math.round(ch*d);if(!w){c.style.width='100%';c.style.height=ch+'px';}else{c.style.maxWidth='100%';c.style.height='auto';}"
    + "var ctx=c.getContext('2d');if(ctx&&ctx.setTransform)ctx.setTransform(d,0,0,d,0,0);return{ctx:ctx,width:cw,height:ch,dpr:d};}"
    + "function createPlayer(opts){opts=opts||{};var dur=Math.max(0.1,Number(opts.duration)||4);var speed=Number(opts.speed)||1;"
    + "var loop=opts.loop!==false;var playing=false;var elapsed=0;var raf=0;var last=0;"
    + "function emit(){if(opts.onFrame)opts.onFrame(elapsed,Math.min(1,elapsed/dur),playing);if(opts.onStateChange)opts.onStateChange(playing,elapsed);}"
    + "function tick(now){if(!playing)return;var dt=Math.min(0.05,Math.max(0,(now-last)/1000))*speed;last=now;elapsed+=dt;"
    + "if(elapsed>=dur){if(loop){elapsed=elapsed%dur;}else{elapsed=dur;playing=false;emit();return;}}emit();raf=requestAnimationFrame(tick);}"
    + "return{play:function(){if(reduced){elapsed=dur;playing=false;emit();return;}if(playing)return;playing=true;last=performance.now();emit();raf=requestAnimationFrame(tick);},"
    + "pause:function(){playing=false;if(raf)cancelAnimationFrame(raf);raf=0;emit();},"
    + "toggle:function(){if(playing)this.pause();else this.play();},"
    + "reset:function(){this.pause();elapsed=0;emit();},"
    + "seek:function(v){elapsed=Math.max(0,Math.min(dur,Number(v)||0));emit();},"
    + "setSpeed:function(s){speed=Math.max(0.1,Math.min(8,Number(s)||1));},"
    + "isPlaying:function(){return playing;}};}"
    + "function springTo(cur,tgt,vel,stiff,damp,dt){stiff=stiff||180;damp=damp||22;dt=Math.min(0.05,dt||0.016);"
    + "var a=(tgt-cur)*stiff-vel*damp;vel+=a*dt;return{value:cur+vel*dt,velocity:vel};}"
    + "function coords(el,e){var r=el.getBoundingClientRect();return{x:e.clientX-r.left,y:e.clientY-r.top,w:r.width,h:r.height};}"
    + "function bindDrag(el,hit,onMove,onEnd){if(!el)return function(){};el.style.touchAction='none';var active=false;var ptr=null;"
    + "function down(e){var p=coords(el,e);if(!hit||hit(p,e)){active=true;ptr=e.pointerId;if(el.setPointerCapture)try{el.setPointerCapture(ptr);}catch(_){}if(onMove)onMove(p,e);}}"
    + "function move(e){if(!active)return;if(onMove)onMove(coords(el,e),e);}"
    + "function up(e){if(!active)return;active=false;if(el.releasePointerCapture&&ptr!=null)try{el.releasePointerCapture(ptr);}catch(_){}if(onEnd)onEnd(coords(el,e),e);}"
    + "el.addEventListener('pointerdown',down);el.addEventListener('pointermove',move);el.addEventListener('pointerup',up);el.addEventListener('pointercancel',up);"
    + "return function(){el.removeEventListener('pointerdown',down);el.removeEventListener('pointermove',move);el.removeEventListener('pointerup',up);el.removeEventListener('pointercancel',up);};}"
    + "function bindHover(el,onHover,onLeave){if(!el)return function(){};"
    + "function move(e){if(onHover)onHover(coords(el,e),e);}function leave(e){if(onLeave)onLeave(e);}"
    + "el.addEventListener('pointermove',move);el.addEventListener('pointerleave',leave);"
    + "return function(){el.removeEventListener('pointermove',move);el.removeEventListener('pointerleave',leave);};}"
    + "window.MindNookViz={tokens:t,isDark:isDark,theme:isDark?'dark':'light',reducedMotion:reduced,"
    + "getPalette:function(){return t;},reportHeight:measure,onThemeChange:function(cb){if(typeof cb==='function')themeCbs.push(cb);},"
    + "themeVar:function(n,f){return t[n]||getComputedStyle(document.documentElement).getPropertyValue(n).trim()||f||'';},"
    + "setupCanvas:setupCanvas,createPlayer:createPlayer,springTo:springTo,bindDrag:bindDrag,bindHover:bindHover};"
    + "function attach(){if(typeof ResizeObserver!=='undefined'&&document.body){new ResizeObserver(measure).observe(document.body);}measure();}"
    + "if(document.readyState==='loading'){document.addEventListener('DOMContentLoaded',attach);}else{attach();}"
    + "window.addEventListener('load',measure);setTimeout(measure,60);})();</script>";
}
