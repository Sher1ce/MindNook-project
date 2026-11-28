"""Offline interactive-html examples for optional use by the tutor."""

from sqlalchemy.orm import Session

from ..schemas.ai_assistant import StrictArgs
from .ai_contract import ToolOutput

_GUIDANCE = (
    "模板可改写、自创。沿用宿主暖白纸面变量与控件，禁止深色背景、LaTeX、外链与网络请求。"
    "数学和物理图对齐具体方程，标轴、振幅、夹角、辅助线与图例。"
    '连续参数用 .param-group 组合 <input type="range" class="slider"> 和 .num-input，双向实时同步。'
    "播放/暂停用 requestAnimationFrame 连续插值或渐进展开，禁止仅靠 setInterval 跳整数帧。"
    "绘图用 ctx.clip() 或 SVG <clipPath> 严格裁剪到坐标网格视口内。"
    "代码演示同步高亮执行行、实际状态和每步因果。使用原生 SVG/Canvas/CSS/JS。"
)
_SKIN_CLASSES = {
    ".card": "纸面卡片容器",
    ".controls": "可换行控件区",
    ".param-group": "标签、滑块和数值输入的横向分组",
    ".slider": "与数值输入双向同步的滑块",
    ".btn": "基础按钮",
    ".btn-primary": "主按钮，与 .btn 一起使用",
    ".num-input": "精确数值输入，输入即暂停并定格",
    ".seg": "分组切换或步骤按钮",
    ".badge": "状态标签",
    ".stage": "演示绘图区",
    ".legend": "图例",
    ".step-note": "当前步骤或图形变化说明",
    ".code-pane": "代码面板，当前行使用 .code-line.active",
}

_TEMPLATES = {
    "memory_stack": """<!-- title: C 函数调用栈：main → f(5) → g(10) -->
<section class="card">
  <div class="controls">
    <button class="btn" type="button">上一步</button>
    <button class="btn btn-primary" type="button">下一步</button>
    <output class="badge" aria-live="polite"></output>
  </div>
  <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,15rem),1fr));gap:8px">
    <div class="code-pane" role="region" aria-label="C 源代码"></div>
    <div class="stage" aria-label="栈从高地址向低地址增长">
      <strong>高地址 → 低地址</strong>
      <div data-frames></div>
    </div>
  </div>
  <div class="step-note" role="status"></div>
  <div class="legend">地址为示意；实际布局取决于编译器和平台。</div>
</section>
<script>
{
  const card = document.currentScript.previousElementSibling;
  const [back, next] = card.querySelectorAll('button');
  const frames = card.querySelector('[data-frames]');
  const source = [
    'int g(int x) {', '  int z = x + 2;', '  return z;', '}',
    'int f(int n) {', '  int y = n * 2;', '  int value = g(y);', '  return value;', '}',
    'int main(void) {', '  int answer = f(5);', '  return answer;', '}'
  ];
  const codeLines = source.map(text => {
    const line = document.createElement('div');
    line.className = 'code-line';
    line.textContent = text;
    card.querySelector('.code-pane').append(line);
    return line;
  });
  const layout = [['main', '0x7FE0', '0x00400028'], ['f', '0x7FC0', '0x00401058'], ['g', '0x7FA0', '0x00401034']];
  const waiting = 'answer = 待赋值';
  const fStart = 'n = 5；y、value 待赋值';
  const fCalling = 'n = 5；y = 10；value 待赋值';
  const fReturned = 'n = 5；y = 10；value = 12';
  const gReturned = 'x = 10；z = 12';
  const steps = [
    [10, [waiting], '进入 main，建立 main 栈帧。调用 f 前，answer 尚未赋值。'],
    [5, [waiting, fStart], '调用 f(5)，保存回到 main 的地址，SP 下移；形参 n 收到 5。'],
    [6, [waiting, fCalling], 'f 算出 y = 10，准备把它作为 g 的实参。'],
    [1, [waiting, fCalling, 'x = 10；z 待赋值'], '调用 g(10)，保存回到 f 的地址；SP 再次下移。'],
    [2, [waiting, fCalling, gReturned], 'g 算出 z = 12，将它作为返回值。'],
    [7, [waiting, fReturned], 'g 的栈帧销毁，SP 回到 f；返回值 12 赋给 value。', gReturned],
    [11, ['answer = 12'], 'f 的栈帧销毁，SP 回到 main；返回值 12 赋给 answer。', fReturned],
    [null, [], 'main 返回 12，最后一帧也销毁；SP 回到调用前的位置。', 'answer = 12']
  ];
  let step = 0;
  function render() {
    const [line, values, note, released] = steps[step];
    codeLines.forEach((row, index) => row.classList.toggle('active', index === line));
    frames.replaceChildren();
    [...values, ...(released ? [released] : [])].forEach((locals, index) => {
      const [name, address, returnAddress] = layout[index];
      const destroyed = index >= values.length;
      const top = index === values.length - 1;
      const frame = document.createElement('div');
      frame.className = 'step-note';
      frame.style.background = top ? 'var(--accent-soft)' : 'var(--bg)';
      if (destroyed) frame.style.border = '1px dashed var(--warn)';
      const header = document.createElement('strong');
      header.textContent = name + ' · ' + address + (top ? ' ← SP' : '') + (destroyed ? ' · 已销毁' : '');
      const details = document.createElement('div');
      details.textContent = '返回地址 ' + returnAddress + '；' + locals;
      frame.append(header, details);
      frames.append(frame);
    });
    const pointer = values.length ? layout[values.length - 1][1] : '0x8000';
    card.querySelector('output').textContent = (step + 1) + ' / ' + steps.length + ' · SP = ' + pointer;
    card.querySelector('[role="status"]').textContent = note;
    back.disabled = step === 0;
    next.disabled = step === steps.length - 1;
  }
  back.onclick = () => { step--; render(); };
  next.onclick = () => { step++; render(); };
  render();
}
</script>""",
    "wave_motion": """<!-- title: 波动与相量合成 · 任意 t 定格 -->
<section class="card">
  <div>y₁ = A₁cos(ωt + φ₁)，y₂ = A₂cos(ωt + φ₂)，y = y₁ + y₂</div>
  <div>A₁ = 1.2，A₂ = 0.8，ω = π rad/s，φ₁ = 30°，φ₂ = 105°</div>
  <div class="controls" style="margin-top:8px">
    <button class="btn btn-primary" type="button" aria-pressed="false">播放</button>
    <div class="param-group">
      <span>t（秒）</span>
      <input class="slider" type="range" min="-6" max="6" step="any" value="0" aria-label="时间滑块（秒）">
      <input class="num-input" type="number" step="any" value="0" aria-label="精确时间 t（秒）">
    </div>
    <output class="badge" aria-live="off"></output>
  </div>
  <div class="stage" style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,14rem),1fr));gap:8px">
    <svg data-phasors viewBox="0 0 240 225" width="100%" role="img" aria-label="两波源相量及合相量、夹角和平行四边形辅助线">
      <path d="M12 112H228 M120 15V210" fill="none" stroke="var(--muted)"/>
      <g fill="currentColor" font-size="10"><text x="202" y="125">实轴</text><text x="125" y="20">虚轴</text></g>
      <path data-helpers fill="none" stroke="var(--muted)" stroke-dasharray="4 4"/>
      <g fill="none" stroke-width="1">
        <path data-angle stroke="var(--warn)"/><path data-angle stroke="var(--muted)"/>
        <path data-angle stroke="currentColor"/><path data-angle stroke="var(--accent)"/>
      </g>
      <g fill="none" stroke-width="2.5">
        <path data-vector stroke="var(--warn)"/><path data-vector stroke="var(--muted)"/><path data-vector stroke="var(--accent)"/>
      </g>
      <g font-size="11" font-weight="bold" text-anchor="middle" paint-order="stroke" stroke="var(--surface)" stroke-width="3">
        <text data-angle-label fill="var(--warn)">φ₁</text><text data-angle-label fill="var(--muted)">φ₂</text>
        <text data-angle-label fill="currentColor">Δφ</text><text data-angle-label fill="var(--accent)">φ合</text>
        <text data-length fill="var(--warn)"></text><text data-length fill="var(--muted)"></text><text data-length fill="var(--accent)"></text>
      </g>
    </svg>
    <svg data-waves viewBox="0 0 300 225" width="100%" role="img" aria-label="两条分波和合成波在相同时间轴上的曲线">
      <path d="M30 108H285 M30 23V198" fill="none" stroke="var(--muted)"/>
      <path d="M154 23V198" fill="none" stroke="var(--muted)" stroke-dasharray="4 4"/>
      <g fill="currentColor" font-size="11">
        <text x="7" y="22">y</text><text x="287" y="112">t</text><text x="13" y="112">0</text>
        <text x="30" y="214">t − T</text><text x="142" y="214">当前 t</text><text x="249" y="214">t + T</text>
      </g>
      <g fill="none" stroke-width="2">
        <path data-curve stroke="var(--warn)"/><path data-curve stroke="var(--muted)"/><path data-curve stroke="var(--accent)"/>
      </g>
      <circle data-sample cx="154" r="3" fill="var(--warn)"/><circle data-sample cx="154" r="3" fill="var(--muted)"/>
      <circle data-sample cx="154" r="4" fill="var(--accent)"/>
    </svg>
  </div>
  <div class="legend">
    <span class="legend-item"><i class="legend-dot" style="background:var(--warn)"></i>y₁ / A₁</span>
    <span class="legend-item"><i class="legend-dot" style="background:var(--muted)"></i>y₂ / A₂</span>
    <span class="legend-item"><i class="legend-dot" style="background:var(--accent)"></i>y / A合</span>
  </div>
  <div class="step-note">虚线平行四边形给出合相量；各箭头在实轴上的投影就是对应波形的瞬时位移。T = 2 s。</div>
</section>
<script>
{
  const card = document.currentScript.previousElementSibling;
  const button = card.querySelector('button');
  const slider = card.querySelector('[type="range"]');
  const input = card.querySelector('.num-input');
  const output = card.querySelector('output');
  const nodes = name => [...card.querySelectorAll('[data-' + name + ']')];
  const [angles, angleLabels, vectors, lengths, curves, samples] =
    ['angle', 'angle-label', 'vector', 'length', 'curve', 'sample'].map(nodes);
  const period = 2;
  const phases = [Math.PI / 6, 7 * Math.PI / 12];
  const amplitudes = [1.2, 0.8];
  const sumPhase = Math.atan2(amplitudes[0] * Math.sin(phases[0]) + amplitudes[1] * Math.sin(phases[1]),
    amplitudes[0] * Math.cos(phases[0]) + amplitudes[1] * Math.cos(phases[1]));
  const origin = [120, 112];
  let time = 0, frame = null, last = null;
  const point = (radius, angle) => [origin[0] + radius * Math.cos(angle), origin[1] - radius * Math.sin(angle)];
  const path = (node, value) => node.setAttribute('d', value);
  const labelAt = (node, position) => { node.setAttribute('x', position[0]); node.setAttribute('y', position[1]); };
  function render() {
    slider.min = Math.min(-6, time);
    slider.max = Math.max(6, time);
    slider.value = time;
    const rotation = Math.PI * (time % period);
    const [first, second] = phases.map(phase => rotation + phase);
    const components = (angle, amplitude) => [amplitude * Math.cos(angle), amplitude * Math.sin(angle)];
    const firstVector = components(first, amplitudes[0]);
    const secondVector = components(second, amplitudes[1]);
    const sum = firstVector.map((value, index) => value + secondVector[index]);
    const values = [firstVector, secondVector, sum];
    const tips = values.map(([horizontal, vertical]) => [origin[0] + 43 * horizontal, origin[1] - 43 * vertical]);
    const basetip = point(43, rotation);
    path(nodes('helpers')[0], 'M' + tips[0] + 'L' + tips[2] + 'L' + tips[1] + ' M' + origin + 'L' + basetip
      + tips.map(tip => ' M' + tip + 'V' + origin[1]).join(''));
    tips.forEach((tip, index) => {
      const vectorAngle = [first, second, rotation + sumPhase][index];
      const arrow = offset => [tip[0] - 7 * Math.cos(vectorAngle + offset), tip[1] + 7 * Math.sin(vectorAngle + offset)];
      path(vectors[index], 'M' + origin + 'L' + tip + ' M' + arrow(0.5) + 'L' + tip + 'L' + arrow(-0.5));
      const size = Math.hypot(...values[index]);
      lengths[index].textContent = ['A₁', 'A₂', 'A合'][index] + ' ' + size.toFixed(2);
      labelAt(lengths[index], point(43 * size + 12, vectorAngle));
    });
    [[rotation, first, 20], [rotation, second, 48], [first, second, 66], [rotation, rotation + sumPhase, 30]]
      .forEach(([start, end, radius], index) => {
        path(angles[index], 'M' + point(radius, start) + ' A' + radius + ',' + radius + ' 0 0 0 ' + point(radius, end));
        labelAt(angleLabels[index], point(radius + 6, (start + end) / 2));
      });
    const readings = offset => {
      const left = amplitudes[0] * Math.cos(first + offset), right = amplitudes[1] * Math.cos(second + offset);
      return [left, right, left + right];
    };
    const plots = ['', '', ''];
    for (let index = 0; index <= 120; index++) {
      readings((index / 60 - 1) * 2 * Math.PI).forEach((value, series) => {
        plots[series] += (index ? ' L' : 'M') + (30 + index * 124 / 60) + ',' + (108 - 39 * value).toFixed(2);
      });
    }
    const instant = readings(0);
    curves.forEach((curve, index) => {
      path(curve, plots[index]);
      samples[index].setAttribute('cy', 108 - 39 * instant[index]);
    });
    output.textContent = 't = ' + time.toPrecision(6) + ' s · y₁ / y₂ / y = ' + instant.map(value => value.toFixed(3)).join(' / ');
  }
  function pause() {
    if (frame !== null) cancelAnimationFrame(frame);
    frame = last = null;
    button.textContent = '播放';
    button.setAttribute('aria-pressed', 'false');
  }
  function tick(stamp) {
    if (last !== null) time += Math.min(50, stamp - last) / 1000;
    last = stamp;
    input.value = time.toFixed(3);
    render();
    frame = requestAnimationFrame(tick);
  }
  button.onclick = () => {
    if (frame !== null) { pause(); return; }
    button.textContent = '暂停';
    button.setAttribute('aria-pressed', 'true');
    frame = requestAnimationFrame(tick);
  };
  slider.oninput = () => { pause(); time = slider.valueAsNumber; input.value = time; render(); };
  input.oninput = () => {
    pause();
    if (Number.isFinite(input.valueAsNumber)) { time = input.valueAsNumber; render(); }
  };
  render();
}
</script>""",
    "data_structure": """<!-- title: 单链表指针遍历 -->
<section class="card">
  <div class="controls">
    <button class="btn btn-primary">沿 next 前进</button>
    <button class="btn">回到头节点</button>
    <output class="badge" aria-live="polite"></output>
  </div>
  <div class="stage">
    <svg viewBox="0 0 320 76" width="100%" role="img" aria-label="A、B、C 依次指向下一项">
      <path d="M55 38h40l-8-5m8 5-8 5 M138 38h40l-8-5m8 5-8 5 M221 38h40l-8-5m8 5-8 5"
        fill="none" stroke="currentColor"/>
      <g text-anchor="middle" fill="currentColor">
        <circle cx="35" cy="38" r="20"/><text x="35" y="44">A</text>
        <circle cx="118" cy="38" r="20"/><text x="118" y="44">B</text>
        <circle cx="201" cy="38" r="20"/><text x="201" y="44">C</text>
        <text x="287" y="44">null</text>
      </g>
    </svg>
  </div>
</section>
<script>
{
  const card = document.currentScript.previousElementSibling;
  const [advance, reset] = card.querySelectorAll('button');
  const nodes = card.querySelectorAll('circle');
  const links = [1, 2, null];
  let pointer = 0;
  function render() {
    nodes.forEach((node, index) => {
      node.setAttribute('fill', index === pointer ? 'var(--accent-soft, honeydew)' : 'transparent');
      node.setAttribute('stroke', index === pointer ? 'var(--accent, seagreen)' : 'currentColor');
    });
    card.querySelector('output').textContent = '指针：' + (['A', 'B', 'C'][pointer] ?? 'null');
    advance.disabled = pointer === null;
  }
  advance.onclick = () => { pointer = links[pointer]; render(); };
  reset.onclick = () => { pointer = 0; render(); };
  render();
}
</script>""",
    "math_plot": """<!-- title: 指数函数的泰勒近似 -->
<section class="card">
  <div class="controls">
    <button class="btn btn-primary" type="button" aria-pressed="false">播放</button>
    <button class="btn" type="button">重置</button>
    <div class="param-group">
      <span>阶数 n</span>
      <input class="slider" type="range" min="0" max="10" step="1" value="0" aria-label="阶数滑块">
      <input class="num-input" type="number" min="0" max="10" step="1" value="0" aria-label="精确阶数">
    </div>
    <div class="param-group">
      <span>展开点 x₀</span>
      <input class="slider" type="range" min="-1.5" max="1.5" step="0.05" value="0" aria-label="展开点滑块">
      <input class="num-input" type="number" min="-1.5" max="1.5" step="0.05" value="0" aria-label="精确展开点">
    </div>
  </div>
  <div class="stage">
    <canvas width="400" height="200" style="display:block;width:100%;max-width:480px;height:auto"
      aria-label="指数函数与泰勒近似在 −2 到 2 之间的曲线"></canvas>
  </div>
  <div class="legend">虚线 eˣ · 实线泰勒近似 · 圆点为展开点 x₀</div>
  <div class="step-note"><output class="badge" aria-live="off"></output></div>
</section>
<script>
{
  const card = document.currentScript.previousElementSibling;
  const [play, reset] = card.querySelectorAll('button');
  const [degreeSlider, centerSlider] = card.querySelectorAll('.slider');
  const [degreeInput, centerInput] = card.querySelectorAll('.num-input');
  const output = card.querySelector('output');
  const ctx = card.querySelector('canvas').getContext('2d');
  const css = getComputedStyle(card);
  const color = name => css.getPropertyValue('--' + name).trim();
  const left = 32, right = 375, top = 12, bottom = 172;
  const px = x => left + (x + 2) * (right - left) / 4;
  const py = y => bottom - (y + 1) * (bottom - top) / 9;
  let progress = 0, center = 0, frame = null, last = null;

  function series(x, degree, mix) {
    const dx = x - center;
    let sum = Math.exp(center), term = sum;
    for (let k = 1; k <= degree; k++) {
      term *= dx / k;
      sum += term;
    }
    // Pₙ + mix · (Pₙ₊₁ − Pₙ)
    return sum + mix * term * dx / (degree + 1);
  }
  function plot(fn, ink, dash) {
    ctx.strokeStyle = ink;
    ctx.setLineDash(dash);
    ctx.beginPath();
    for (let i = 0; i <= 200; i++) {
      const x = -2 + i / 50;
      if (i === 0) ctx.moveTo(px(x), py(fn(x)));
      else ctx.lineTo(px(x), py(fn(x)));
    }
    ctx.stroke();
  }
  function render() {
    const degree = Math.floor(progress), mix = progress - degree;
    const approximation = x => series(x, degree, mix);
    ctx.clearRect(0, 0, 400, 200);
    ctx.strokeStyle = color('line');
    ctx.lineWidth = 1;
    ctx.strokeRect(left, top, right - left, bottom - top);
    ctx.beginPath();
    for (let x = -1; x <= 1; x++) {
      ctx.moveTo(px(x), top); ctx.lineTo(px(x), bottom);
    }
    for (let y = 0; y <= 6; y += 2) {
      ctx.moveTo(left, py(y)); ctx.lineTo(right, py(y));
    }
    ctx.stroke();
    ctx.strokeStyle = ctx.fillStyle = color('muted');
    ctx.font = '12px system-ui';
    ctx.beginPath();
    ctx.moveTo(left, py(0)); ctx.lineTo(right, py(0));
    ctx.moveTo(px(0), top); ctx.lineTo(px(0), bottom);
    ctx.stroke();
    for (let x = -2; x <= 2; x++) ctx.fillText(String(x), px(x) - 5, 190);
    for (let y = 0; y <= 8; y += 2) ctx.fillText(String(y), 12, py(y) + 4);
    ctx.fillText('x', right + 8, py(0) + 4);
    ctx.fillText('y', px(0) + 7, top + 12);
    ctx.save();
    ctx.beginPath();
    ctx.rect(left, top, right - left, bottom - top);
    ctx.clip();
    ctx.lineWidth = 2;
    plot(Math.exp, color('muted'), [5, 4]);
    plot(approximation, color('accent'), []);
    ctx.fillStyle = color('accent');
    ctx.beginPath();
    ctx.arc(px(center), py(Math.exp(center)), 3.5, 0, 2 * Math.PI);
    ctx.fill();
    ctx.restore();
    const order = mix ? 'P' + degree + ' → P' + (degree + 1) + '（' + Math.floor(mix * 100) + '%）' : 'n = ' + degree;
    output.textContent = order + ' · x = 2 处绝对误差 ' + Math.abs(Math.exp(2) - approximation(2)).toPrecision(3);
  }
  function syncDegree() {
    degreeInput.value = degreeSlider.value = Math.floor(progress);
  }
  const reduceMotion = matchMedia('(prefers-reduced-motion: reduce)');
  function pause() {
    if (frame !== null) cancelAnimationFrame(frame);
    frame = last = null;
    play.textContent = reduceMotion.matches ? '下一阶' : '播放';
    play.setAttribute('aria-pressed', 'false');
  }
  function tick(stamp) {
    if (last !== null) progress = Math.min(10, progress + Math.min(50, stamp - last) / 850);
    last = stamp;
    syncDegree();
    render();
    if (progress < 10) frame = requestAnimationFrame(tick);
    else pause();
  }
  function pair(slider, input, update) {
    slider.oninput = () => {
      pause();
      input.value = slider.value;
      update(slider.valueAsNumber);
      render();
    };
    input.oninput = () => {
      pause();
      if (!Number.isFinite(input.valueAsNumber)) return;
      slider.value = input.value;
      update(slider.valueAsNumber);
      render();
    };
    input.onchange = () => { input.value = slider.value; };
  }
  pair(degreeSlider, degreeInput, value => { progress = value; });
  pair(centerSlider, centerInput, value => { center = value; });
  play.onclick = () => {
    if (frame !== null) { pause(); return; }
    if (reduceMotion.matches) {
      progress = progress >= 10 ? 0 : Math.floor(progress) + 1;
      syncDegree();
      render();
      return;
    }
    if (progress >= 10) progress = 0;
    play.textContent = '暂停';
    play.setAttribute('aria-pressed', 'true');
    frame = requestAnimationFrame(tick);
  };
  reset.onclick = () => {
    pause();
    progress = center = 0;
    syncDegree();
    centerInput.value = centerSlider.value = 0;
    render();
  };
  reduceMotion.addEventListener('change', pause);
  pause();
  render();
}
</script>""",
    "step_flow": """<!-- title: 一元一次方程分步推导 -->
<section class="card">
  <div class="controls">
    <button class="btn">上一步</button>
    <button class="btn btn-primary">下一步</button>
    <output class="badge" aria-live="polite"></output>
  </div>
  <div class="stage">
    <svg viewBox="0 0 260 64" width="100%" aria-label="当前等式" role="img">
      <rect x="2" y="2" width="256" height="60" rx="8" fill="var(--accent-soft, honeydew)"/>
      <text x="130" y="39" text-anchor="middle" fill="currentColor" font-size="22"></text>
    </svg>
    <div role="status"></div>
  </div>
</section>
<script>
{
  const card = document.currentScript.previousElementSibling;
  const [back, forward] = card.querySelectorAll('button');
  const steps = [
    ['2x + 3 = 11', '从原方程开始。'],
    ['2x = 8', '等式两边同时减去 3。'],
    ['x = 4', '等式两边同时除以 2。']
  ];
  let step = 0;
  function render() {
    const [equation, reason] = steps[step];
    card.querySelector('text').textContent = equation;
    card.querySelector('[role="status"]').textContent = equation + '。' + reason;
    card.querySelector('output').textContent = (step + 1) + ' / ' + steps.length;
    back.disabled = step === 0;
    forward.disabled = step === steps.length - 1;
  }
  back.onclick = () => { step--; render(); };
  forward.onclick = () => { step++; render(); };
  render();
}
</script>""",
    "physics_vector": """<!-- title: 向量的首尾相接 -->
<section class="card">
  <div class="controls">
    <label>B 的横分量 <input type="range" min="-3" max="3" value="-1"></label>
    <output class="badge" aria-live="polite"></output>
  </div>
  <div class="stage">
    <svg viewBox="0 0 275 145" width="100%" role="img" aria-label="向量 A、B 和合向量">
      <defs>
        <marker id="vector-tip" markerWidth="7" markerHeight="7" refX="6" refY="3" orient="auto">
          <path d="M0 0L6 3L0 6Z" fill="currentColor"/>
        </marker>
      </defs>
      <path d="M12 118H255 M30 138V12" fill="none" stroke="var(--line, silver)"/>
      <g fill="currentColor" font-size="12"><text x="257" y="122">x</text><text x="24" y="11">y</text></g>
      <g marker-end="url(#vector-tip)" stroke-width="2">
        <line stroke="currentColor"/>
        <line stroke="currentColor" stroke-dasharray="5 3"/>
        <line stroke="var(--accent, seagreen)"/>
      </g>
    </svg>
    <div>实线 A · 虚线 B · 绿色 A + B</div>
  </div>
</section>
<script>
{
  const card = document.currentScript.previousElementSibling;
  const slider = card.querySelector('input');
  const [a, b, sum] = card.querySelectorAll('line');
  function draw(line, x1, y1, x2, y2) {
    line.setAttribute('x1', 30 + 32 * x1);
    line.setAttribute('y1', 118 - 32 * y1);
    line.setAttribute('x2', 30 + 32 * x2);
    line.setAttribute('y2', 118 - 32 * y2);
  }
  function render() {
    const bx = Number(slider.value);
    draw(a, 0, 0, 3, 1);
    draw(b, 3, 1, 3 + bx, 3);
    draw(sum, 0, 0, 3 + bx, 3);
    card.querySelector('output').textContent = `A + B = (${3 + bx}, 3)`;
  }
  slider.oninput = render;
  render();
}
</script>""",
}


class VizTemplateArgs(StrictArgs):
    category: str = "memory_stack"


def get_viz_template(db: Session, user_id: str, args: VizTemplateArgs) -> ToolOutput:
    """Return a built-in reference or catalog guidance for an unknown category."""
    reference = _TEMPLATES.get(args.category, "")
    guidance = _GUIDANCE
    if not reference:
        guidance = "该类别暂无示例，可从下列类别选一个参考，或直接用画板外壳自由创作。" + guidance
    return ToolOutput({
        "category": args.category if reference else None,
        "available_categories": list(_TEMPLATES),
        "guidance": guidance,
        "skin_classes": _SKIN_CLASSES.copy(),
        "reference_html": reference,
    })


TOOL_DEFINITIONS = (
    (
        "get_viz_template",
        "按需查阅离线交互画板参考，可自由改写或自创。类别："
        + "、".join(_TEMPLATES),
        VizTemplateArgs,
        get_viz_template,
    ),
)
