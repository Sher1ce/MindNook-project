import { useMemo, useState } from "react";
import type { FunctionPlotScene } from "./types";

type Token = { type: "num"; val: number } | { type: "id"; val: string } | { type: "op"; val: string };

function tokenize(expr: string): Token[] {
  const out: Token[] = [];
  let i = 0;
  while (i < expr.length) {
    const ch = expr[i];
    if (/\s/.test(ch)) { i++; continue; }
    if (/[0-9.]/.test(ch)) {
      let num = "";
      while (i < expr.length && /[0-9.]/.test(expr[i])) num += expr[i++];
      out.push({ type: "num", val: Number(num) });
      continue;
    }
    if (/[a-zA-Z_]/.test(ch)) {
      let id = "";
      while (i < expr.length && /[a-zA-Z0-9_]/.test(expr[i])) id += expr[i++];
      out.push({ type: "id", val: id });
      continue;
    }
    if ("+-*/^(),".includes(ch)) {
      out.push({ type: "op", val: ch });
      i++;
      continue;
    }
    i++;
  }
  return out;
}

const FNS: Record<string, (...args: number[]) => number> = {
  sin: Math.sin, cos: Math.cos, tan: Math.tan, exp: Math.exp,
  log: Math.log, sqrt: Math.sqrt, abs: Math.abs, pow: Math.pow,
};

function compileExpr(expr: string): (vars: Record<string, number>) => number {
  const tokens = tokenize(expr);
  return (vars) => {
    let pos = 0;
    const peek = () => tokens[pos];
    const eat = () => tokens[pos++];

    function parseExpr(): number {
      let left = parseTerm();
      while (peek()?.type === "op" && (peek()?.val === "+" || peek()?.val === "-")) {
        const op = eat().val;
        const right = parseTerm();
        left = op === "+" ? left + right : left - right;
      }
      return left;
    }

    function parseTerm(): number {
      let left = parseUnary();
      while (peek()?.type === "op" && (peek()?.val === "*" || peek()?.val === "/")) {
        const op = eat().val;
        const right = parseUnary();
        left = op === "*" ? left * right : left / right;
      }
      return left;
    }

    function parseUnary(): number {
      if (peek()?.type === "op" && (peek()?.val === "+" || peek()?.val === "-")) {
        const op = eat().val;
        const val = parseUnary();
        return op === "-" ? -val : val;
      }
      return parsePower();
    }

    function parsePower(): number {
      const base = parsePrimary();
      if (peek()?.type === "op" && peek()?.val === "^") {
        eat();
        return Math.pow(base, parseUnary());
      }
      return base;
    }

    function parsePrimary(): number {
      const tok = peek();
      if (!tok) return NaN;
      if (tok.type === "num") { eat(); return tok.val; }
      if (tok.type === "op" && tok.val === "(") {
        eat();
        const v = parseExpr();
        if (peek()?.type === "op" && peek()?.val === ")") eat();
        return v;
      }
      if (tok.type === "id") {
        eat();
        const name = tok.val;
        if (peek()?.type === "op" && peek()?.val === "(") {
          eat();
          const args: number[] = [];
          if (!(peek()?.type === "op" && peek()?.val === ")")) {
            args.push(parseExpr());
            while (peek()?.type === "op" && peek()?.val === ",") {
              eat();
              args.push(parseExpr());
            }
          }
          if (peek()?.type === "op" && peek()?.val === ")") eat();
          const fn = FNS[name.toLowerCase()];
          return fn ? fn(...args) : NaN;
        }
        if (name in vars) return vars[name];
        const lower = name.toLowerCase();
        if (lower === "pi") return Math.PI;
        if (lower === "e") return Math.E;
        return NaN;
      }
      eat();
      return NaN;
    }

    return parseExpr();
  };
}

const STROKE_MAP = {
  accent: "var(--accent)",
  secondary: "var(--subject-blue, var(--accent))",
  muted: "var(--muted)",
} as const;

export function FunctionPlotViz({ scene }: { scene: FunctionPlotScene }) {
  const [paramValues, setParamValues] = useState<Record<string, number>>(() => {
    const init: Record<string, number> = {};
    for (const p of scene.params ?? []) init[p.name] = p.default;
    return init;
  });

  const [xMin, xMax] = scene.xRange ?? [-5, 5];
  const W = 600;
  const H = 260;
  const pad = { l: 44, r: 16, t: 14, b: 26 };
  const plotW = W - pad.l - pad.r;
  const plotH = H - pad.t - pad.b;

  const { paths, yMin, yMax } = useMemo(() => {
    const samples = 180;
    const compiled = scene.curves.map((c) => ({ curve: c, fn: compileExpr(c.expr) }));
    const series = compiled.map(({ curve, fn }) => {
      const pts: Array<{ x: number; y: number } | null> = [];
      for (let i = 0; i <= samples; i++) {
        const x = xMin + ((xMax - xMin) * i) / samples;
        const y = fn({ ...paramValues, x });
        pts.push(Number.isFinite(y) && Math.abs(y) < 1e4 ? { x, y } : null);
      }
      return { curve, pts };
    });

    let lo = scene.yRange?.[0] ?? Infinity;
    let hi = scene.yRange?.[1] ?? -Infinity;
    if (!scene.yRange) {
      for (const s of series) {
        for (const p of s.pts) {
          if (!p) continue;
          if (p.y < lo) lo = p.y;
          if (p.y > hi) hi = p.y;
        }
      }
      if (!Number.isFinite(lo) || !Number.isFinite(hi)) { lo = -5; hi = 5; }
      else if (Math.abs(hi - lo) < 1e-6) { lo -= 1; hi += 1; }
      else { const margin = (hi - lo) * 0.1; lo -= margin; hi += margin; }
    }

    const toX = (x: number) => pad.l + ((x - xMin) / (xMax - xMin)) * plotW;
    const toY = (y: number) => pad.t + (1 - (y - lo) / (hi - lo)) * plotH;

    const svgPaths = series.map(({ curve, pts }) => {
      let d = "";
      let penDown = false;
      for (const p of pts) {
        if (!p || p.y < lo - (hi - lo) || p.y > hi + (hi - lo)) {
          penDown = false;
          continue;
        }
        const sx = toX(p.x).toFixed(1);
        const sy = toY(p.y).toFixed(1);
        d += `${penDown ? "L" : "M"}${sx},${sy}`;
        penDown = true;
      }
      return { curve, d };
    });

    return { paths: svgPaths, yMin: lo, yMax: hi };
  }, [scene.curves, scene.yRange, xMin, xMax, paramValues, plotW, plotH, pad.l, pad.t]);

  const zeroX = xMin < 0 && xMax > 0 ? pad.l + ((0 - xMin) / (xMax - xMin)) * plotW : null;
  const zeroY = yMin < 0 && yMax > 0 ? pad.t + (1 - (0 - yMin) / (yMax - yMin)) * plotH : null;

  return (
    <div className="space-y-3 text-text">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h4 className="text-[15px] font-semibold leading-snug text-text">{scene.title}</h4>
          {scene.subtitle && <p className="mt-0.5 text-[12px] text-muted">{scene.subtitle}</p>}
        </div>
        <div className="flex flex-wrap items-center gap-3 text-[11px]">
          {scene.curves.map((c, idx) => (
            <span key={`leg-${idx}`} className="inline-flex items-center gap-1.5 text-muted">
              <span className="h-2 w-2 rounded-full" style={{ backgroundColor: STROKE_MAP[c.color ?? "accent"] }} />
              <span className="font-medium text-text">{c.label}</span>
            </span>
          ))}
        </div>
      </div>

      {scene.params && scene.params.length > 0 && (
        <div className="flex flex-wrap gap-x-4 gap-y-2 rounded-lg border border-line bg-surface/60 px-3 py-2 text-[12px]">
          {scene.params.map((p) => {
            const val = paramValues[p.name] ?? p.default;
            return (
              <label key={p.name} className="flex items-center gap-2 text-muted">
                <span>{p.label}: <strong className="font-mono text-text tabular-nums">{val}</strong></span>
                <input
                  type="range" min={p.min} max={p.max} step={p.step} value={val}
                  onChange={(e) => setParamValues((prev) => ({ ...prev, [p.name]: Number(e.target.value) }))}
                  className="h-1.5 w-24 cursor-pointer accent-[var(--accent)]"
                />
              </label>
            );
          })}
        </div>
      )}

      <div className="overflow-hidden rounded-lg border border-line bg-surface/40 p-2">
        <svg viewBox={`0 0 ${W} ${H}`} className="block h-auto w-full select-none" role="img" aria-label={scene.title}>
          {[0, 0.25, 0.5, 0.75, 1].map((t) => {
            const y = pad.t + t * plotH;
            const x = pad.l + t * plotW;
            const yVal = yMax - t * (yMax - yMin);
            const xVal = xMin + t * (xMax - xMin);
            return (
              <g key={`grid-${t}`}>
                <line x1={pad.l} y1={y} x2={W - pad.r} y2={y} stroke="var(--border, var(--line))" strokeWidth="1" strokeDasharray="3 3" />
                <line x1={x} y1={pad.t} x2={x} y2={H - pad.b} stroke="var(--border, var(--line))" strokeWidth="1" strokeDasharray="3 3" />
                <text x={pad.l - 6} y={y + 3} textAnchor="end" fill="var(--muted)" fontSize="10" fontFamily="monospace">
                  {yVal.toFixed(1)}
                </text>
                <text x={x} y={H - 8} textAnchor="middle" fill="var(--muted)" fontSize="10" fontFamily="monospace">
                  {xVal.toFixed(1)}
                </text>
              </g>
            );
          })}
          {zeroX !== null && <line x1={zeroX} y1={pad.t} x2={zeroX} y2={H - pad.b} stroke="var(--muted)" strokeOpacity="0.45" strokeWidth="1.2" />}
          {zeroY !== null && <line x1={pad.l} y1={zeroY} x2={W - pad.r} y2={zeroY} stroke="var(--muted)" strokeOpacity="0.45" strokeWidth="1.2" />}
          {paths.map(({ curve, d }, idx) => (
            <path
              key={`curve-${idx}`}
              d={d}
              fill="none"
              stroke={STROKE_MAP[curve.color ?? "accent"]}
              strokeWidth="2.2"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          ))}
        </svg>
      </div>
    </div>
  );
}
