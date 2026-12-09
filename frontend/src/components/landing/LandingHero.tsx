import { useState, type KeyboardEvent } from "react";
import { ArrowRight, BookOpen, Check, Download, FileText, Grid2X2, PanelTop, Search, Sparkles, Terminal } from "lucide-react";

const views = [
  { id: "tutor", label: "AI 精讲与 ReAct 轨迹", Icon: Sparkles },
  { id: "mastery", label: "知识掌握热力图", Icon: Grid2X2 },
  { id: "paper", label: "论文四阶段导读", Icon: FileText },
] as const;

type View = (typeof views)[number]["id"];

const mastery = [
  { name: "连续性", scores: [5, 4, 5, 4, 3, 5, 5, 4] },
  { name: "导数与微分", scores: [2, 3, 1, 4, 4, 5, 3, 4] },
  { name: "中值定理", scores: [1, 0, 2, 1, 3, 2, 4, 3] },
  { name: "定积分", scores: [0, 0, 1, 2, 0, 1, 2, 1] },
];

function TutorPreview() {
  return (
    <>
      <div className="landing-workbench-content">
        <div className="landing-preview-label"><BookOpen size={15} /> 高等数学 / 第一章</div>
        <h2>函数极限为什么存在？</h2>
        <p>从图像观察函数趋近的方向，再用教材里的判定条件检验你的推导。</p>
        <div className="landing-preview-well">
          <span className="landing-mock-tag">[P.42]</span> 高等数学 · 单侧极限
          <p>思考：左右两侧的函数值分别趋近哪里？</p>
        </div>
      </div>
      <aside className="landing-preview-aside" aria-label="工具轨迹">
        <div className="landing-preview-label"><Terminal size={15} /> 工具轨迹</div>
        <ol className="landing-preview-trace">
          <li><Check />检索教材片段</li>
          <li><Check />定位原文页码</li>
          <li><Check />准备独立检查点</li>
        </ol>
      </aside>
    </>
  );
}

function MasteryPreview() {
  return (
    <>
      <div className="landing-workbench-content">
        <div className="landing-preview-label"><Grid2X2 size={15} /> 智慧库 / 知识地图</div>
        <h2>复习之前，先看证据。</h2>
        <table className="landing-mastery-table" aria-label="最近八次练习的掌握度示例">
          <tbody>
            {mastery.map(({ name, scores }) => (
              <tr key={name}>
                <th scope="row">{name}</th>
                {scores.map((level, index) => (
                  <td key={index} aria-label={`掌握度第 ${level + 1} 档`}><span data-level={level} aria-hidden="true" /></td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <aside className="landing-preview-aside" aria-label="复习建议">
        <div className="landing-preview-label"><Search size={15} /> 建议复习</div>
        <strong>中值定理</strong>
        <p>先复述定理的适用条件，再做一次独立复测。</p>
      </aside>
    </>
  );
}

function PaperPreview() {
  return (
    <>
      <div className="landing-workbench-content">
        <div className="landing-preview-label"><FileText size={15} /> 论文研习 / 四阶段导读</div>
        <h2>Attention Is All You Need</h2>
        <p>提取问题、拆解方法、核对实验，再评估作者的结论与局限。</p>
        <ol className="landing-paper-steps">
          {["背景与问题", "方法与结构", "实验与结果", "结论与局限"].map((step, index) => (
            <li key={step}><span>{String(index + 1).padStart(2, "0")}</span>{step}</li>
          ))}
        </ol>
      </div>
      <aside className="landing-preview-aside" aria-label="当前阅读阶段">
        <div className="landing-preview-label"><BookOpen size={15} /> 当前阶段</div>
        <strong>方法与结构</strong>
        <p>对照原文中的结构图，辨认注意力层如何传递信息。</p>
      </aside>
    </>
  );
}

const previews = { tutor: TutorPreview, mastery: MasteryPreview, paper: PaperPreview };

export function LandingHero({ onStart, downloadUrl }: { onStart: () => void; downloadUrl: string }) {
  const [view, setView] = useState<View>("tutor");
  const Preview = previews[view];

  function moveTab(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    const last = views.length - 1;
    const target = {
      ArrowLeft: (index + last) % views.length,
      ArrowRight: (index + 1) % views.length,
      Home: 0,
      End: last,
    }[event.key];
    if (target === undefined) return;
    event.preventDefault();
    setView(views[target].id);
    event.currentTarget.parentElement?.querySelectorAll("button")[target]?.focus();
  }

  return (
    <section className="landing-hero" aria-labelledby="landing-headline">
      <div className="landing-wrap">
        <div className="landing-hero-copy landing-reveal">
          <p className="landing-eyebrow">MindNook v3.0 · 华为 ICT 大赛参赛作品 · AI 智慧学习工作台</p>
          <h1 id="landing-headline" className="font-display">把零散资料，<br />沉淀成真正掌握的知识</h1>
          <p className="landing-lead">从课件和论文出发，让 AI 带你回到原文、自己推导，再用复测记录真正学会的部分。</p>
          <div className="landing-actions">
            <button type="button" className="landing-button landing-button-primary" onClick={onStart}>
              登录 / 邀请码加入 <ArrowRight size={18} aria-hidden="true" />
            </button>
            <a href={downloadUrl} download className="landing-button landing-button-secondary">
              <Download size={17} aria-hidden="true" /> 下载 Windows 桌面端
            </a>
          </div>
        </div>
        <div className="landing-stage landing-reveal">
          <div className="landing-console landing-workbench" data-ui="">
            <div className="landing-console-bar">
              <span><PanelTop size={16} aria-hidden="true" /> MindNook 工作台</span>
              <span className="landing-console-caption">交互演示 · 示例数据</span>
            </div>
            <div role="tablist" aria-label="工作台交互演示" className="landing-preview-tabs">
              {views.map(({ id, label, Icon }, index) => (
                <button
                  key={id}
                  type="button"
                  id={`landing-tab-${id}`}
                  role="tab"
                  aria-selected={view === id}
                  aria-controls={`landing-preview-${id}`}
                  tabIndex={view === id ? 0 : -1}
                  onClick={() => setView(id)}
                  onKeyDown={(event) => moveTab(event, index)}
                >
                  <Icon size={16} aria-hidden="true" /> {label}
                </button>
              ))}
            </div>
            {views.map(({ id }) => (
              <div
                key={id}
                id={`landing-preview-${id}`}
                role="tabpanel"
                aria-labelledby={`landing-tab-${id}`}
                hidden={view !== id}
                tabIndex={0}
                className="landing-workbench-panel"
              >
                {view === id && <Preview />}
              </div>
            ))}
          </div>
        </div>
      </div>
    </section>
  );
}
