import type { SlopeTransferBoardConfig } from "../../../api/types";

export interface TrustedCalculusBoardSpec {
  id: "calculus_tangent";
  a: number;
  b: number;
  c: number;
  xMin: number;
  xMax: number;
  initialX0: number;
  step: number;
}

function clampFinite(raw: unknown, fallback: number, min: number, max: number): number {
  const num = typeof raw === "number" ? raw : Number(raw);
  if (!Number.isFinite(num)) return fallback;
  return Math.max(min, Math.min(max, num));
}

/**
 * 严格校验服务端下发的画板配置：
 * - 仅允许白名单 id === "calculus_tangent"；
 * - 仅提取有限有界数值（二次/一次项系数与定义域），绝不接受代码或公式字符串。
 */
export function parseTrustedCalculusBoardConfig(raw: unknown): TrustedCalculusBoardSpec | null {
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) return null;
  const record = raw as SlopeTransferBoardConfig & Record<string, unknown>;
  if (record.id !== "calculus_tangent") return null;
  if (record.function !== undefined && record.function !== "square") return null;

  const isSquare = record.function === "square";
  const coeffs = Array.isArray(record.coefficients) ? record.coefficients : null;
  const a = isSquare ? 1 : clampFinite(record.a ?? coeffs?.[0], 1, -4, 4);
  const b = isSquare ? 0 : clampFinite(record.b ?? coeffs?.[1], 0, -8, 8);
  const c = isSquare ? 0 : clampFinite(record.c ?? coeffs?.[2], 0, -8, 8);
  const safeA = Math.abs(a) < 1e-6 && Math.abs(b) < 1e-6 ? 1 : a;

  const xMin = clampFinite(record.min_x ?? record.x_min ?? record.xMin, -2, -10, -0.5);
  const xMax = clampFinite(record.max_x ?? record.x_max ?? record.xMax, 2, 0.5, 10);
  if (xMin >= xMax) return null;

  const step = clampFinite(record.step, 0.05, 0.01, 1);
  const initialX0 = clampFinite(
    record.initial_x ?? record.initial_x0 ?? record.initialX0 ?? record.x0,
    0.5,
    xMin + 0.1,
    xMax - 0.1,
  );

  return {
    id: "calculus_tangent",
    a: safeA,
    b,
    c,
    xMin,
    xMax,
    initialX0,
    step,
  };
}

function formatFormula(a: number, b: number, c: number): string {
  const parts: string[] = [];
  if (Math.abs(a) > 1e-6) parts.push(a === 1 ? "x²" : a === -1 ? "-x²" : `${a}x²`);
  if (Math.abs(b) > 1e-6) parts.push(`${b > 0 && parts.length ? "+" : ""}${b === 1 ? "" : b === -1 ? "-" : b}x`);
  if (Math.abs(c) > 1e-6 || !parts.length) parts.push(`${c > 0 && parts.length ? "+" : ""}${c}`);
  return `f(x) = ${parts.join(" ").replace(/\+-/g, "- ")}`;
}

/**
 * 根据受限数值配置确定性生成隔离画板 HTML：
 * 仅使用 JSON 序列化的纯数值参数与 MindNookViz SDK 协议。
 */
export function buildTrustedCalculusBoardHtml(spec: TrustedCalculusBoardSpec): string {
  const cfgJson = JSON.stringify({
    a: spec.a,
    b: spec.b,
    c: spec.c,
    xMin: spec.xMin,
    xMax: spec.xMax,
    initialX0: spec.initialX0,
    step: spec.step,
  });
  const formulaLabel = formatFormula(spec.a, spec.b, spec.c);

  return `<!-- title: 可信画板 · 切线斜率探索 -->
<section class="card">
  <div class="controls">
    <div class="seg" role="group" aria-label="快捷切点">
      <button class="btn" type="button" data-x="-1.2">x₀ = -1.2</button>
      <button class="btn" type="button" data-x="0">x₀ = 0</button>
      <button class="btn" type="button" data-x="1.2">x₀ = 1.2</button>
    </div>
    <div class="param-group">
      <label for="tangent-x0">切点 x₀</label>
      <input id="tangent-x0" class="slider" type="range" min="${spec.xMin}" max="${spec.xMax}" step="${spec.step}" value="${spec.initialX0}">
      <input class="num-input" aria-label="切点 x₀ 数值" type="number" min="${spec.xMin}" max="${spec.xMax}" step="${spec.step}" value="${spec.initialX0}">
    </div>
    <span class="badge" data-sign-badge>斜率符号</span>
  </div>
  <div class="stage"><canvas role="img" aria-label="${formulaLabel} 与切线实时图像"></canvas></div>
  <div class="legend">${formulaLabel}。拖动橙色切点或调节滑块，观察切线倾斜方向与导数 f′(x₀) 的对应关系。</div>
  <div class="step-note" data-note></div>
</section>
<script>
{
  const cfg = ${cfgJson};
  const card = document.currentScript.previousElementSibling;
  const viz = window.MindNookViz;
  const canvas = card.querySelector('canvas');
  const note = card.querySelector('[data-note]');
  const signBadge = card.querySelector('[data-sign-badge]');
  const [range, numInput] = card.querySelectorAll('input');
  const presets = [...card.querySelectorAll('[data-x]')];
  let x0 = cfg.initialX0;
  let view = null;
  let currentPhase = viz.phase || 'manipulate';

  const f = (t) => cfg.a * t * t + cfg.b * t + cfg.c;
  const df = (t) => 2 * cfg.a * t + cfg.b;

  let yMin = -1, yMax = 5;
  for (let i = 0; i <= 60; i++) {
    const t = cfg.xMin + (i / 60) * (cfg.xMax - cfg.xMin);
    const v = f(t);
    if (v < yMin) yMin = v;
    if (v > yMax) yMax = v;
  }
  const ySpan = Math.max(2, yMax - yMin);
  yMin -= ySpan * 0.15;
  yMax += ySpan * 0.15;

  const pad = 28;
  const px = (v) => pad + ((v - cfg.xMin) / (cfg.xMax - cfg.xMin)) * (view.width - 2 * pad);
  const py = (v) => view.height - pad - ((v - yMin) / (yMax - yMin)) * (view.height - 2 * pad);
  const xFromPointer = (p) => cfg.xMin + ((p.x * view.width / p.w) - pad) * (cfg.xMax - cfg.xMin) / (view.width - 2 * pad);
  const color = (name) => viz.themeVar(name, '#2f5d50');

  function drawLine(ctx, stroke, x1, y1, x2, y2, width) {
    ctx.strokeStyle = stroke;
    ctx.lineWidth = width || 1;
    ctx.beginPath();
    ctx.moveTo(x1, y1);
    ctx.lineTo(x2, y2);
    ctx.stroke();
  }

  function render() {
    if (!view) return;
    const { ctx, width, height } = view;
    ctx.clearRect(0, 0, width, height);
    ctx.save();
    ctx.beginPath();
    ctx.rect(pad, pad, width - 2 * pad, height - 2 * pad);
    ctx.clip();

    for (let gx = Math.ceil(cfg.xMin); gx <= Math.floor(cfg.xMax); gx++) {
      drawLine(ctx, color('--line'), px(gx), py(yMin), px(gx), py(yMax), 1);
    }
    for (let gy = Math.ceil(yMin); gy <= Math.floor(yMax); gy++) {
      drawLine(ctx, color('--line'), px(cfg.xMin), py(gy), px(cfg.xMax), py(gy), 1);
    }
    drawLine(ctx, color('--muted'), px(cfg.xMin), py(0), px(cfg.xMax), py(0), 1.2);
    drawLine(ctx, color('--muted'), px(0), py(yMin), px(0), py(yMax), 1.2);

    ctx.strokeStyle = color('--accent');
    ctx.lineWidth = 2.4;
    ctx.beginPath();
    for (let i = 0; i <= 120; i++) {
      const t = cfg.xMin + (i / 120) * (cfg.xMax - cfg.xMin);
      const val = f(t);
      if (i === 0) ctx.moveTo(px(t), py(val));
      else ctx.lineTo(px(t), py(val));
    }
    ctx.stroke();

    const y0 = f(x0);
    const slope = df(x0);
    const tan = (t) => slope * (t - x0) + y0;
    const slopeColor = Math.abs(slope) < 0.05 ? color('--muted') : slope > 0 ? color('--positive') : color('--warn');

    drawLine(ctx, slopeColor, px(cfg.xMin), py(tan(cfg.xMin)), px(cfg.xMax), py(tan(cfg.xMax)), 2.2);

    const dx = 0.6;
    const tx1 = Math.max(cfg.xMin, Math.min(cfg.xMax, x0 + dx));
    ctx.setLineDash([4, 3]);
    drawLine(ctx, slopeColor, px(x0), py(y0), px(tx1), py(y0), 1.4);
    drawLine(ctx, slopeColor, px(tx1), py(y0), px(tx1), py(tan(tx1)), 1.4);
    ctx.setLineDash([]);

    ctx.fillStyle = slopeColor;
    ctx.beginPath();
    ctx.arc(px(x0), py(y0), 6, 0, Math.PI * 2);
    ctx.fill();
    ctx.strokeStyle = color('--ground');
    ctx.lineWidth = 2;
    ctx.stroke();
    ctx.restore();

    ctx.fillStyle = color('--muted');
    ctx.font = '11px system-ui,sans-serif';
    ctx.textAlign = 'center';
    for (let gx = Math.ceil(cfg.xMin); gx <= Math.floor(cfg.xMax); gx++) {
      ctx.fillText(String(gx), px(gx), Math.min(height - 8, Math.max(pad + 12, py(0) + 14)));
    }

    const signLabel = currentPhase === 'transfer'
      ? '迁移验算 · 读数已隐藏'
      : Math.abs(slope) < 0.05 ? '斜率为 0（水平切线）' : slope > 0 ? '正斜率（切线向右上）' : '负斜率（切线向右下）';
    signBadge.textContent = signLabel;
    note.textContent = currentPhase === 'transfer'
      ? \`迁移验算中（x₀ = \${x0.toFixed(2)}）：实时斜率读数已隐藏，请先独立计算并提交后再复盘。\`
      : \`当前阶段：\${currentPhase === 'review' ? '提交后动画复盘' : '自由操纵观察'} · x₀ = \${x0.toFixed(2)} · f(x₀) = \${y0.toFixed(2)} · f′(x₀) = \${slope.toFixed(2)}\`;
  }

  function update(nextX, emitEvent) {
    x0 = Math.max(cfg.xMin, Math.min(cfg.xMax, Math.round(nextX * 20) / 20));
    range.value = numInput.value = String(x0);
    for (const b of presets) {
      const active = Math.abs(Number(b.dataset.x) - x0) < 0.03;
      b.classList.toggle('active', active);
      b.setAttribute('aria-pressed', active ? 'true' : 'false');
    }
    render();
    if (emitEvent) {
      const slope = Number(df(x0).toFixed(2));
      viz.emitInteract('tangent_move', { x0, slope });
      viz.emitState({ x0, slope });
      viz.emitOutcome(\`x₀ = \${x0.toFixed(2)} 时切线斜率 f′(x₀) = \${slope.toFixed(2)}\`, { x0, slope });
    }
  }

  for (const b of presets) b.onclick = () => update(Number(b.dataset.x), true);
  range.oninput = () => update(range.valueAsNumber, true);
  numInput.onchange = () => Number.isFinite(numInput.valueAsNumber) ? update(numInput.valueAsNumber, true) : update(x0, false);

  viz.bindDrag(canvas, (p) => Math.abs(xFromPointer(p) - x0) <= 0.45, (p) => update(xFromPointer(p), true));
  viz.onPhaseChange((p) => { currentPhase = p; render(); });
  viz.onThemeChange(render);

  function resize() { view = viz.setupCanvas(canvas, undefined, 240); }
  window.addEventListener('resize', () => { resize(); render(); });
  resize();
  update(cfg.initialX0, false);
}
</script>`;
}
