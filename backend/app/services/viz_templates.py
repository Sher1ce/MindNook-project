"""Offline interactive-html examples for optional use by the tutor."""

from sqlalchemy.orm import Session

from ..schemas.ai_assistant import StrictArgs
from .ai_contract import ToolOutput

_GUIDANCE = "仅作视觉风格与结构参考，严禁限制创意，可自由改写或完全自创。使用原生 SVG/Canvas/CSS/JS，保持离线。"
_SKIN_CLASSES = {
    ".card": "纸面卡片容器",
    ".controls": "可换行控件区",
    ".btn": "基础按钮",
    ".btn-primary": "主按钮，与 .btn 一起使用",
    ".badge": "状态标签",
    ".stage": "演示绘图区",
}

_TEMPLATES = {
    "memory_stack": """<!-- title: 栈帧与地址 -->
<section class="card">
  <div class="controls">
    <button class="btn btn-primary">压栈</button>
    <button class="btn">出栈</button>
    <output class="badge" aria-live="polite"></output>
  </div>
  <div class="stage">
    <svg viewBox="0 0 280 168" width="100%" role="img" aria-label="栈由高地址向低地址增长">
      <text x="8" y="28" fill="currentColor">高地址</text>
      <text x="8" y="148" fill="currentColor">低地址</text>
      <g></g>
    </svg>
  </div>
</section>
<script>
{
  const card = document.currentScript.previousElementSibling;
  const [push, pop] = card.querySelectorAll('button');
  const rows = card.querySelector('g');
  let depth = 0;
  function render() {
    rows.innerHTML = Array.from({length: 4}, (_, index) => {
      const address = (0x1000 - index * 16).toString(16).toUpperCase();
      const y = 10 + index * 40;
      const filled = index < depth;
      return `<rect x="72" y="${y}" width="190" height="32" rx="6"
        fill="${filled ? 'var(--accent-soft, honeydew)' : 'transparent'}" stroke="var(--line, silver)"/>
        <text x="84" y="${y + 21}" fill="currentColor">0x${address} · ${filled ? '帧 ' + (index + 1) : '空'}</text>`;
    }).join('');
    card.querySelector('output').textContent = depth ? '栈顶：帧 ' + depth : '栈为空';
    push.disabled = depth === 4;
    pop.disabled = depth === 0;
  }
  push.onclick = () => { depth++; render(); };
  pop.onclick = () => { depth--; render(); };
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
    <label>多项式阶数 <input type="range" min="0" max="8" value="1"></label>
    <output class="badge" aria-live="polite"></output>
  </div>
  <div class="stage">
    <canvas width="320" height="180" style="width:100%;max-width:320px;height:auto"
      aria-label="指数函数与泰勒多项式在负二到二之间的曲线"></canvas>
    <div>虚线 eˣ · 实线 Pₙ(x) · 展开点 x = 0</div>
  </div>
</section>
<script>
{
  const card = document.currentScript.previousElementSibling;
  const slider = card.querySelector('input');
  const ctx = card.querySelector('canvas').getContext('2d');
  const css = getComputedStyle(card);
  function series(x, degree) {
    let sum = 1, term = 1;
    for (let k = 1; k <= degree; k++) {
      term *= x / k;
      sum += term;
    }
    return sum;
  }
  function plot(fn, color, dash) {
    ctx.strokeStyle = color;
    ctx.setLineDash(dash);
    ctx.beginPath();
    for (let px = 20; px <= 300; px++) {
      const py = 145 - 17 * fn((px - 160) / 70);
      if (px === 20) ctx.moveTo(px, py);
      else ctx.lineTo(px, py);
    }
    ctx.stroke();
  }
  function render() {
    const degree = Number(slider.value);
    card.querySelector('output').textContent = 'n = ' + degree;
    ctx.clearRect(0, 0, 320, 180);
    ctx.setLineDash([]);
    ctx.strokeStyle = ctx.fillStyle = css.color;
    ctx.beginPath();
    ctx.moveTo(15, 145); ctx.lineTo(306, 145);
    ctx.moveTo(160, 10); ctx.lineTo(160, 165);
    ctx.stroke();
    ctx.fillText('x', 308, 145); ctx.fillText('y', 165, 12);
    ctx.fillText('−2', 16, 160); ctx.fillText('2', 296, 160);
    plot(Math.exp, css.getPropertyValue('--muted').trim() || 'dimgray', [4, 4]);
    plot(x => series(x, degree), css.getPropertyValue('--accent').trim() || 'seagreen', []);
  }
  slider.oninput = render;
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
