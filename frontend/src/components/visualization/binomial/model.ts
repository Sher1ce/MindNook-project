// Domain: 教. Pure local mathematics; no clock, network, DOM or assessment state.
import { isBinomialParams } from "../spec";
export function pascalRows(n: number): number[][] {
  if (!Number.isInteger(n) || n < 0 || n > 12) throw new RangeError("n must be an integer in [0,12]");
  const rows = [[1]];
  for (let i = 1; i <= n; i++) {
    const previous = rows[i - 1];
    rows.push(Array.from({ length: i + 1 }, (_, k) => (previous[k - 1] ?? 0) + (previous[k] ?? 0)));
  }
  return rows;
}
export function clampSelection(k: number, n: number): number { return Math.max(0, Math.min(n, k)); }
export function buildBinomial(n: number, a: number, b: number) {
  if (!isBinomialParams({ n, a, b })) throw new RangeError("Invalid binomial parameters");
  const rows = pascalRows(n);
  const terms = rows[n].map((coefficient, k) => ({
    k, coefficient, aPower: n - k, bPower: k,
    value: coefficient * a ** (n - k) * b ** k,
    formula: `\\binom{${n}}{${k}} a^{${n - k}} b^{${k}}`,
  }));
  return { rows, terms, sum: terms.reduce((sum, term) => sum + term.value, 0), direct: (a + b) ** n };
}
export function choiceSamples(n: number, k: number): string[] {
  const samples: string[] = [];
  function walk(position: number, left: number, text: string) {
    if (samples.length >= 32 || left < 0 || left > n - position) return;
    if (position === n) { if (left === 0) samples.push(text || "空选择（空乘积为 1）"); return; }
    walk(position + 1, left, text + "a");
    walk(position + 1, left - 1, text + "b");
  }
  walk(0, k, "");
  return samples;
}
export function checkPrediction(n: number, k: number, values: string[]): boolean {
  if (k < 0 || k > n || values.length !== 3 || values.some(v => !/^\d+$/.test(v.trim()))) return false;
  const [coefficient, aPower, bPower] = values.map(Number);
  return coefficient === pascalRows(n)[n][k] && aPower === n - k && bPower === k;
}
