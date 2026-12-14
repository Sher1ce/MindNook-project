import { useEffect, useState } from "react";
import { ArrowRight, ChevronLeft, ChevronRight, Pause, Play } from "lucide-react";
import { motion, useReducedMotion } from "motion/react";
import type { StepperFlowScene } from "./types";

export function StepperFlowViz({ scene }: { scene: StepperFlowScene }) {
  const reduceMotion = useReducedMotion();
  const [stepIdx, setStepIdx] = useState(0);
  const [playing, setPlaying] = useState(false);

  const total = scene.steps.length;
  const safeIdx = Math.min(stepIdx, Math.max(0, total - 1));
  const step = scene.steps[safeIdx];

  useEffect(() => {
    if (!playing || total <= 1) return;
    const timer = window.setInterval(() => {
      setStepIdx((prev) => {
        if (prev + 1 >= total) {
          setPlaying(false);
          return prev;
        }
        return prev + 1;
      });
    }, 1800);
    return () => window.clearInterval(timer);
  }, [playing, total]);

  const activeSet = new Set(step?.activeNodes ?? []);
  if (step?.edge) {
    activeSet.add(step.edge.from);
    activeSet.add(step.edge.to);
  }

  const fromIdx = step?.edge ? scene.nodes.findIndex((n) => n.id === step.edge?.from) : -1;
  const toIdx = step?.edge ? scene.nodes.findIndex((n) => n.id === step.edge?.to) : -1;
  const hasEdge = fromIdx >= 0 && toIdx >= 0;

  return (
    <div className="space-y-3.5 text-text">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h4 className="text-[15px] font-semibold leading-snug text-text">{scene.title}</h4>
          {scene.subtitle && <p className="mt-0.5 text-[12px] text-muted">{scene.subtitle}</p>}
        </div>
        <div className="flex items-center gap-1 rounded-full border border-line bg-surface p-0.5">
          <button
            type="button"
            aria-label="上一步"
            disabled={safeIdx <= 0}
            onClick={() => { setPlaying(false); setStepIdx((i) => Math.max(0, i - 1)); }}
            className="inline-flex h-7 w-7 items-center justify-center rounded-full text-muted transition-colors hover:bg-ground hover:text-text disabled:opacity-40"
          >
            <ChevronLeft size={14} />
          </button>
          <button
            type="button"
            aria-label={playing ? "暂停" : "播放"}
            onClick={() => {
              if (!playing && safeIdx >= total - 1) setStepIdx(0);
              setPlaying((p) => !p);
            }}
            className="inline-flex h-7 items-center gap-1 rounded-full bg-accent px-2.5 text-[12px] font-medium text-accent-ink transition-opacity hover:opacity-90"
          >
            {playing ? <Pause size={12} /> : <Play size={12} />}
            <span>{playing ? "暂停" : "播放"}</span>
          </button>
          <button
            type="button"
            aria-label="下一步"
            disabled={safeIdx >= total - 1}
            onClick={() => { setPlaying(false); setStepIdx((i) => Math.min(total - 1, i + 1)); }}
            className="inline-flex h-7 w-7 items-center justify-center rounded-full text-muted transition-colors hover:bg-ground hover:text-text disabled:opacity-40"
          >
            <ChevronRight size={14} />
          </button>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-1.5">
        {scene.steps.map((s, idx) => {
          const active = idx === safeIdx;
          return (
            <button
              key={`pill-${idx}`}
              type="button"
              onClick={() => { setPlaying(false); setStepIdx(idx); }}
              className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-medium transition-colors ${
                active
                  ? "border-accent bg-accent text-accent-ink"
                  : idx < safeIdx
                    ? "border-accent/40 bg-accent/10 text-accent"
                    : "border-line bg-surface text-muted hover:text-text"
              }`}
            >
              <span className="font-mono tabular-nums">{idx + 1}</span>
              <span className="max-w-[110px] truncate">{s.title}</span>
            </button>
          );
        })}
      </div>

      <div className="rounded-lg border border-line bg-surface/50 p-3">
        <div
          className={`grid gap-2.5 ${
            scene.nodes.length <= 1
              ? "grid-cols-1"
              : scene.nodes.length === 2
                ? "grid-cols-2"
                : scene.nodes.length === 3
                  ? "grid-cols-2 sm:grid-cols-3"
                  : "grid-cols-2 sm:grid-cols-4"
          }`}
        >
          {scene.nodes.map((node) => {
            const isActive = activeSet.has(node.id);
            const isSender = step?.edge?.from === node.id;
            const isReceiver = step?.edge?.to === node.id;
            return (
              <motion.div
                key={node.id}
                animate={reduceMotion ? undefined : {
                  scale: isActive ? 1.02 : 1,
                }}
                transition={{ duration: 0.2 }}
                className={`relative rounded-lg border px-2.5 py-2 text-center transition-colors ${
                  isActive
                    ? "border-accent bg-ground shadow-sm ring-1 ring-accent/30"
                    : "border-line bg-ground/60 opacity-75"
                }`}
              >
                <div className="text-[12px] font-semibold text-text">{node.label}</div>
                {node.role && <div className="mt-0.5 text-[10px] text-muted">{node.role}</div>}
                {(isSender || isReceiver) && (
                  <span className="mt-1 inline-block rounded-full bg-accent/15 px-1.5 py-0.2 text-[10px] font-medium text-accent">
                    {isSender ? "发送" : "接收"}
                  </span>
                )}
              </motion.div>
            );
          })}
        </div>

        {hasEdge && step?.edge && (
          <motion.div
            key={`edge-${safeIdx}`}
            initial={reduceMotion ? false : { opacity: 0, y: 4 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.2 }}
            className="mt-3 flex items-center justify-center gap-2 rounded-md border border-accent/30 bg-ground px-3 py-1.5 text-[12px]"
          >
            <span className="font-medium text-text">{scene.nodes[fromIdx]?.label}</span>
            <motion.span
              animate={reduceMotion ? undefined : { x: [0, 4, 0] }}
              transition={{ duration: 0.9, repeat: Infinity }}
              className="inline-flex items-center text-accent"
            >
              <ArrowRight size={14} />
            </motion.span>
            {step.edge.label && (
              <span className="rounded bg-accent/15 px-2 py-0.5 font-mono text-[11px] font-medium text-accent">
                {step.edge.label}
              </span>
            )}
            <ArrowRight size={14} className="text-accent" />
            <span className="font-medium text-text">{scene.nodes[toIdx]?.label}</span>
          </motion.div>
        )}
      </div>

      {step && (
        <motion.div
          key={`desc-${safeIdx}`}
          initial={reduceMotion ? false : { opacity: 0 }}
          animate={{ opacity: 1 }}
          transition={{ duration: 0.18 }}
          className="rounded-lg border border-line bg-surface/60 px-3 py-2.5"
        >
          <div className="text-[12px] font-semibold text-accent">
            步骤 {safeIdx + 1}/{total} · {step.title}
          </div>
          {step.description && (
            <p className="mt-1 text-[13px] leading-relaxed text-text">{step.description}</p>
          )}
        </motion.div>
      )}
    </div>
  );
}
