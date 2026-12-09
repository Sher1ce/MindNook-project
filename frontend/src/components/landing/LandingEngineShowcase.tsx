import { useState } from "react";
import { ArrowRight, Check, Cpu, Database, Layers, Search, Terminal } from "lucide-react";

const steps = [
  {
    title: "混合检索",
    description: "同时匹配关键词与语义，回到相关的教材片段。",
    Icon: Search,
    tool: "material.search",
    query: "高数 · 单侧极限",
    rows: [
      ["检索策略", "关键词 + 语义"],
      ["召回结果", "高等数学 · 第 42 页"],
      ["来源定位", "第 1 章 · 单侧极限"],
    ],
    outcome: "原文片段已关联，可回看出处。",
  },
  {
    title: "工具编排",
    description: "依据当前问题选择工具，逐条展示执行结果。",
    Icon: Layers,
    tool: "agent.dispatch",
    query: "整理判定条件",
    rows: [
      ["候选工具", "教材检索 / Python 验算"],
      ["输入依据", "已定位的教材片段"],
      ["执行轨迹", "读取片段 → 组织检查点"],
    ],
    outcome: "检查点已准备，等待独立作答。",
  },
  {
    title: "沙盒验算",
    description: "在隔离环境中检查计算，把数值结果放回题意中理解。",
    Icon: Cpu,
    tool: "python.sandbox",
    query: "验证数值趋势",
    rows: [
      ["计算环境", "受限 Python 沙盒"],
      ["检查方式", "代入邻近点，比较两侧趋势"],
      ["结果用途", "辅助验算，供学习者核对"],
    ],
    outcome: "验算结果已返回。",
  },
  {
    title: "智慧记忆",
    description: "把易混概念和待复测问题整理成可确认的复习草稿。",
    Icon: Database,
    tool: "memory.draft",
    query: "安排一次独立复测",
    rows: [
      ["草稿主题", "单侧极限的判定条件"],
      ["复习动作", "先复述条件，再独立复做"],
      ["当前状态", "等待学习者确认"],
    ],
    outcome: "草稿已生成，掌握度等待独立作答证据。",
  },
];

export function LandingEngineShowcase() {
  const [active, setActive] = useState(0);
  const step = steps[active];

  return (
    <section className="landing-engine-band" id="react-engine" aria-labelledby="landing-engine-heading">
      <div className="landing-wrap landing-section">
        <header className="landing-section-heading">
          <p className="landing-kicker">ReAct 引擎</p>
          <h2 id="landing-engine-heading">从找资料到验算，<br className="landing-desktop-break" />每一步都有迹可循。</h2>
          <p>查看 AI 选了哪些学习工具、引用了哪页资料，以及产出了什么可供你核对的结果。</p>
        </header>
        <div className="landing-engine-grid">
          <ol className="landing-engine-steps" aria-label="ReAct 执行步骤">
            {steps.map(({ title, description, Icon }, index) => (
              <li key={title}>
                <button
                  type="button"
                  aria-pressed={active === index}
                  aria-controls="landing-engine-trace"
                  onClick={() => setActive(index)}
                >
                  <span className="landing-step-number">{String(index + 1).padStart(2, "0")}</span>
                  <span className="landing-step-copy"><strong>{title}</strong><span>{description}</span></span>
                  <Icon size={19} aria-hidden="true" />
                </button>
              </li>
            ))}
          </ol>
          <div id="landing-engine-trace" className="landing-console landing-telemetry" aria-live="polite" data-ui="">
            <div className="landing-console-bar">
              <span><Terminal size={16} aria-hidden="true" /> 执行轨迹</span>
              <span className="landing-console-caption">示例 · 步骤 {String(active + 1).padStart(2, "0")} / 04</span>
            </div>
            <div className="landing-telemetry-content">
              <div className="landing-telemetry-title">
                <span className="landing-mock-tag"><step.Icon size={15} aria-hidden="true" /> {step.title}</span>
                <code>{step.tool}</code>
              </div>
              <p className="landing-telemetry-query"><ArrowRight size={16} aria-hidden="true" /> {step.query}</p>
              <dl>
                {step.rows.map(([label, result]) => (
                  <div key={label}><dt>{label}</dt><dd>{result}</dd></div>
                ))}
              </dl>
              <p className="landing-telemetry-result"><Check size={16} aria-hidden="true" /> {step.outcome}</p>
            </div>
          </div>
        </div>
        <p className="landing-engine-compat"><Cpu size={16} aria-hidden="true" /> 兼容 OpenAI 协议 · 支持华为云昇腾 ModelArts 接入</p>
      </div>
    </section>
  );
}
