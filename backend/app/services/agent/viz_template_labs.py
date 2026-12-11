"""Cross-subject interactive lab templates (probability distribution & physics/circuit vector)."""

LAB_TEMPLATES = {
    "prob_dist_lab": """<!-- title: 概率分布交互实验台 · 二项分布与正态近似 -->
<section class="card">
  <div class="controls">
    <div class="param-group">
      <label for="prob-n">试验次数 n</label>
      <input id="prob-n" class="slider" type="range" min="4" max="36" step="1" value="12">
      <input id="prob-n-num" class="num-input" type="number" min="4" max="36" step="1" value="12">
    </div>
    <div class="param-group">
      <label for="prob-p">成功概率 p</label>
      <input id="prob-p" class="slider" type="range" min="0.1" max="0.9" step="0.05" value="0.5">
      <input id="prob-p-num" class="num-input" type="number" min="0.1" max="0.9" step="0.05" value="0.5">
    </div>
    <label class="badge"><input id="prob-norm" type="checkbox" checked> 叠加正态近似曲线</label>
  </div>
  <div class="stage">
    <canvas id="prob-cv" height="240"></canvas>
  </div>
  <p id="prob-note" class="step-note"></p>
</section>
<script>
{
  const viz = window.MindNookViz;
  const cv = document.getElementById('prob-cv');
  const nRng = document.getElementById('prob-n');
  const nNum = document.getElementById('prob-n-num');
  const pRng = document.getElementById('prob-p');
  const pNum = document.getElementById('prob-p-num');
  const normCb = document.getElementById('prob-norm');
  const note = document.getElementById('prob-note');
  let n = 12, p = 0.5, view;
  const comb = (nn, kk) => {
    let r = 1;
    for (let i = 1; i <= kk; i++) r = r * (nn - kk + i) / i;
    return r;
  };
  function render() {
    if (!view) return;
    const { ctx, width, height } = view;
    const pad = 32, w = width - pad * 2, h = height - pad * 2;
    ctx.clearRect(0, 0, width, height);
    const probs = [];
    let maxP = 0.01;
    for (let k = 0; k <= n; k++) {
      const pk = comb(n, k) * Math.pow(p, k) * Math.pow(1 - p, n - k);
      probs.push(pk);
      if (pk > maxP) maxP = pk;
    }
    const mu = n * p, sigma = Math.sqrt(n * p * (1 - p));
    const bw = w / (n + 1);
    for (let k = 0; k <= n; k++) {
      const bh = (probs[k] / (maxP * 1.15)) * h;
      ctx.fillStyle = viz.cssVar('--accent');
      ctx.globalAlpha = 0.72;
      ctx.fillRect(pad + k * bw + 2, height - pad - bh, Math.max(3, bw - 4), bh);
    }
    ctx.globalAlpha = 1;
    if (normCb.checked && sigma > 0.2) {
      ctx.strokeStyle = viz.cssVar('--warn');
      ctx.lineWidth = 2;
      ctx.beginPath();
      for (let i = 0; i <= 80; i++) {
        const x = (i / 80) * n;
        const g = Math.exp(-0.5 * Math.pow((x - mu) / sigma, 2)) / (sigma * Math.sqrt(2 * Math.PI));
        const px = pad + (x + 0.5) * bw;
        const py = height - pad - (g / (maxP * 1.15)) * h;
        if (i === 0) ctx.moveTo(px, py); else ctx.lineTo(px, py);
      }
      ctx.stroke();
    }
    note.textContent = `E(X) = np = ${mu.toFixed(2)} · σ = ${sigma.toFixed(2)} · np=${(n*p).toFixed(1)}, n(1-p)=${(n*(1-p)).toFixed(1)}`;
  }
  function sync(emit) {
    n = Math.max(4, Math.min(36, Math.round(Number(nRng.value) || 12)));
    p = Math.max(0.1, Math.min(0.9, Math.round(Number(pRng.value) * 20) / 20 || 0.5));
    nRng.value = nNum.value = String(n);
    pRng.value = pNum.value = String(p);
    render();
    if (emit) viz.emitOutcome(`n=${n}, p=${p}, 均值=${(n*p).toFixed(2)}`, { n, p });
  }
  nRng.oninput = () => sync(true);
  nNum.onchange = () => { nRng.value = nNum.value; sync(true); };
  pRng.oninput = () => sync(true);
  pNum.onchange = () => { pRng.value = pNum.value; sync(true); };
  normCb.onchange = render;
  const resize = () => { view = viz.setupCanvas(cv, undefined, 240); };
  window.addEventListener('resize', () => { resize(); render(); });
  viz.onThemeChange(render);
  resize();
  sync(false);
}
</script>""",
    "physics_vector_circuit": """<!-- title: 力学与电路矢量合成实验台 -->
<section class="card">
  <div class="controls">
    <div class="param-group">
      <label for="vec-a">分量 A（或电阻 R）</label>
      <input id="vec-a" class="slider" type="range" min="1" max="12" step="0.5" value="6">
      <input id="vec-a-num" class="num-input" type="number" min="1" max="12" step="0.5" value="6">
    </div>
    <div class="param-group">
      <label for="vec-b">正交分量 B（或电抗 X）</label>
      <input id="vec-b" class="slider" type="range" min="-10" max="10" step="0.5" value="8">
      <input id="vec-b-num" class="num-input" type="number" min="-10" max="10" step="0.5" value="8">
    </div>
  </div>
  <div class="stage">
    <canvas id="vec-cv" height="240"></canvas>
  </div>
  <p id="vec-note" class="step-note"></p>
</section>
<script>
{
  const viz = window.MindNookViz;
  const cv = document.getElementById('vec-cv');
  const aRng = document.getElementById('vec-a');
  const aNum = document.getElementById('vec-a-num');
  const bRng = document.getElementById('vec-b');
  const bNum = document.getElementById('vec-b-num');
  const note = document.getElementById('vec-note');
  let a = 6, b = 8, view;
  function arrow(ctx, x1, y1, x2, y2, color, dash) {
    ctx.save();
    ctx.strokeStyle = color;
    ctx.fillStyle = color;
    ctx.lineWidth = 2.2;
    if (dash) ctx.setLineDash([4, 3]);
    ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke();
    ctx.setLineDash([]);
    const ang = Math.atan2(y2 - y1, x2 - x1);
    ctx.beginPath();
    ctx.moveTo(x2, y2);
    ctx.lineTo(x2 - 8 * Math.cos(ang - 0.35), y2 - 8 * Math.sin(ang - 0.35));
    ctx.lineTo(x2 - 8 * Math.cos(ang + 0.35), y2 - 8 * Math.sin(ang + 0.35));
    ctx.closePath(); ctx.fill();
    ctx.restore();
  }
  function render() {
    if (!view) return;
    const { ctx, width, height } = view;
    ctx.clearRect(0, 0, width, height);
    const ox = 64, oy = height * 0.55, sc = 13;
    ctx.strokeStyle = viz.cssVar('--line');
    ctx.beginPath(); ctx.moveTo(24, oy); ctx.lineTo(width - 20, oy); ctx.moveTo(ox, 20); ctx.lineTo(ox, height - 20); ctx.stroke();
    const ax = ox + a * sc, by = oy - b * sc;
    arrow(ctx, ox, oy, ax, oy, viz.cssVar('--accent'), false);
    arrow(ctx, ax, oy, ax, by, viz.cssVar('--positive'), true);
    arrow(ctx, ox, oy, ax, by, viz.cssVar('--warn'), false);
    const mag = Math.hypot(a, b);
    const deg = (Math.atan2(b, a) * 180 / Math.PI).toFixed(1);
    note.textContent = `合矢量模长 |Z| = √(A²+B²) = ${mag.toFixed(2)} · 夹角 θ = ${deg}°`;
  }
  function sync(emit) {
    a = Math.max(1, Math.min(12, Number(aRng.value) || 6));
    b = Math.max(-10, Math.min(10, Number(bRng.value) || 0));
    aRng.value = aNum.value = String(a);
    bRng.value = bNum.value = String(b);
    render();
    if (emit) viz.emitOutcome(`A=${a}, B=${b}, |Z|=${Math.hypot(a,b).toFixed(2)}`, { a, b });
  }
  aRng.oninput = () => sync(true);
  aNum.onchange = () => { aRng.value = aNum.value; sync(true); };
  bRng.oninput = () => sync(true);
  bNum.onchange = () => { bRng.value = bNum.value; sync(true); };
  const resize = () => { view = viz.setupCanvas(cv, undefined, 240); };
  window.addEventListener('resize', () => { resize(); render(); });
  viz.onThemeChange(render);
  resize();
  sync(false);
}
</script>""",
}
