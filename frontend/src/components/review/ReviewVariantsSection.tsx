import { useState } from "react";
import type { SelfEvalDiagnoseOut, SelfEvalVariant } from "../../api/types";
import { Button } from "../Button";
import { MarkdownAnswer } from "../MarkdownAnswer";
import { QuestionInput } from "../QuestionInput";

function normalizeAnswer(value: string): string {
  return value.trim().replace(/\s+/g, "").toLowerCase();
}

function tfCanonical(value: string): string {
  const normalized = normalizeAnswer(value);
  if (["true", "t", "对", "正确", "√", "yes"].includes(normalized)) return "true";
  if (["false", "f", "错", "错误", "×", "no"].includes(normalized)) return "false";
  return normalized;
}

function checkVariantCorrect(variant: SelfEvalVariant, userAnswer: string): boolean | null {
  const trimmed = userAnswer.trim();
  if (!trimmed) return false;
  if (variant.type === "true_false") {
    return tfCanonical(trimmed) === tfCanonical(variant.answer);
  }
  if (variant.type === "single_choice") {
    if (normalizeAnswer(trimmed) === normalizeAnswer(variant.answer)) return true;
    const selectedOpt = variant.options.find((opt) => normalizeAnswer(opt.key) === normalizeAnswer(trimmed));
    return Boolean(selectedOpt && normalizeAnswer(selectedOpt.text) === normalizeAnswer(variant.answer));
  }
  if (normalizeAnswer(trimmed) === normalizeAnswer(variant.answer)) return true;
  return null;
}

/**
 * 错题本「还是不会？」触发的同类强化练习区：
 * 支持每道推送变式题独立作答、即时核对正误与展开参考解析。
 */
export function ReviewVariantsSection({ diagnosis }: { diagnosis: SelfEvalDiagnoseOut }) {
  const [answers, setAnswers] = useState<Record<number, string>>({});
  const [checked, setChecked] = useState<Record<number, boolean>>({});
  const [revealed, setRevealed] = useState<Record<number, boolean>>({});

  if (!diagnosis.variants.length) return null;

  return (
    <section aria-label="同类强化练习" className="rounded-panel border border-line bg-surface p-4 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-semibold text-text">
          同类强化练习（{diagnosis.variants.length} 题）
        </h3>
        {diagnosis.pseudo_mastery && (
          <span className="text-xs text-warning">已记录为重点巩固题</span>
        )}
      </div>

      {diagnosis.diagnosis && (
        <p className="rounded-row border border-line bg-ground px-3 py-2 text-xs leading-5 text-text">
          <span className="font-medium text-accent">诊断建议：</span>
          {diagnosis.diagnosis}
        </p>
      )}

      {diagnosis.probing_question && (
        <p className="rounded-row border border-line bg-ground px-3 py-2 text-xs leading-5 text-muted">
          <span className="font-medium text-text">反向原理追问：</span>
          {diagnosis.probing_question}
        </p>
      )}

      <div className="space-y-3">
        {diagnosis.variants.map((variant, idx) => {
          const userAnswer = answers[idx] ?? "";
          const isChecked = Boolean(checked[idx]);
          const isRevealed = Boolean(revealed[idx]);
          const verdict = isChecked ? checkVariantCorrect(variant, userAnswer) : null;

          return (
            <div key={idx} className="rounded-row border border-line bg-ground p-3.5 space-y-3">
              <div className="text-sm font-medium text-text">
                <span className="num mr-1.5 text-muted">{idx + 1}.</span>
                <div className="inline-block min-w-0 align-top">
                  <MarkdownAnswer content={variant.stem} />
                </div>
              </div>

              <QuestionInput
                type={variant.type}
                options={variant.options}
                value={userAnswer}
                onChange={(val) => setAnswers((prev) => ({ ...prev, [idx]: val }))}
                disabled={isChecked}
                feedbackState={isChecked ? { selected: userAnswer, correctAnswer: variant.answer, checked: true } : undefined}
              />

              <div className="flex flex-wrap items-center gap-2">
                <Button
                  variant="primary"
                  disabled={!userAnswer.trim() || isChecked}
                  onClick={() => setChecked((prev) => ({ ...prev, [idx]: true }))}
                >
                  核对答案
                </Button>
                <Button
                  variant="secondary"
                  onClick={() => setRevealed((prev) => ({ ...prev, [idx]: !prev[idx] }))}
                >
                  {isRevealed ? "收起解析" : "查看答案与解析"}
                </Button>
              </div>

              {isChecked && (
                <p
                  role="status"
                  className={`text-xs font-medium ${
                    verdict === true ? "text-positive" : verdict === false ? "text-negative" : "text-muted"
                  }`}
                >
                  {verdict === true
                    ? "回答正确"
                    : verdict === false
                      ? `回答错误（参考答案：${variant.answer}）`
                      : "已显示参考答案，请对照要点自检"}
                </p>
              )}

              {(isChecked || isRevealed) && (
                <div className="rounded-row border border-line bg-surface p-3 text-xs space-y-2">
                  <div>
                    <p className="font-medium text-text">参考答案</p>
                    <MarkdownAnswer content={variant.answer} />
                  </div>
                  <div>
                    <p className="font-medium text-text">答案解析</p>
                    <MarkdownAnswer content={variant.explanation || "暂无解析"} />
                  </div>
                </div>
              )}
            </div>
          );
        })}
      </div>
    </section>
  );
}
