import type { CSSProperties } from "react";
import type { LearningRemedy } from "../../api/types";
import { MathText } from "../MathText";

const REMEDY_TYPES: Record<string, { label: string; color: string }> = {
  concept: { label: "概念理解", color: "var(--negative)" },
  conceptual: { label: "概念理解", color: "var(--negative)" },
  concept_gap: { label: "概念缺口", color: "var(--negative)" },
  knowledge_gap: { label: "知识缺口", color: "var(--negative)" },
  misconception: { label: "概念误解", color: "var(--negative)" },
  calculation: { label: "计算失误", color: "var(--warning)" },
  careless: { label: "疏漏失误", color: "var(--warning)" },
  careless_error: { label: "疏漏失误", color: "var(--warning)" },
  reasoning: { label: "推理过程", color: "var(--accent)" },
  reasoning_gap: { label: "推理缺口", color: "var(--accent)" },
  step: { label: "推理步骤", color: "var(--accent)" },
  condition: { label: "条件遗漏", color: "var(--warning)" },
  method: { label: "方法选择", color: "var(--accent)" },
  unknown: { label: "暂未确定", color: "var(--muted)" },
  application: { label: "知识应用", color: "var(--accent)" },
  correct: { label: "巩固拓展", color: "var(--positive)" },
};

export function LearningRemedyPanel({ remedy }: { remedy: LearningRemedy | null | undefined }) {
  const type = typeof remedy?.type === "string" ? remedy.type.trim() : "";
  const advice = typeof remedy?.advice === "string" ? remedy.advice.trim() : "";
  const next = typeof remedy?.next_action === "string" ? remedy.next_action.trim() : "";
  if (!type && !advice && !next) return null;
  const known = REMEDY_TYPES[type.toLowerCase()];
  // 新类型保留原文，并在三个主题语义色中稳定分配，旧客户端也能区分。
  const fallbackColors = ["var(--negative)", "var(--warning)", "var(--accent)"];
  const color = known?.color ?? fallbackColors[Array.from(type).reduce((sum, char) => sum + char.charCodeAt(0), 0) % 3];
  return (
    <section aria-label="错因与下一步" className="mt-4 min-w-0 rounded-row border p-4" style={{
      "--remedy-color": color,
      borderColor: "color-mix(in srgb, var(--remedy-color) 45%, var(--border))",
      backgroundColor: "color-mix(in srgb, var(--remedy-color) 7%, var(--ground))",
    } as CSSProperties}>
      <h4 className="break-words text-sm font-medium text-text">错因类型：{known?.label || type || "待补充"}</h4>
      <div className="mt-2 h-1 w-8 rounded-full" aria-hidden="true" style={{ backgroundColor: color }} />
      {advice && <div className="mt-3 break-words text-sm leading-6 text-text"><span className="font-medium">建议：</span><MathText content={advice} /></div>}
      {next && <div className="mt-3 break-words text-sm leading-6 text-text"><span className="font-medium">下一步：</span><MathText content={next} /></div>}
    </section>
  );
}
