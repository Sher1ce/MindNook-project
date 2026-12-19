import { Sparkles } from "lucide-react";
import type { ReviewItem, ReviewMasteryTransition, SelfEvalDiagnoseOut } from "../../api/types";
import { Button } from "../Button";
import { KnowledgeChips } from "../KnowledgeDetails";
import { MarkdownAnswer } from "../MarkdownAnswer";
import { SelfEvalDiagnoseBox } from "../SelfEvalDiagnoseBox";
import { Skeleton } from "../Skeleton";
import { ReviewVariantsSection } from "./ReviewVariantsSection";

/**
 * 错题作答后的反馈与巩固区：
 * 展示正确答案、解析、关联知识点、自我评述诊断、推送的同类强化练习及流转按钮。
 */
export function ReviewFeedbackPanel({
  item,
  feedback,
  revealedByHelp,
  studentAnswer,
  helpBusy,
  helpDiagnosis,
  masteryTransition,
  busy,
  onAttempt,
}: {
  item: ReviewItem;
  feedback: { correct: boolean; mastery_transition?: ReviewMasteryTransition | null };
  revealedByHelp: boolean;
  studentAnswer: string;
  helpBusy: boolean;
  helpDiagnosis: SelfEvalDiagnoseOut | null;
  masteryTransition?: ReviewMasteryTransition | null;
  busy: boolean;
  onAttempt: (quality?: 5 | 1) => void;
}) {
  const promotedTransition = (masteryTransition?.promoted ? masteryTransition : null)
    ?? (feedback.mastery_transition?.promoted ? feedback.mastery_transition : null);

  return (
    <div className="mt-5 space-y-4 border-t border-line pt-5" aria-live="polite">
      <div className="flex flex-wrap items-center gap-2">
        <p className={`font-medium ${
          revealedByHelp ? "text-warning" : feedback.correct ? "text-positive" : "text-negative"
        }`}>
          {revealedByHelp
            ? "已直接查看解析（未作答，避免盲猜污染正确率）"
            : feedback.correct ? "回答正确" : "回答错误"}
        </p>
        {promotedTransition && (
          <span
            role="status"
            className="inline-flex items-center gap-1.5 rounded-full border border-jade/30 bg-jade-soft px-2.5 py-0.5 text-[12px] font-medium text-jade"
          >
            <Sparkles size={12} aria-hidden="true" />
            <span>
              掌握度跃迁
              {promotedTransition.from_label && promotedTransition.to_label
                ? ` · ${promotedTransition.from_label} → ${promotedTransition.to_label}`
                : promotedTransition.to_label
                  ? ` · 晋升至「${promotedTransition.to_label}」`
                  : ""}
            </span>
          </span>
        )}
      </div>

      <section>
        <h3 className="mb-1.5 text-sm font-semibold text-text">正确答案</h3>
        <MarkdownAnswer content={item.correct_answer} />
      </section>

      <section>
        <h3 className="mb-1.5 text-sm font-semibold text-text">答案解析</h3>
        <MarkdownAnswer content={item.explanation || "暂无答案解析"} />
      </section>

      {Boolean(item.knowledge_points?.length) && (
        <KnowledgeChips points={item.knowledge_points ?? []} />
      )}

      <SelfEvalDiagnoseBox
        key={`review-self-eval-${item.id}`}
        questionId={item.question_id}
        subjectId={item.subject_id}
        stem={item.stem}
        studentAnswer={revealedByHelp ? "" : studentAnswer}
        correct={feedback.correct}
        defaultConfidence={revealedByHelp ? "guessed" : "solid"}
      />

      {helpBusy && (
        <Skeleton rows={2} rowClassName="h-16" label="正在生成同类强化练习" />
      )}

      {helpDiagnosis && !helpBusy && (
        helpDiagnosis.variants.length > 0 ? (
          <ReviewVariantsSection key={`variants-${item.id}`} diagnosis={helpDiagnosis} />
        ) : (
          <div className="rounded-row border border-line bg-surface p-3 text-xs text-muted space-y-1">
            {helpDiagnosis.diagnosis && (
              <p className="text-text"><span className="font-medium text-accent">诊断建议：</span>{helpDiagnosis.diagnosis}</p>
            )}
            <p>暂无额外推送变式题，可结合上方解析完成巩固。</p>
          </div>
        )
      )}

      <div className="flex flex-wrap items-center gap-2 border-t border-line pt-4">
        <Button busy={busy} onClick={() => onAttempt()}>保存并继续</Button>
        <Button variant="secondary" disabled={busy} onClick={() => onAttempt(5)}>会了 · 下一题</Button>
        <Button variant="secondary" disabled={busy} onClick={() => onAttempt(1)}>不会 · 稍后再练</Button>
      </div>
    </div>
  );
}
