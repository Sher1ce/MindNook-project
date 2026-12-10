"""Interactive teaching examples that use the offline MindNook visualization runtime."""

EXTRA_TEMPLATES = {
    "gradient_descent": """<!-- title: 梯度下降：学习率怎样改变路径 -->
<section class="card">
  <div class="controls">
    <div class="seg" role="group" aria-label="学习率预设">
      <button type="button" class="btn" data-rate="0.06">小步收敛</button>
      <button type="button" class="btn" data-rate="0.23">快速收敛</button>
      <button type="button" class="btn" data-rate="0.51">振荡发散</button>
    </div>
    <div class="param-group">
      <label for="gd-rate">学习率 η</label>
      <input id="gd-rate" class="slider" type="range" min="0.01" max="0.55" step="0.01" value="0.23">
      <input class="num-input" aria-label="学习率数值" type="number" min="0.01" max="0.55" step="0.01" value="0.23">
    </div>
    <button class="btn btn-primary" type="button" data-play>播放</button>
    <button class="btn" type="button" data-step>下一步</button>
    <button class="btn" type="button" data-reset>回到起点</button>
  </div>
  <div class="stage">
    <svg viewBox="0 0 360 230" width="100%" role="img" aria-label="目标函数等高线与迭代路径">
      <defs><clipPath id="gd-window"><rect x="16" y="10" width="328" height="210"/></clipPath></defs>
      <g clip-path="url(#gd-window)">
        <path d="M16 115H344 M180 10V220" stroke="var(--line)" fill="none"/>
        <g data-contours fill="none" stroke="var(--line)"></g>
        <polyline data-trail fill="none" stroke="var(--accent)" stroke-width="2.5"/>
        <circle data-start r="6" fill="var(--surface)" stroke="var(--accent)" stroke-width="2"/>
        <circle data-dot r="4" fill="var(--accent)"/>
      </g>
      <g fill="var(--muted)" font-size="11"><text x="334" y="108">x</text><text x="186" y="19">y</text></g>
    </svg>
  </div>
  <div class="legend">细线：f(x, y) = x² + 2y² 的等高线。拖动空心点改变起点。</div>
  <div class="step-note" data-note></div>
</section>
<script>
{
  const card = document.currentScript.previousElementSibling;
  const viz = window.MindNookViz;
  const svg = card.querySelector('svg');
  const [range, number] = card.querySelectorAll('input');
  const play = card.querySelector('[data-play]');
  const note = card.querySelector('[data-note]');
  const trail = card.querySelector('[data-trail]');
  const dot = card.querySelector('[data-dot]');
  const origin = card.querySelector('[data-start]');
  const presets = [...card.querySelectorAll('[data-rate]')];
  const toSvg = ([x, y]) => [180 + x * 44, 115 - y * 44];
  const duration = 5;
  const count = 12;
  let start = [2.7, 1.25], path = [], elapsed = 0, rate = 0.23;
  for (const r of [0.55, 1.1, 1.7, 2.3, 3, 3.6]) {
    const ellipse = document.createElementNS('http://www.w3.org/2000/svg', 'ellipse');
    for (const [key, val] of [['cx',180], ['cy',115], ['rx',44*r], ['ry',44*r/Math.SQRT2]]) {
      ellipse.setAttribute(key, val);
    }
    card.querySelector('[data-contours]').append(ellipse);
  }
  function place(node, point) {
    const [x, y] = toSvg(point);
    node.setAttribute('cx', x); node.setAttribute('cy', y);
  }
  function render(seconds, progress, playing) {
    elapsed = seconds;
    const position = progress * count;
    const step = Math.min(count, Math.floor(position + 1e-8));
    const a = path[step], b = path[Math.min(count, step + 1)];
    const t = Math.max(0, position - step);
    const interpolated = a.map((value, i) => value + (b[i] - value) * t);
    place(origin, start); place(dot, interpolated);
    trail.setAttribute('points', [...path.slice(0, step + 1), interpolated].map(toSvg).join(' '));
    play.textContent = playing ? '暂停' : '播放';
    note.textContent = `第 ${step} 步 · f = ${(a[0]**2 + 2*a[1]**2).toFixed(3)} · `
      + `y 每步乘 ${(1 - 4*rate).toFixed(2)}，${rate > 0.5 ? '绝对值增大，发生发散' : rate === 0.5 ? '正负交替，幅度不变' : '幅度逐步缩小'}。`;
  }
  const player = viz.createPlayer({duration, loop:false, onFrame:render});
  function restart(nextRate) {
    rate = Math.round(100*Math.max(0.01, Math.min(0.55, nextRate))) / 100;
    range.value = number.value = String(rate);
    for (const button of presets) {
      const selected = Number(button.dataset.rate) === rate;
      button.classList.toggle('active', selected); button.setAttribute('aria-pressed', selected);
    }
    path = [start];
    for (let i = 0; i < count; i++) {
      const [x, y] = path.at(-1);
      path.push([x*(1-2*rate), y*(1-4*rate)]);
    }
    player.reset();
  }
  for (const button of presets) button.onclick = () => restart(Number(button.dataset.rate));
  range.oninput = () => restart(range.valueAsNumber);
  number.onchange = () => restart(Number.isFinite(number.valueAsNumber) ? number.valueAsNumber : rate);
  play.onclick = () => { if (elapsed >= duration) player.reset(); player.toggle(); };
  card.querySelector('[data-step]').onclick = () => {
    player.pause(); player.seek((Math.floor(elapsed / duration * count + 1e-8) + 1) * duration / count);
  };
  card.querySelector('[data-reset]').onclick = () => player.reset();
  const fromPointer = event => {
    const local = new DOMPoint(event.clientX, event.clientY).matrixTransform(svg.getScreenCTM().inverse());
    return [local.x, local.y];
  };
  viz.bindDrag(svg, (p, event) => {
    const [x, y] = fromPointer(event), [sx, sy] = toSvg(start);
    return Math.hypot(x - sx, y - sy) <= 16;
  }, (p, event) => {
    const [x, y] = fromPointer(event);
    start = [Math.max(-3.4, Math.min(3.4, (x-180)/44)), Math.max(-2, Math.min(2, (115-y)/44))];
    restart(rate);
  });
  restart(rate);
}
</script>""",
    "sorting_compare": """<!-- title: 排序对比：冒泡排序与插入排序 -->
<section class="card">
  <div class="controls">
    <div class="seg" role="group" aria-label="数组预设">
      <button class="btn" type="button" data-preset="mixed">乱序</button>
      <button class="btn" type="button" data-preset="nearly">近乎有序</button>
      <button class="btn" type="button" data-preset="reverse">逆序</button>
    </div>
    <button class="btn btn-primary" type="button" data-play>播放</button>
    <button class="btn" type="button" data-back>上一步</button>
    <button class="btn" type="button" data-next>下一步</button>
    <output class="badge"></output>
  </div>
  <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,14rem),1fr));gap:8px">
    <div class="stage" data-sort="bubble">
      <strong>冒泡排序</strong><svg viewBox="0 0 240 110" width="100%" role="img" aria-label="冒泡排序柱状图"></svg>
      <div class="step-note"></div>
    </div>
    <div class="stage" data-sort="insertion">
      <strong>插入排序</strong><svg viewBox="0 0 240 110" width="100%" role="img" aria-label="插入排序柱状图"></svg>
      <div class="step-note"></div>
    </div>
  </div>
  <div class="legend">高亮为本步比较的一对元素。每次比较记为一步，必要时交换。</div>
</section>
<script>
{
  const card = document.currentScript.previousElementSibling;
  const viz = window.MindNookViz;
  const play = card.querySelector('[data-play]');
  const panels = [...card.querySelectorAll('[data-sort]')];
  const buttons = [...card.querySelectorAll('[data-preset]')];
  const presets = {mixed:[3,6,2,5,1,4], nearly:[1,2,4,3,5,6], reverse:[6,5,4,3,2,1]};
  const interval = 0.50;
  let player, position, lastStep, runs;
  const svgNS = 'http://www.w3.org/2000/svg';
  function trace(values, algorithm) {
    const items = [...values];
    let swaps = 0;
    const frames = [{items:[...items], pair:[], swaps}];
    function compare(i, j) {
      const pair = [items[i], items[j]];
      const swapped = pair[0] > pair[1];
      if (swapped) { [items[i],items[j]] = [items[j],items[i]]; swaps++; }
      frames.push({items:[...items], pair, swaps});
      return swapped;
    }
    if (algorithm === 'bubble') {
      for (let end = items.length - 1; end > 0; end--) {
        let changed = false;
        for (let i = 0; i < end; i++) if (compare(i, i+1)) changed = true;
        if (!changed) break;
      }
    } else {
      for (let i = 1; i < items.length; i++) {
        for (let j = i; j > 0 && compare(j-1,j); j--) { /* 插入到左侧有序段 */ }
      }
    }
    return frames;
  }
  const bars = panels.map(panel => {
    const svg = panel.querySelector('svg');
    return presets.nearly.map(value => {
      const bar = document.createElementNS(svgNS, 'g');
      const rect = document.createElementNS(svgNS, 'rect');
      const label = document.createElementNS(svgNS, 'text');
      const height = value * 12;
      rect.setAttribute('x', 0); rect.setAttribute('y', 83 - height);
      rect.setAttribute('width', 28); rect.setAttribute('height', height); rect.setAttribute('rx', 4);
      label.setAttribute('x', 14); label.setAttribute('y', 102);
      label.setAttribute('fill', 'var(--text)'); label.setAttribute('text-anchor', 'middle');
      label.textContent = value;
      bar.append(rect, label); svg.append(bar);
      return {value, bar, rect};
    });
  });
  function render(seconds, progress, playing) {
    position = Math.min(lastStep, seconds / interval);
    const step = Math.floor(position + 1e-8);
    const blend = Math.max(0, Math.min(1, position-step));
    for (let i = 0; i < panels.length; i++) {
      const run = runs[i], index = Math.min(step, run.length-1);
      const a = run[index], b = run[Math.min(index+1, run.length-1)];
      for (const {value, bar, rect} of bars[i]) {
        const x = a.items.indexOf(value), nextX = b.items.indexOf(value);
        bar.setAttribute('transform', `translate(${5 + 39*(x + (nextX-x)*blend)},0)`);
        const pair = blend > 0 && playing ? b.pair : a.pair;
        rect.setAttribute('fill', pair.includes(value) ? 'var(--accent)' : 'var(--accent-soft)');
        rect.setAttribute('stroke', 'var(--accent)');
      }
      const [left, right] = a.pair;
      const detail = index ? ` · ${left} 与 ${right}${left > right ? '逆序，已交换' : '顺序正确'}` : '';
      const prefix = step >= run.length-1 ? '排序完成 · ' : '';
      panels[i].querySelector('.step-note').textContent = `${prefix}比较 ${index} 次 · 交换 ${a.swaps} 次${detail}`;
    }
    card.querySelector('output').textContent = `${step} / ${lastStep}`;
    play.textContent = playing ? '暂停' : '播放';
    card.querySelector('[data-back]').disabled = position === 0;
    card.querySelector('[data-next]').disabled = step >= lastStep;
  }
  function select(name) {
    if (player) player.pause();
    runs = panels.map(panel => trace(presets[name], panel.dataset.sort));
    lastStep = Math.max(...runs.map(run => run.length - 1));
    player = viz.createPlayer({duration:lastStep*interval, loop:false, onFrame:render});
    for (const button of buttons) {
      const selected = button.dataset.preset === name;
      button.classList.toggle('active', selected); button.setAttribute('aria-pressed', selected);
    }
    player.seek(0);
  }
  for (const button of buttons) button.onclick = () => select(button.dataset.preset);
  play.onclick = () => { if (position >= lastStep) player.reset(); player.toggle(); };
  card.querySelector('[data-back]').onclick = () => { player.pause(); player.seek((Math.ceil(position-1e-8)-1)*interval); };
  card.querySelector('[data-next]').onclick = () => { player.pause(); player.seek((Math.floor(position+1e-8)+1)*interval); };
  select('mixed');
}
</script>""",
    "calculus_tangent_riemann": """<!-- title: 微积分：切线斜率与黎曼和 -->
<section class="card">
  <div class="controls">
    <div class="seg" role="group" aria-label="微积分演示">
      <button class="btn" type="button" data-mode="tangent">切线</button>
      <button class="btn" type="button" data-mode="riemann">黎曼和</button>
    </div>
    <div class="seg" role="group" aria-label="演算预设" data-presets>
      <button class="btn" type="button"></button><button class="btn" type="button"></button><button class="btn" type="button"></button>
    </div>
    <div class="param-group">
      <label for="calculus-value"></label>
      <input id="calculus-value" class="slider" type="range">
      <input class="num-input" type="number">
    </div>
  </div>
  <div class="stage"><canvas role="img" aria-label="二次函数曲线与切线或黎曼矩形"></canvas></div>
  <div class="legend">f(x) = x²。切线模式可拖动接触点，黎曼和模式可悬停查看取样矩形。</div>
  <div class="step-note"></div>
</section>
<script>
{
  const card = document.currentScript.previousElementSibling;
  const viz = window.MindNookViz;
  const canvas = card.querySelector('canvas');
  const note = card.querySelector('.step-note');
  const label = card.querySelector('label');
  const presets = [...card.querySelectorAll('[data-presets] button')];
  const modes = [...card.querySelectorAll('[data-mode]')];
  const [range, number] = card.querySelectorAll('input');
  const tangent = {label:'切点 x₀', values:[-1, 0, 1], names:['负斜率','水平切线','正斜率'], bounds:[-2,2,0.05]};
  const riemann = {label:'等分数 n', values:[0, 0.5, 1], names:['左端点','中点','右端点'], bounds:[2,40,1]};
  let mode = tangent, x0 = 1, count = 8, sample = 0.5, hovered = -1, view;
  const pad = 24, ymin = -1, ymax = 5.8, xmin = -2.4, xmax = 2.4;
  const x = value => pad + (value-xmin) * (view.width-2*pad) / (xmax-xmin);
  const y = value => view.height-pad-(value-ymin)*(view.height-2*pad)/(ymax-ymin);
  const valueAt = p => xmin + (p.x*view.width/p.w-pad)*(xmax-xmin)/(view.width-2*pad);
  const color = name => viz.themeVar(name, getComputedStyle(card).getPropertyValue('--text').trim());
  function line(ctx, colorValue, x1, y1, x2, y2) {
    ctx.strokeStyle = colorValue; ctx.beginPath(); ctx.moveTo(x1,y1); ctx.lineTo(x2,y2); ctx.stroke();
  }
  function draw() {
    const {ctx,width,height} = view;
    ctx.clearRect(0,0,width,height);
    ctx.save(); ctx.beginPath(); ctx.rect(pad,pad,width-2*pad,height-2*pad); ctx.clip();
    ctx.lineWidth = 1;
    for (const tick of [0,1,2,3,4,5]) line(ctx, color('--line'), x(xmin),y(tick),x(xmax),y(tick));
    for (const tick of [-2,-1,0,1,2]) line(ctx, color('--line'), x(tick),y(ymin),x(tick),y(ymax));
    line(ctx, color('--muted'), x(xmin),y(0),x(xmax),y(0));
    const dx = 2 / count;
    let sum = 0;
    if (mode === riemann) {
      for (let i = 0; i < count; i++) {
        const a = i*dx, heightAt = (a+sample*dx)**2;
        sum += dx*heightAt;
        ctx.fillStyle = color(i === hovered ? '--accent' : '--accent-soft');
        ctx.strokeStyle = color('--accent');
        ctx.fillRect(x(a),y(heightAt),x(dx)-x(0),y(0)-y(heightAt));
        ctx.strokeRect(x(a),y(heightAt),x(dx)-x(0),y(0)-y(heightAt));
      }
    }
    line(ctx, color('--muted'), x(0),y(ymin),x(0),y(ymax));
    ctx.lineWidth = 2;
    ctx.strokeStyle = color('--accent'); ctx.beginPath();
    for (let i = 0; i <= 120; i++) {
      const t = xmin+i*(xmax-xmin)/120;
      if (i === 0) ctx.moveTo(x(t),y(t*t)); else ctx.lineTo(x(t),y(t*t));
    }
    ctx.stroke();
    if (mode === tangent) {
      const tangentAt = t => 2*x0*t-x0*x0;
      line(ctx, color('--warn'), x(xmin),y(tangentAt(xmin)),x(xmax),y(tangentAt(xmax)));
      ctx.fillStyle = color('--warn'); ctx.beginPath(); ctx.arc(x(x0),y(x0*x0),5,0,2*Math.PI); ctx.fill();
    }
    ctx.restore();
    ctx.fillStyle = color('--text'); ctx.font = '11px system-ui'; ctx.textAlign = 'center';
    for (const tick of [-2,-1,0,1,2]) ctx.fillText(String(tick),x(tick),y(0)+15);
    ctx.fillText('x',width-pad+10,y(0)+3); ctx.fillText('y',x(0),pad-6);
    const detail = hovered >= 0 ? ` · 第 ${hovered+1} 个矩形高 ${(((hovered+sample)*dx)**2).toFixed(3)}` : '';
    note.textContent = mode === tangent ? `x₀ = ${x0.toFixed(2)} · f′(x₀) = ${(2*x0).toFixed(2)}`
      : `区间 [0, 2] · Δx = ${dx.toFixed(3)} · 近似 ${sum.toFixed(4)} · 精确积分 8/3${detail}`;
  }
  function refresh(value) {
    if (mode === tangent) x0 = Math.max(-2, Math.min(2, Math.round(20*value)/20));
    else count = Math.max(2, Math.min(40, Math.round(value)));
    update();
  }
  function update() {
    const selected = mode === tangent ? x0 : sample;
    label.textContent = mode.label;
    number.setAttribute('aria-label', mode.label + '数值');
    for (const input of [range, number]) {
      [input.min,input.max,input.step] = mode.bounds;
      input.value = mode === tangent ? x0 : count;
    }
    for (const [i, button] of presets.entries()) {
      button.textContent = mode.names[i];
      setSelected(button, mode.values[i] === selected);
    }
    for (const button of modes) setSelected(button, (button.dataset.mode === 'tangent') === (mode === tangent));
    hovered = -1;
    draw();
  }
  function setSelected(button, selected) {
    button.classList.toggle('active', selected); button.setAttribute('aria-pressed', selected);
  }
  for (const button of modes) button.onclick = () => { mode = button.dataset.mode === 'tangent' ? tangent : riemann; update(); };
  presets.forEach((button, i) => { button.onclick = () => {
    if (mode === tangent) x0 = mode.values[i]; else sample = mode.values[i];
    update();
  }; });
  range.oninput = () => refresh(range.valueAsNumber);
  number.onchange = () => Number.isFinite(number.valueAsNumber) ? refresh(number.valueAsNumber) : update();
  viz.bindDrag(canvas, p => mode === tangent && Math.abs(valueAt(p)-x0) <= 0.32, p => refresh(valueAt(p)));
  viz.bindHover(canvas, p => {
    if (mode !== riemann) return;
    const next = Math.floor(valueAt(p) * count / 2);
    const index = next >= 0 && next < count ? next : -1;
    if (index !== hovered) { hovered = index; draw(); }
  }, () => { if (hovered >= 0) { hovered = -1; draw(); } });
  function resize() { view = viz.setupCanvas(canvas, undefined, 250); }
  window.addEventListener('resize', () => { resize(); draw(); });
  viz.onThemeChange(draw);
  resize(); update();
}
</script>""",
}
