import { RetestFeedback } from "./review/RetestFeedback";
import { useState } from "react";
import { api } from "../api/client";
import type { Quiz, QuizResult } from "../api/types";
import { AnswerComparison } from "./AnswerComparison";
import { LessonGuidanceCard, type LessonGuidanceContext } from "./LessonGuidanceCard";
import { VariantPractice } from "./VariantPractice";
import { Badge } from "./Badge";
import { Button } from "./Button";
import { Card } from "./Card";
import { MathText } from "./MathText";
import { ProgressBar } from "./ProgressBar";
import { QuestionInput } from "./QuestionInput";
import { useToast } from "./Toast";

/** 上课页内嵌的随堂练习：复用 QuizPage 的题型输入与判分展示。 */
export function LessonQuiz({
  quiz,
  result,
  onResult,
  onRegenerate,
  regenerateBusy = false,
  onSubmitting,
  guidanceContext,
  focusedQuestionId,
}: {
  quiz: Quiz;
  result: QuizResult | null;
  onResult: (result: QuizResult) => void;
  onRegenerate: () => void;
  regenerateBusy?: boolean;
  onSubmitting: (submitting: boolean) => void;
  guidanceContext?: LessonGuidanceContext;
  focusedQuestionId?: string | null;
}) {
  const toast = useToast();
  const [answers, setAnswers] = useState<Record<string, string>>(quiz.last_attempt?.answers ?? {});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const results = result?.results ?? [];
  const allPending = results.length > 0 && results.every(item => item.grading_status === "pending");
  const answered = quiz.questions.filter((question) => answers[question.id]?.trim()).length;
  const total = quiz.questions.length;
  const allAnswered = total > 0 && answered === total;
  const guidance = guidanceContext && result?.lesson_guidance ? result.lesson_guidance : null;

  async function submit() {
    if (busy || !allAnswered || result) return;
    setBusy(true);
    onSubmitting(true);
    setError("");
    try {
      const data = await api.submitQuiz(
        quiz.id,
        quiz.questions.map((question) => ({ question_id: question.id, answer: answers[question.id] ?? "" })),
      );
      onResult(data);
      toast("已提交判分", "success");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "提交失败，请稍后重试。");
      toast(cause);
    } finally {
      setBusy(false);
      onSubmitting(false);
    }
  }

  return (
    <Card>
      <section aria-labelledby="lesson-quiz-title">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="min-w-0">
            <h2 id="lesson-quiz-title" className="text-lg font-semibold text-text">随堂练习</h2>
            <p className="mt-1 text-[13px] text-muted">共 {total} 题 · 提交后自动判分</p>
          </div>
          {result
            ? <Badge tone={allPending ? "warning" : result.score < 60 ? "negative" : "positive"}>{allPending ? "待人工判分" : `${result.score} 分`}</Badge>
            : <span className="num text-[13px] text-muted">已作答 {answered} / {total}</span>}
        </div>

        {result ? (
          <div className="mt-4 flex flex-wrap items-baseline gap-x-4 gap-y-1 rounded-row bg-surface px-4 py-3">
            <RetestFeedback result={result} />
            <p className="num text-2xl font-normal text-text">
              {allPending ? "待人工判分" : <>{result.score}<span className="ml-1 text-sm text-muted">分</span></>}
            </p>
            <p className="num text-sm text-muted">
              {result.correct_count === null ? "已提交，仅保留总分" : `答对 ${result.correct_count} / ${result.total} 题`}
            </p>
            {result.results.some(item => item.grading_status === "pending") && <p className="text-sm text-muted">部分题目待人工判分，未计入总分</p>}
          </div>
        ) : (
          <ProgressBar className="mt-3" value={total > 0 ? (answered / total) * 100 : 0} label="答题进度" size="sm" />
        )}

        {guidance && guidanceContext && (
          <LessonGuidanceCard
            guidance={guidance}
            quizId={quiz.id}
            questions={quiz.questions}
            results={results}
            context={guidanceContext}
          />
        )}

        <div className="mt-4 space-y-3">
          {quiz.questions.map((question) => {
            const item = results.find((entry) => entry.question_id === question.id);
            const focused = focusedQuestionId === question.id;
            return (
              <div
                key={question.id}
                id={`lesson-question-${question.id}`}
                tabIndex={-1}
                className={`rounded-row border p-4 transition-colors duration-150 motion-reduce:transition-none ${focused ? "border-accent bg-surface/40" : "border-line"}`}
              >
                <div className="mb-3 flex items-start justify-between gap-3">
                  <h3 className="min-w-0 max-w-[68ch] break-words font-sans text-[15px] font-medium leading-relaxed text-text">
                    <span className="num text-muted">{question.ordinal}. </span>
                    <MathText content={question.stem} />
                  </h3>
                  {item && <span className="shrink-0"><Badge tone={item.grading_status === "pending" ? "warning" : item.correct ? "positive" : "negative"}>{item.grading_status === "pending" ? "待人工" : item.correct ? "正确" : "错误"}</Badge></span>}
                </div>
                <QuestionInput
                  type={question.type}
                  options={question.options}
                  value={answers[question.id] ?? ""}
                  onChange={(answer) => setAnswers((old) => ({ ...old, [question.id]: answer }))}
                  disabled={busy || !!result}
                />
                {item && (
                  <AnswerComparison key={`${result?.attempt_id ?? quiz.last_attempt?.id ?? "current"}-${question.id}`} quizId={quiz.id} item={item} isTrueFalse={question.type === "true_false"} canCorrect={question.type === "short_answer" || question.type === "calculation"} />
                )}
                {item && !item.correct && item.grading_status !== "pending" && (
                  <VariantPractice key={`${quiz.id}-${question.id}`} quizId={quiz.id} questionId={question.id} />
                )}
              </div>
            );
          })}
          {!total && <p className="text-sm text-muted">这次没有生成题目，可以重新生成一套。</p>}
        </div>

        {error && <p role="alert" className="mt-3 break-words text-sm text-negative">{error}</p>}

        <div className="mt-4 flex flex-wrap items-center gap-3">
          {!result ? (
            <>
              <Button busy={busy} disabled={!allAnswered} onClick={() => void submit()}>提交判分</Button>
              <span className="text-[13px] text-muted">{allAnswered ? "提交后即可标记本节课完成" : "完成所有题目后可提交"}</span>
            </>
          ) : (
            <>
              <Button variant="secondary" busy={regenerateBusy} onClick={onRegenerate}>再练一套</Button>
              <span className="text-[13px] text-muted">{results.some(item => item.grading_status === "pending") ? "部分题目仍待人工核对。" : result.score < 60 ? "得分低于 60，建议再练一套。" : "判分完成，可以继续标记完成。"}</span>
            </>
          )}
        </div>
      </section>
    </Card>
  );
}
