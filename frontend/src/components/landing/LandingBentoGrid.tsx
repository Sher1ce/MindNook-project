import { ArrowRight, Check, CircleHelp, FileText, KeyRound, LockKeyhole, Network, ShieldCheck } from "lucide-react";

const metrics = [
  { value: "28", label: "项内置工具" },
  { value: "6", label: "维掌握度" },
  { value: "100%", label: "原文页码溯源" },
  { value: "Python", label: "沙盒验算" },
];

const activity = [
  0, 1, 0, 3, 2, 0, 1, 2, 3, 0, 1, 2, 1, 1,
  1, 0, 2, 0, 1, 2, 3, 3, 1, 2, 0, 2, 3, 2,
  2, 1, 2, 3, 1, 3, 0, 2, 0, 1, 3, 1, 3, 0,
];

export function LandingBentoGrid() {
  return (
    <section className="landing-wrap landing-section" id="capabilities" aria-labelledby="landing-capabilities-heading">
      <dl className="landing-metrics">
        {metrics.map(({ value, label }) => (
          <div key={label}>
            <dt>{label}</dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
      <header className="landing-section-heading">
        <p className="landing-kicker">核心能力</p>
        <h2 id="landing-capabilities-heading">沿着证据，把问题学懂。</h2>
        <p>翻回原文、完成推导、独立复做。每条掌握记录都能回到一次真实练习。</p>
      </header>
      <div className="landing-bento">
        <article className="landing-feature landing-feature-wide">
          <div>
            <h3>每一步工具调用都可见</h3>
            <p>在同一条轨迹里查看检索、验算与执行结果。</p>
          </div>
          <div className="landing-mini-ui">
            <div className="landing-mini-label"><Network size={16} aria-hidden="true" /> ReAct 工具轨迹</div>
            <ol className="landing-mini-trace">
              <li><Check /> 混合检索 <span>3 个片段</span></li>
              <li><Check /> 原文定位 <span>第 42 页</span></li>
              <li><Check /> Python 验算 <span>已返回</span></li>
            </ol>
          </div>
        </article>
        <article className="landing-feature">
          <div>
            <h3>引用可以翻回原文</h3>
            <p>讲解保留所在文档与页码，方便逐条核对。</p>
          </div>
          <figure className="landing-mini-ui landing-citation">
            <figcaption className="landing-mini-label"><FileText size={16} aria-hidden="true" /> 高等数学 · 第一章</figcaption>
            <blockquote>“单侧极限”原文片段</blockquote>
            <span className="landing-mini-tag">[P.42]</span>
          </figure>
        </article>
        <article className="landing-feature">
          <div>
            <h3>把关键一步留给自己</h3>
            <p>苏格拉底式检查点先追问思路，由你决定何时揭晓答案。</p>
          </div>
          <div className="landing-mini-ui">
            <div className="landing-mini-label"><CircleHelp size={16} aria-hidden="true" /> 独立检查点</div>
            <p className="landing-mini-question">你能先写出左右极限的判定条件吗？</p>
            <span className="landing-mini-tag"><LockKeyhole size={14} aria-hidden="true" /> 答案尚未揭晓</span>
          </div>
        </article>
        <article className="landing-feature landing-feature-wide">
          <div>
            <h3>错题订正后，还要再做对一次</h3>
            <p>记录订正和跨时复做，独立完成的结果才进入掌握证据。</p>
          </div>
          <div className="landing-mini-ui">
            <div className="landing-mini-label">错题复做路径</div>
            <ol className="landing-mistake-loop">
              <li data-state="pending">待验证</li>
              <li data-state="corrected"><ArrowRight aria-hidden="true" />已订正</li>
              <li data-state="passed"><ArrowRight aria-hidden="true" />已复做对</li>
            </ol>
          </div>
        </article>
        <article className="landing-feature">
          <div>
            <h3>自带模型密钥，按账号隔离</h3>
            <p>BYOK 支持为自己的学习空间配置模型密钥，并加密存储。</p>
          </div>
          <div className="landing-mini-ui">
            <div className="landing-mini-label"><KeyRound size={16} aria-hidden="true" /> 模型密钥</div>
            <p className="landing-mini-key" aria-label="已隐藏的模型密钥">•••• •••• ••••</p>
            <span className="landing-mini-tag"><ShieldCheck size={15} aria-hidden="true" /> 加密隔离</span>
          </div>
        </article>
        <article className="landing-feature landing-feature-wide">
          <div>
            <h3>看见每天走过的进度</h3>
            <p>每天的学习活动汇成打卡热力图，并可生成一张学习海报。</p>
          </div>
          <figure className="landing-mini-ui landing-activity">
            <figcaption className="landing-mini-label">每日学习热力图 · 示例</figcaption>
            <div className="landing-activity-grid" aria-hidden="true">
              {activity.map((level, index) => <span key={index} data-level={level} />)}
            </div>
            <div className="landing-activity-legend" aria-hidden="true">活动较少 <span /> 活动较多</div>
          </figure>
        </article>
      </div>
    </section>
  );
}
