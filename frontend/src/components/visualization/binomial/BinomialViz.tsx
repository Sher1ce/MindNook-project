// Domain: 教. Every operation stays in this mounted instance.
import { useId, useState } from "react";
import type { BinomialVizV1 } from "../spec";
import { MathText } from "../../MathText";
import { buildBinomial, checkPrediction, choiceSamples, clampSelection } from "./model";

export type BinomialAction =
  | { action: "parameter_commit"; payload: BinomialVizV1["params"] }
  | { action: "selection_commit"; payload: { selected_k: number } }
  | { action: "reset"; payload: Record<string, never> };
const control = "min-h-11 rounded-control border border-control bg-ground px-3 py-2 text-sm text-text hover:bg-surface focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent disabled:opacity-50 disabled:cursor-not-allowed";
const numberText = (value: number) => Object.is(value, -0) ? "0" : Number(value.toPrecision(9)).toString();

export function BinomialViz({ spec, onAction }: { spec: BinomialVizV1; onAction?: (event: BinomialAction) => void }) {
  const [params, setParams] = useState(spec.params);
  const [selectedK, setSelectedK] = useState(0);
  const [playback, setPlayback] = useState<"idle" | "playing" | "paused">("idle");
  const [predicting, setPredicting] = useState(false);
  const [prediction, setPrediction] = useState(["", "", ""]);
  const [verdict, setVerdict] = useState<boolean | null>(null);
  const id = useId();
  const { n, a, b } = params;
  const model = buildBinomial(n, a, b);
  const selected = model.terms[selectedK];
  const targetK = Math.min(n, selectedK + 1);
  const samples = choiceSamples(n, selectedK);
  const hiddenNext = predicting && verdict === null;

  function clearPrediction() { setPredicting(false); setPrediction(["", "", ""]); setVerdict(null); }
  function change(key: "n" | "a" | "b", value: number) {
    const next = { ...params, [key]: value };
    setParams(next); setSelectedK(clampSelection(selectedK, next.n));
    setPlayback("idle"); clearPrediction();
  }
  function select(k: number) {
    setSelectedK(clampSelection(k, n)); clearPrediction();
    onAction?.({ action: "selection_commit", payload: { selected_k: clampSelection(k, n) } });
  }
  function reset() {
    setParams(spec.params); setSelectedK(0); setPlayback("idle"); clearPrediction();
    onAction?.({ action: "reset", payload: {} });
  }

  return <section aria-label="二项式定理交互" className="min-w-0 space-y-5 text-text">
    <div className="grid min-w-0 gap-5 lg:grid-cols-2">
      <div className="min-w-0 space-y-4">
        <h3 className="text-lg font-medium">二项式定理</h3>
        <p className="text-sm leading-6 text-muted">从 n 个括号中，每个选 a 或 b。选出 k 个 b 的方式数就是组合数。</p>
        <div className="flex flex-wrap gap-4">
          {(["n", "a", "b"] as const).map(key => <label key={key} htmlFor={`${id}-${key}`} className="min-w-0 flex-1 basis-20 text-sm">
            {key} = {params[key]}
            <input id={`${id}-${key}`} aria-label={`调整 ${key}`} type="range" min={key === "n" ? 0 : -3} max={key === "n" ? 12 : 3}
              step={key === "n" ? 1 : 0.25} value={params[key]}
              onChange={event => change(key, Number(event.target.value))}
              onPointerUp={() => onAction?.({ action: "parameter_commit", payload: params })}
              onKeyUp={event => { if (["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "Home", "End", "PageUp", "PageDown"].includes(event.key)) onAction?.({ action: "parameter_commit", payload: params }); }}
              className="block min-h-11 w-full accent-accent focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent" />
          </label>)}
        </div>
        <p className="break-words text-sm" data-viz-params>n={n}，a={a}，b={b}，selected_k={selectedK}</p>
        <div className="flex min-w-0 flex-wrap gap-x-2 gap-y-1 text-sm leading-7" aria-label="动态展开式">
          <MathText content={`$(a+b)^{${n}} =$`} />
          {model.terms.filter(term => !hiddenNext || term.k <= selectedK).map(term => <MathText key={term.k} content={`$${term.k ? "+" : ""}${term.coefficient}a^{${term.aPower}}b^{${term.bPower}}$`} />)}
          {hiddenNext && <MathText content="$+ \\cdots$" />}
        </div>
        <p className="text-sm">代入数值：展开和 = {numberText(model.sum)}；直接计算 = {numberText(model.direct)}</p>
        <div className="space-y-2 border-t border-line pt-4" aria-live="polite">
          <p className="text-sm font-medium">已选第 {selectedK + 1} 项（k={selectedK}）</p>
          <MathText className="block max-w-full overflow-x-auto" content={`$${selected.formula} = ${selected.coefficient}\\cdot(${a})^{${selected.aPower}}\\cdot(${b})^{${selected.bPower}} = ${numberText(selected.value)}$`} />
          <p className="text-sm leading-6">在 {n} 个位置中选 {selectedK} 个放 b，有 {selected.coefficient} 种选法；其余 {selected.aPower} 个位置放 a。组合数是非负计数，项值{selected.value < 0 ? "为负，负号来自代入数的幂" : selected.value === 0 ? "为零" : "为正"}。</p>
          {n === 0 && <p className="text-sm">n=0：没有括号，空乘积为 1。本多项式语境的零次幂取 1（包括代入零时），不用于讨论极限中的未定式。</p>}
        </div>
      </div>
      <div className="min-w-0 space-y-3">
        <h4 className="text-sm font-medium">帕斯卡三角形 · 第 {n} 行</h4>
        <svg viewBox={`0 0 600 ${(n + 1) * 32 + 8}`} role="img" aria-label={`帕斯卡三角形，当前第 ${n} 行，选中 k=${selectedK}`} className="block h-auto w-full text-text">
          {model.rows.map((row, i) => row.map((coefficient, k) => <g key={`${i}:${k}`}>
            {i === n && k === selectedK && <rect x={300 + (k - i / 2) * 44 - 21} y={i * 32 + 2} width="42" height="30" rx="4" fill="var(--active)" stroke="var(--accent)" strokeWidth="2" strokeDasharray="4 2" />}
            <text x={300 + (k - i / 2) * 44} y={i * 32 + 23} textAnchor="middle" fill="currentColor" fontSize="18" fontWeight={i === n ? 600 : 400}>{hiddenNext && i === n && k > selectedK ? "?" : coefficient}</text>
          </g>))}
        </svg>
        <p className="text-sm text-muted">点击当前行的系数，查看对应项：</p>
        <div className="flex flex-wrap gap-2" aria-label="选择组合数">
          {model.terms.map(term => <button key={term.k} type="button" aria-label={`选择 k=${term.k}，系数 ${hiddenNext && term.k > selectedK ? "待预测" : term.coefficient}`}
            aria-pressed={term.k === selectedK} disabled={hiddenNext && term.k > selectedK}
            onClick={() => select(term.k)} className={`${control} ${term.k === selectedK ? "border-dashed font-semibold underline decoration-2 underline-offset-4" : ""}`}>
            {hiddenNext && term.k > selectedK ? "?" : term.coefficient}
          </button>)}
        </div>
        <svg viewBox="0 0 360 28" role="img" aria-label={`a 的指数 ${selected.aPower}，b 的指数 ${selected.bPower}`} className="h-8 w-full">
          {Array.from({ length: n }, (_, i) => <g key={i}>
            <rect x={i * 28} y="1" width="25" height="25" fill="var(--surface)" stroke="var(--control-border)" strokeDasharray={i >= selected.aPower ? "3 2" : undefined} />
            <text x={i * 28 + 12} y="19" textAnchor="middle" fill="currentColor" fontSize="16">{i < selected.aPower ? "a" : "b"}</text>
          </g>)}
        </svg>
      </div>
    </div>
    <div className="flex flex-wrap gap-2" aria-label="逐项演示控制">
      <button className={control} onClick={() => select(selectedK - 1)} disabled={selectedK === 0 || hiddenNext}>上一项</button>
      {playback === "idle" && <button className={control} onClick={() => { select(0); setPlayback("playing"); }}>逐项播放</button>}
      {playback !== "idle" && <button className={control} onClick={() => setPlayback(playback === "paused" ? "playing" : "paused")}>{playback === "paused" ? "继续" : "暂停"}</button>}
      <button className={control} onClick={() => select(selectedK + 1)} disabled={selectedK === n || playback === "paused" || hiddenNext}>下一项</button>
      <button className={control} disabled={selectedK === n || predicting} onClick={() => { setPlayback("paused"); setPredicting(true); setVerdict(null); }}>预测下一项</button>
      <button className={control} onClick={reset}>重置</button>
    </div>
    <p className="text-sm text-muted">按“下一项”逐步播放；可随时暂停、继续。操作只保留在当前展开中。</p>
    {predicting && <form className="space-y-3 border-t border-line pt-4" onSubmit={event => { event.preventDefault(); setVerdict(checkPrediction(n, targetK, prediction)); }}>
      <p className="text-sm">先预测 k={targetK} 的组合数系数与两个幂次，再核对。</p>
      <div className="flex flex-wrap gap-3">
        {["组合数系数", "a 的幂次", "b 的幂次"].map((label, index) => <label key={label} className="min-w-0 flex-1 basis-24 text-sm">{label}
          <input aria-label={`预测${label}`} inputMode="numeric" required pattern="[0-9]+" value={prediction[index]} onChange={event => setPrediction(prediction.map((v, i) => i === index ? event.target.value : v))}
            className={`${control} mt-1 block w-full`} />
        </label>)}
      </div>
      <button type="submit" className={control}>核对并揭晓</button>
      {verdict !== null && <div role="status" className="space-y-2 text-sm">
        <p>{verdict ? "本地预测正确。" : "本地预测有误，比较系数和幂次后再试。"}系数为 {model.terms[targetK].coefficient}，a 的幂次为 {n - targetK}，b 的幂次为 {targetK}。</p>
        <button type="button" className={control} onClick={() => { select(targetK); setPlayback("playing"); }}>查看这一项并继续</button>
      </div>}
    </form>}
    <details className="min-w-0 text-sm">
      <summary className="min-h-11 cursor-pointer py-3 focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent">查看具体选择样本（最多 32 个）</summary>
      <p className="break-all leading-7">{samples.join("；")}</p>
      {selected.coefficient > samples.length && <p>仅展示 {samples.length} / {selected.coefficient} 种选法。</p>}
    </details>
  </section>;
}
