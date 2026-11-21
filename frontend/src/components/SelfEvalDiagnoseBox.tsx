import { useState } from "react";
import { api } from "../api/client";
import type { ConfidenceLevel, SelfEvalDiagnoseOut } from "../api/types";
import { Button } from "./Button";
import { useToast } from "./Toast";

interface SelfEvalDiagnoseBoxProps {
  questionId?: string;
  subjectId?: string | null;
  chapterId?: string | null;
  stem?: string;
  studentAnswer?: string;
  correct: boolean;
  defaultConfidence?: ConfidenceLevel;
}

const CONFIDENCE_OPTIONS: { value: ConfidenceLevel; label: string }[] = [
  { value: "solid", label: "稳稳掌握" },
  { value: "eliminated", label: "靠排除法" },
  { value: "guessed", label: "蒙对的" },
];

export function SelfEvalDiagnoseBox({
  questionId,
  subjectId,
  chapterId,
  stem,
  studentAnswer = "",
  correct,
  defaultConfidence = "solid",
}: SelfEvalDiagnoseBoxProps) {
  const toast = useToast();
  const [confidence, setConfidence] = useState<ConfidenceLevel>(defaultConfidence);
  const [selfNote, setSelfNote] = useState("");
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState<SelfEvalDiagnoseOut | null>(null);
  const [variantAnswers, setVariantAnswers] = useState<Record<number, string>>({});
  const [revealed, setRevealed] = useState<Record<number, boolean>>({});

  async function runDiagnose() {
    setLoading(true);
    try {
      const data = await api.selfEvalDiagnose({
        question_id: questionId || null,
        subject_id: subjectId || null,
        chapter_id: chapterId || null,
        stem: stem || null,
        student_answer: studentAnswer,
        correct,
        confidence_level: confidence,
        self_note: selfNote.trim(),
      });
      setResult(data);
      toast("已写入记忆库并生成防蒙对强化诊断", "success");
    } catch (error) {
      toast(error);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="mt-3 rounded-panel border border-line bg-surface p-3.5 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="font-medium text-text">自我评述校准（防“蒙对”伪掌握）</span>
        <div className="flex flex-wrap gap-1.5">
          {CONFIDENCE_OPTIONS.map((option) => (
            <button
              key={option.value}
              type="button"
              onClick={() => setConfidence(option.value)}
              className={`rounded-control border px-2.5 py-1 text-xs transition-colors ${
                confidence === option.value
                  ? "border-accent bg-accent text-accent-ink font-medium"
                  : "border-line bg-ground text-muted hover:text-text"
              }`}
            >
              {option.label}
            </button>
          ))}
        </div>
      </div>

      {(confidence !== "solid" || !correct) && (
        <div className="mt-2.5 space-y-2">
          <input
            type="text"
            value={selfNote}
            onChange={(e) => setSelfNote(e.target.value)}
            placeholder="补充一句自述（如：这题是蒙的，其实没懂切片扩容底层拷贝）…"
            className="w-full rounded-control border border-control bg-ground px-3 py-1.5 text-xs text-text focus:border-accent focus:outline-none"
          />
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="text-xs text-muted">
              {correct ? "虽然答对，但标记为不稳后不会盲目拉长复习间隔。" : "将记录真实盲区并生成针对性追问。"}
            </span>
            <Button busy={loading} onClick={() => void runDiagnose()}>
              深度诊断 + 出强化变式题
            </Button>
          </div>
        </div>
      )}

      {result && (
        <div className="mt-3 space-y-3 border-t border-line pt-3">
          <div>
            <p className="text-xs font-medium text-accent">
              诊断结论{result.pseudo_mastery ? "（已拦截伪掌握，复习间隔限制为 1 天内）" : ""}
            </p>
            <p className="mt-1 text-xs leading-5 text-text">{result.diagnosis}</p>
          </div>
          {result.probing_question && (
            <div className="rounded-row bg-ground p-2.5 text-xs">
              <span className="font-medium text-text">反向原理追问：</span>
              <span className="text-muted">{result.probing_question}</span>
            </div>
          )}
          {result.variants.length > 0 && (
            <div className="space-y-2">
              <p className="text-xs font-medium text-text">去幸运化强化训练（{result.variants.length} 题）</p>
              {result.variants.map((variant, idx) => (
                <div key={idx} className="rounded-row border border-line bg-ground p-3 text-xs">
                  <p className="font-medium text-text">{idx + 1}. {variant.stem}</p>
                  {variant.options.length > 0 && (
                    <div className="mt-1.5 space-y-1">
                      {variant.options.map((opt) => (
                        <label key={opt.key} className="flex cursor-pointer items-center gap-1.5 text-muted">
                          <input
                            type="radio"
                            name={`self-eval-var-${questionId ?? "q"}-${idx}`}
                            checked={variantAnswers[idx] === opt.key}
                            onChange={() => setVariantAnswers((prev) => ({ ...prev, [idx]: opt.key }))}
                          />
                          <span>{opt.key}. {opt.text}</span>
                        </label>
                      ))}
                    </div>
                  )}
                  <div className="mt-2 flex items-center gap-2">
                    <Button
                      variant="secondary"
                      onClick={() => setRevealed((prev) => ({ ...prev, [idx]: !prev[idx] }))}
                    >
                      {revealed[idx] ? "收起解析" : "查看答案与解析"}
                    </Button>
                  </div>
                  {revealed[idx] && (
                    <div className="mt-2 rounded bg-surface p-2 text-muted">
                      <p className="font-medium text-text">参考答案：{variant.answer}</p>
                      <p className="mt-1">{variant.explanation}</p>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
