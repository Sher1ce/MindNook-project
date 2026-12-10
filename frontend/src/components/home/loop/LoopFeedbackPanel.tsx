import { Link } from "react-router-dom";
import { BookOpen, CheckCircle2, Compass } from "lucide-react";
import type { QuickReviewQuestion as Check } from "../../../api/client";
import type { ReviewAttempt } from "../../../api/types";
import { Button } from "../../Button";

const ERROR_CAUSE_COPY: Record<string, { label: string; tip: string }> = {
  concept: { label: "概念辨析", tip: "核心概念边界或定义可能混淆，建议对照原讲义概念部分。" },
  step: { label: "推导步骤", tip: "中间推理或变形步骤可能跳步，建议逐步核对。" },
  condition: { label: "适用条件", tip: "留意定理或公式的前提条件和边界限制。" },
  method: { label: "方法选择", tip: "解题切入方法可以再换一种思路核对。" },
  calculation: { label: "计算细节", tip: "思路方向接近，注意符号或数值计算细节。" },
};

interface LoopFeedbackPanelProps {
  check: Check;
  result: ReviewAttempt;
  selfReportedGuess: boolean;
  onBack: () => void;
}

export function LoopFeedbackPanel({ check, result, selfReportedGuess, onBack }: LoopFeedbackPanelProps) {
  const docId = result.source_document_id ?? check.source_document_id;
  const docLocator = result.source_locator ?? check.source_locator;
  const causeInfo = !result.correct && result.error_cause ? ERROR_CAUSE_COPY[result.error_cause] : null;

  return (
    <div role="status" className="mn-reveal mt-2.5 space-y-2.5 rounded-row border border-line bg-surface/65 px-3.5 py-3 text-sm">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="flex items-start gap-2">
          {result.correct ? (
            <CheckCircle2 size={18} className="mt-0.5 shrink-0 text-positive" aria-hidden="true" />
          ) : (
            <Compass size={18} className="mt-0.5 shrink-0 text-warning" aria-hidden="true" />
          )}
          <div className="min-w-0">
            <p className={`font-medium ${result.correct ? "text-positive" : "text-warning"}`}>
              {result.correct ? "回答正确" : "还需巩固"}
              {result.correct && selfReportedGuess && (
                <span className="ml-1.5 text-xs font-normal text-muted">（已标记靠猜，暂不计独立掌握）</span>
              )}
            </p>
            <p className="mt-0.5 text-[13px] text-muted tabular-nums">
              {result.status === "mastered"
                ? "已达标巩固"
                : `约 ${Math.max(1, Math.round(result.interval_days))} 天后复测`}
              {(result.independent_count ?? 0) > 0 ? ` · 累计独立做对 ${result.independent_count} 次` : ""}
              {result.evidence_recorded === false && !selfReportedGuess && " · 未计入新独立证据"}
            </p>
          </div>
        </div>
      </div>

      {causeInfo && (
        <div className="rounded-control border border-line bg-ground px-3 py-2 text-[13px] leading-relaxed text-text">
          <span className="mr-1.5 inline-block rounded-control bg-active px-1.5 py-0.5 text-[12px] font-medium text-text">
            错因倾向：{causeInfo.label}
          </span>
          <span className="text-muted">{causeInfo.tip}</span>
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-2 pt-0.5">
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="primary" className="!h-8 !min-h-8 !px-3 text-[13px]" onClick={onBack}>
            返回复习列表
          </Button>
          {docId && (
            <Link
              to={`/library/document/${encodeURIComponent(docId)}`}
              className="mn-press inline-flex min-h-8 items-center gap-1.5 rounded-control border border-line bg-ground px-2.5 text-[13px] font-medium text-accent hover:border-accent"
            >
              <BookOpen size={13} aria-hidden="true" />
              <span>查看对应资料原文{docLocator ? `（${docLocator}）` : ""}</span>
            </Link>
          )}
        </div>
      </div>
    </div>
  );
}
