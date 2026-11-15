// Domain: 教. Static registry, exhaustive dispatch and per-attachment isolation.
import { Component, useRef, useState } from "react";
import type { ReactNode } from "react";
import { MathText } from "../MathText";
import { BinomialViz } from "./binomial/BinomialViz";
import type { BinomialAction } from "./binomial/BinomialViz";
import { normalizeVisualizations, UNAVAILABLE } from "./spec";
import { EXAM_VIZ_LOCK_TEXT, useExamMode } from "../exam/ExamMode";
import type { VisualizationSpecV1 } from "./spec";

export const VISUALIZATION_REGISTRY = {
  binomial: { schemaVersion: 1, component: BinomialViz, title: "二项式展开演示" },
} satisfies Record<VisualizationSpecV1["kind"], { schemaVersion: 1; component: typeof BinomialViz; title: string }>;

/** F2-A 隔离方案 Z：检查点作答期间附件收起，标题仍可见，作答结束后恢复原展开状态。 */
export const ANSWERING_LOCK_TEXT = "作答中，附件已收起";

export type BinomialLocalEventV1 = BinomialAction & {
  protocol_version: 1; run_id: string; seq: number; visualization_id: string;
  teaching_ref: string; elapsed_ms: number;
};
export function VisualizationFallback({ text }: { text: string }) {
  return <div role="status" className="min-w-0 space-y-2 py-4 text-sm leading-6 text-muted">
    <p>{UNAVAILABLE}</p><MathText content={text} />
  </div>;
}
export class VisualizationErrorBoundary extends Component<{ fallback: string; children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  render() { return this.state.failed ? <VisualizationFallback text={this.props.fallback} /> : this.props.children; }
}
function exhaustive(value: never): never { throw new Error(`Unsupported visualization: ${String(value)}`); }
function dispatch(spec: VisualizationSpecV1, onAction: (action: BinomialAction) => void) {
  const kind = spec.kind;
  switch (kind) {
    case "binomial": {
      const Renderer = VISUALIZATION_REGISTRY.binomial.component;
      return <Renderer spec={spec} onAction={onAction} />;
    }
    default: return exhaustive(kind);
  }
}
function VisualizationRun({ spec, teachingRef, onEvent }: {
  spec: VisualizationSpecV1; teachingRef: string; onEvent?: (event: BinomialLocalEventV1) => void;
}) {
  const [runId] = useState(() => crypto.randomUUID());
  const started = useRef(performance.now());
  const seq = useRef(0);
  function onAction(action: BinomialAction) {
    const event: BinomialLocalEventV1 = { ...action, protocol_version: 1, run_id: runId,
      seq: ++seq.current, visualization_id: spec.id, teaching_ref: teachingRef,
      elapsed_ms: Math.max(0, performance.now() - started.current) };
    onEvent?.(event);
  }
  return dispatch(spec, onAction);
}
function Attachment({ spec, teachingRef, answerLocked, onEvent }: {
  spec: VisualizationSpecV1; teachingRef: string; answerLocked: boolean;
  onEvent?: (event: BinomialLocalEventV1) => void;
}) {
  const [open, setOpen] = useState(false);
  // 折叠只作用于当前渲染；保留学习者的展开意图，作答结束后自动恢复。
  const expanded = open && !answerLocked;
  const title = VISUALIZATION_REGISTRY[spec.kind].title;
  if (answerLocked) {
    return <section className="min-w-0 border-t border-line py-4">
      <p className="text-sm font-medium text-text">{title}</p>
      <p role="status" className="mt-1 text-sm leading-6 text-muted">{ANSWERING_LOCK_TEXT}</p>
    </section>;
  }
  return <section className="min-w-0 border-t border-line py-4">
    <button type="button" aria-expanded={expanded} onClick={() => setOpen(!open)}
      className="min-h-11 text-left text-sm font-medium text-text underline underline-offset-4 focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent">
      {expanded ? "收起操作示例" : "展开操作示例"}
    </button>
    <p className="mb-4 text-sm leading-6 text-muted">先阅读讲解，再调整参数，观察组合数与幂次的对应关系。</p>
    {expanded && <VisualizationErrorBoundary fallback={spec.fallback_md}>
      <VisualizationRun spec={spec} teachingRef={teachingRef} onEvent={onEvent} />
    </VisualizationErrorBoundary>}
  </section>;
}
export function VisualizationHost({ blockId, extension, answerLocked = false, onEvent }: {
  blockId: string; extension: unknown; answerLocked?: boolean;
  onEvent?: (event: BinomialLocalEventV1) => void;
}) {
  const normalized = normalizeVisualizations(extension);
  // 考试模式：交互附件一律不渲染，只保留标题与「测验中不可用」；讲解页不在考试模式，行为不变。
  const { locked } = useExamMode();
  const titles = normalized.visualizations.map(spec => VISUALIZATION_REGISTRY[spec.kind].title);
  return <div className="min-w-0" data-viz-host>
    {locked && titles.length > 0 && <section className="min-w-0 border-t border-line py-4" data-exam-viz-lock>
      <p className="text-sm font-medium text-text">{titles.join("、")}</p>
      <p role="status" className="mt-1 text-sm leading-6 text-muted">{EXAM_VIZ_LOCK_TEXT}</p>
    </section>}
    {!locked && normalized.visualizations.map(spec => <Attachment key={`${blockId}:${normalized.teaching_ref}:${spec.id}`}
      spec={spec} teachingRef={normalized.teaching_ref!} answerLocked={answerLocked} onEvent={onEvent} />)}
    {normalized.visualization_notices.map((item, index) => <VisualizationFallback key={index} text={item.fallback_md} />)}
  </div>;
}
