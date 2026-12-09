import { useMemo, useState } from "react";
import { motion, useReducedMotion } from "motion/react";
import type { MatrixAttentionScene } from "./types";

function dot(a: number[], b: number[]): number {
  const len = Math.min(a.length, b.length);
  let sum = 0;
  for (let i = 0; i < len; i++) sum += a[i] * b[i];
  return sum;
}

function softmax(scores: number[]): number[] {
  const max = Math.max(...scores);
  const exps = scores.map((s) => Math.exp(s - max));
  const total = exps.reduce((acc, v) => acc + v, 0) || 1;
  return exps.map((v) => v / total);
}

export function MatrixAttentionViz({ scene }: { scene: MatrixAttentionScene }) {
  const reduceMotion = useReducedMotion();
  const q = useMemo(() => scene.q ?? [], [scene.q]);
  const k = useMemo(() => scene.k ?? [], [scene.k]);
  const v = useMemo(() => scene.v ?? [], [scene.v]);
  const [queryIdx, setQueryIdx] = useState(0);
  const [dk, setDk] = useState(() => Math.max(1, Math.min(16, Math.round(scene.dk ?? q[0]?.length ?? 4))));
  const [temp, setTemp] = useState(1);

  const safeQueryIdx = Math.min(queryIdx, Math.max(0, scene.tokens.length - 1));

  const { scores, weights, weightedV } = useMemo(() => {
    const scale = Math.sqrt(Math.max(1, dk)) * Math.max(0.2, temp);
    const rawScores = q.map((qVec) => k.map((kVec) => dot(qVec, kVec) / scale));
    const softWeights = rawScores.map((row) => softmax(row));
    const activeW = softWeights[safeQueryIdx] ?? [];
    const vDim = v[0]?.length ?? 0;
    const outV = Array.from({ length: vDim }, (_, d) =>
      activeW.reduce((acc, w, j) => acc + w * (v[j]?.[d] ?? 0), 0),
    );
    return { scores: rawScores, weights: softWeights, weightedV: outV };
  }, [q, k, v, dk, temp, safeQueryIdx]);

  const activeWeights = weights[safeQueryIdx] ?? [];
  const activeScores = scores[safeQueryIdx] ?? [];

  return (
    <div className="space-y-3.5 text-text">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h4 className="text-[15px] font-semibold leading-snug text-text">{scene.title}</h4>
          {scene.subtitle && <p className="mt-0.5 text-[12px] text-muted">{scene.subtitle}</p>}
        </div>
        <div className="flex flex-wrap items-center gap-3 text-[12px] text-muted">
          <label className="flex items-center gap-1.5">
            <span>d_k: <strong className="font-mono text-text tabular-nums">{dk}</strong></span>
            <input
              type="range" min={1} max={16} step={1} value={dk}
              onChange={(e) => setDk(Number(e.target.value))}
              className="h-1.5 w-20 cursor-pointer accent-[var(--accent)]"
            />
          </label>
          <label className="flex items-center gap-1.5">
            <span>τ: <strong className="font-mono text-text tabular-nums">{temp.toFixed(1)}</strong></span>
            <input
              type="range" min={0.3} max={2.5} step={0.1} value={temp}
              onChange={(e) => setTemp(Number(e.target.value))}
              className="h-1.5 w-20 cursor-pointer accent-[var(--accent)]"
            />
          </label>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-1.5">
        <span className="mr-1 text-[12px] font-medium text-muted">Query:</span>
        {scene.tokens.map((tok, i) => {
          const active = i === safeQueryIdx;
          return (
            <button
              key={`${tok}-${i}`}
              type="button"
              onClick={() => setQueryIdx(i)}
              className={`rounded-full border px-2.5 py-0.5 text-[12px] font-medium transition-colors ${
                active
                  ? "border-accent bg-accent text-accent-ink"
                  : "border-line bg-surface text-text hover:border-accent/60"
              }`}
            >
              {tok}
            </button>
          );
        })}
      </div>

      <div className="overflow-x-auto rounded-lg border border-line bg-surface/50 p-2.5">
        <table className="w-full border-separate border-spacing-1 text-center text-[11px]">
          <thead>
            <tr>
              <th className="px-1.5 py-1 text-left font-medium text-muted">Q \ K</th>
              {scene.tokens.map((tok, j) => (
                <th key={`k-${j}`} className="px-1.5 py-1 font-medium text-muted">{tok}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {scene.tokens.map((qTok, i) => {
              const isRowActive = i === safeQueryIdx;
              return (
                <tr key={`q-${i}`} onClick={() => setQueryIdx(i)} className="cursor-pointer">
                  <td className={`rounded px-2 py-1 text-left font-medium transition-colors ${
                    isRowActive ? "bg-accent/15 text-accent" : "text-muted hover:text-text"
                  }`}>
                    {qTok}
                  </td>
                  {scene.tokens.map((_, j) => {
                    const w = weights[i]?.[j] ?? 0;
                    const pct = Math.round(w * 82);
                    const highContrast = w >= 0.62;
                    return (
                      <td
                        key={`c-${i}-${j}`}
                        title={`α(${qTok}, ${scene.tokens[j]}) = ${(w * 100).toFixed(1)}%`}
                        style={{
                          backgroundColor: `color-mix(in srgb, var(--accent) ${pct}%, var(--surface))`,
                          color: highContrast ? "var(--accent-ink)" : "var(--text)",
                        }}
                        className={`rounded px-1.5 py-1 font-mono tabular-nums transition-colors ${
                          isRowActive ? "ring-1 ring-accent/45" : "opacity-85"
                        }`}
                      >
                        {(w * 100).toFixed(0)}%
                      </td>
                    );
                  })}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      <div className="grid gap-2.5 sm:grid-cols-2">
        <div className="rounded-lg border border-line bg-surface/60 p-2.5">
          <div className="mb-1.5 text-[11px] font-medium text-muted">
            Q·Kᵀ / √{dk} → Softmax ({scene.tokens[safeQueryIdx]})
          </div>
          <div className="space-y-1">
            {scene.tokens.map((tok, j) => {
              const w = activeWeights[j] ?? 0;
              const s = activeScores[j] ?? 0;
              return (
                <div key={`bar-${j}`} className="flex items-center gap-2 text-[11px]">
                  <span className="w-14 truncate text-right text-muted">{tok}</span>
                  <div className="h-2 flex-1 overflow-hidden rounded-full bg-ground">
                    <motion.div
                      className="h-full rounded-full bg-accent"
                      initial={false}
                      animate={{ width: `${Math.round(w * 100)}%` }}
                      transition={reduceMotion ? { duration: 0 } : { duration: 0.22 }}
                    />
                  </div>
                  <span className="w-20 text-right font-mono text-[10px] text-muted tabular-nums">
                    {s.toFixed(2)} · {(w * 100).toFixed(1)}%
                  </span>
                </div>
              );
            })}
          </div>
        </div>

        <div className="rounded-lg border border-line bg-surface/60 p-2.5">
          <div className="mb-1.5 text-[11px] font-medium text-muted">
            加权输出向量 ∑ α·V ({scene.tokens[safeQueryIdx]})
          </div>
          <div className="flex flex-wrap gap-1.5">
            {weightedV.map((val, d) => (
              <div key={`v-${d}`} className="rounded border border-line bg-ground px-2 py-1 font-mono text-[11px] tabular-nums">
                <span className="text-muted">v{d}: </span>
                <span className="font-medium text-text">{val.toFixed(3)}</span>
              </div>
            ))}
          </div>
          {scene.explanation && (
            <p className="mt-2 text-[12px] leading-relaxed text-muted">{scene.explanation}</p>
          )}
        </div>
      </div>
    </div>
  );
}
