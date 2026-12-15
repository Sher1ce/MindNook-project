import { useId, useRef, useState } from "react";
import { api } from "../api/client";
import type { QuestionVariant, QuizResult } from "../api/types";
import { AnswerComparison } from "./AnswerComparison";
import { Button } from "./Button";
import { MathText } from "./MathText";
import { QuestionInput } from "./QuestionInput";
import { Skeleton } from "./Skeleton";

export function VariantPractice({ quizId, questionId, transfer = false }: {
  quizId: string;
  questionId: string;
  transfer?: boolean;
}) {
  const titleId = useId();
  const [variant, setVariant] = useState<QuestionVariant | null>(null);
  const [answer, setAnswer] = useState("");
  const [result, setResult] = useState<QuizResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const inFlight = useRef(false);
  const startedAt = useRef(Date.now());

  async function generate() {
    if (inFlight.current) return;
    inFlight.current = true;
    setBusy(true);
    setError("");
    try {
      const data = await api.generateVariant(quizId, questionId);
      setVariant(data);
      setAnswer(data.last_attempt?.answers[data.question.id] ?? "");
      setResult(data.last_attempt);
      startedAt.current = Date.now();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "变式题生成失败，请重试。");
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  }

  async function submit() {
    if (!variant || !answer.trim() || inFlight.current || result) return;
    inFlight.current = true;
    setBusy(true);
    setError("");
    try {
      setResult(await api.submitQuiz(variant.quiz_id, [{
        question_id: variant.question.id, answer,
        duration_ms: Math.max(0, Date.now() - startedAt.current),
      }], "variant"));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "变式题提交失败，请重试。");
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  }

  const feedback = result?.results.find(item => item.question_id === variant?.question.id);
  return <section aria-labelledby={titleId} className="mt-4 min-w-0 space-y-3">
    <h3 id={titleId} className="text-sm font-semibold">{transfer ? "检验换情境后能否独立作答" : "用变式题检验纠错"}</h3>
    {!variant ? <>
      <p className="text-sm text-muted">{transfer ? "用同一个知识点解决条件不同的题目。" : "对照正确答案和错因后，独立完成一道同知识点题目。"}</p>
      <Button variant="secondary" disabled={busy} onClick={() => void generate()}>
        {busy ? "正在生成并校验…" : "再练一道变式题"}
      </Button>
      {busy && <Skeleton rows={2} rowClassName="h-12" label="正在生成并校验变式题" />}
    </> : <>
      <p className="break-words text-sm font-medium"><MathText content={variant.question.stem} /></p>
      <QuestionInput type={variant.question.type} options={variant.question.options} value={answer}
        onChange={setAnswer} disabled={busy || !!result} />
      {!result && <Button busy={busy} disabled={!answer.trim()} onClick={() => void submit()}>提交变式题</Button>}
      {feedback && <>
        <p role="status" className={`text-sm ${feedback.correct ? "text-positive" : "text-negative"}`}>
          {feedback.correct ? "变式题答对了，已记入理解证据并重算状态。" : "变式题仍答错，已记录证据并安排复习。"}
        </p>
        <AnswerComparison quizId={variant.quiz_id} item={feedback} isTrueFalse={variant.question.type === "true_false"} canCorrect={false} />
      </>}
    </>}
    {error && <p role="alert" className="break-words text-sm text-negative">{error}</p>}
  </section>;
}
