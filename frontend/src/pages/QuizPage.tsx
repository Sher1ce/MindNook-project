import { RetestFeedback } from "../components/review/RetestFeedback";
import { PageHeader } from "../components/PageHeader";
import { useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { ApiError, api, examApi } from "../api/client";
import type { Document, ExamEstimate, QuestionType, Quiz, QuizResult, QuizSummary } from "../api/types";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { ProgressBar } from "../components/ProgressBar";
import { ConfirmActionDialog } from "../components/ConfirmActionDialog";
import { Skeleton } from "../components/Skeleton";
import { EmptyState } from "../components/EmptyState";
import { AnswerComparison } from "../components/AnswerComparison";
import { VariantPractice } from "../components/VariantPractice";
import { SelfEvalDiagnoseBox } from "../components/SelfEvalDiagnoseBox";
import { MathText } from "../components/MathText";
import { QuestionInput } from "../components/QuestionInput";
import { useToast } from "../components/Toast";
import { useQuickAskRegister } from "../components/quickAsk/QuickAskContext";
import { ExamStatusBar, examActive, useExamLock } from "../components/exam/ExamMode";
import { ExamSession } from "../components/exam/ExamSession";
import { QuizExportBar } from "../components/quiz/QuizExportBar";
import { QuizGenerationForm, type QuizDifficulty } from "../components/quiz/QuizGenerationForm";

export function QuizPage({ embedded = false, subjectId }: { embedded?: boolean; subjectId?: string } = {}) {
  const toast = useToast();
  const [params, setParams] = useSearchParams();
  const requestedQuiz = params.get("quiz");
  const requestedQuestion = params.get("question");
  const clearQuizParams = useCallback(() => {
    if (!params.has("quiz") && !params.has("question")) return;
    const next = new URLSearchParams(params);
    next.delete("quiz");
    next.delete("question");
    setParams(next, { replace: true });
  }, [params, setParams]);
  const [documents, setDocuments] = useState<Document[]>([]);
  const [scope, setScope] = useState<string[]>([]);
  const [count, setCount] = useState("10");
  const [types, setTypes] = useState<QuestionType[]>(["single_choice"]);
  const [difficulty, setDifficulty] = useState<QuizDifficulty>("medium");
  const [history, setHistory] = useState<QuizSummary[]>([]);
  const [quiz, setQuiz] = useState<Quiz | null>(null);
  useEffect(() => {
    if (quiz?.id === requestedQuiz && requestedQuestion) {
      document.getElementById(`question-${requestedQuestion}`)?.scrollIntoView({ block: "center" });
    }
  }, [quiz?.id, requestedQuiz, requestedQuestion]);
  const startedAt = useRef(Date.now());
  useEffect(() => { startedAt.current = Date.now(); }, [quiz?.id]);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [result, setResult] = useState<QuizResult | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [pendingConfirm, setPendingConfirm] = useState<{ kind: "open"; key: string } | { kind: "exit" } | null>(null);
  const [historyError, setHistoryError] = useState(false);
  const [focusedQuestion, setFocusedQuestion] = useState<string | null>(null);
  // D1：summative 未开考时后端不返回 questions，所有访问统一走这个兜底数组。
  const questions = quiz?.questions ?? [];
  const currentQuestion = questions.find((question) => question.id === focusedQuestion)
    ?? questions.find((question) => !answers[question.id]?.trim()) ?? questions[0];
  // 考试模式：载入题目且未提交时计时并锁定问答/交互附件；提交、返回出题或离开页面即解锁。
  // 服务端考试模式：estimate 为 undefined=探测中，null=后端未启用（降级为原有提交流程）。
  const [examProbe, setExamProbe] = useState<{ quizId: string; estimate: ExamEstimate | null } | null>(null);
  const [examRunning, setExamRunning] = useState(false);
  const examEstimate = quiz && examProbe?.quizId === quiz.id ? examProbe.estimate : undefined;
  const serverExam = Boolean(quiz) && !result && Boolean(examEstimate);
  const answering = examActive(Boolean(quiz), Boolean(result)) && examEstimate === null;
  const [examElapsedMs, setExamElapsedMs] = useState(0);
  useExamLock(answering || examRunning);
  useEffect(() => {
    if (!quiz || result) return;
    let alive = true;
    const quizId = quiz.id;
    void examApi.examEstimate(quizId).then((estimate) => { if (alive) setExamProbe({ quizId, estimate }); }).catch((error) => {
      if (!alive) return;
      if (!(error instanceof ApiError && error.status === 404)) toast(error);
      setExamProbe({ quizId, estimate: null });
    });
    return () => { alive = false; };
  }, [quiz?.id, Boolean(result), toast]); // eslint-disable-line react-hooks/exhaustive-deps
  // 进入页面时恢复进行中的考试（刷新 / 换设备后继续）。
  useEffect(() => {
    if (requestedQuiz) return;
    let alive = true;
    void examApi.activeExam().then(async (active) => {
      if (!active || !alive) return;
      const data = await api.quiz(active.quiz_id);
      if (alive) { setQuiz(data); setResult(null); setAnswers({}); }
    }).catch(() => undefined);
    return () => { alive = false; };
  }, [requestedQuiz]);
  async function resumeExam(quizId: string) {
    setBusy(true);
    try {
      const data = await api.quiz(quizId);
      setQuiz(data);
      setResult(null);
      setAnswers({});
    } catch (error) {
      toast(error);
    } finally {
      setBusy(false);
    }
  }
  useEffect(() => {
    if (!answering) {
      setExamElapsedMs(0);
      return;
    }
    const began = Date.now();
    setExamElapsedMs(0);
    const timer = window.setInterval(() => setExamElapsedMs(Date.now() - began), 1000);
    return () => window.clearInterval(timer);
  }, [answering, quiz?.id]);
  useQuickAskRegister(currentQuestion ? {
    question_id: currentQuestion.id,
    subject_id: currentQuestion.subject_id ?? undefined,
    label: `自测第 ${currentQuestion.ordinal} 题`,
  } : null);
  const loadHistory = useCallback(async () => {
    setLoading(true);
    try {
      const rows = await api.quizzes(subjectId);
      setHistory(rows);
      setHistoryError(false);
    } catch (error) {
      toast(error);
      setHistoryError(true);
    } finally {
      setLoading(false);
    }
  }, [toast, subjectId]);
  useEffect(() => {
    api.listDocuments({ subjectId }).then(rows => { setDocuments(rows); if (subjectId) setScope(rows.filter(d => d.status === "ready").map(d => d.id)); }).catch(toast);
    void loadHistory();
  }, [loadHistory, toast, subjectId]);
  useEffect(() => {
    if (!requestedQuiz) return;
    let active = true;
    setBusy(true);
    void api.quiz(requestedQuiz).then(data => {
      if (active) { setQuiz(data); setResult(data.last_attempt ?? null); setAnswers(data.last_attempt?.answers ?? {}); }
    }).catch(error => { if (active) toast(error); }).finally(() => { if (active) setBusy(false); });
    return () => { active = false; };
  }, [requestedQuiz, toast]);
  async function generate() {
    const requestedCount = Number(count);
    if (!count || !Number.isFinite(requestedCount)) {
      toast("请输入 1 到 50 之间的题目数量。");
      return;
    }
    const questionCount = Math.min(50, Math.max(1, Math.trunc(requestedCount)));
    setCount(String(questionCount));
    setBusy(true);
    try {
      const data = await api.generateQuiz(scope, questionCount, types, difficulty);
      setQuiz(data);
      setResult(null);
      setAnswers({});
      clearQuizParams();
      await loadHistory();
    } catch (error) {
      toast(error);
    } finally {
      setBusy(false);
    }
  }
  function resetQuiz() {
    setQuiz(null);
    setResult(null);
    setAnswers({});
    clearQuizParams();
  }
  async function loadQuizByKey(key: string) {
    setBusy(true);
    try {
      const data = await api.quiz(key);
      setQuiz(data);
      setResult(data.last_attempt ?? null);
      setAnswers(data.last_attempt?.answers ?? {});
      if (params.get("quiz") !== key || params.has("question")) {
        const next = new URLSearchParams(params);
        next.set("quiz", key);
        next.delete("question");
        setParams(next, { replace: true });
      }
    } catch (error) {
      toast(error);
      throw error;
    } finally {
      setBusy(false);
    }
  }
  function open(key: string) {
    if (quiz && !result && Object.values(answers).some(Boolean)) {
      setPendingConfirm({ kind: "open", key });
      return;
    }
    void loadQuizByKey(key).catch(() => undefined);
  }
  async function submit() {
    if (!quiz) return;
    setBusy(true);
    try {
      setResult(
        await api.submitQuiz(
          quiz.id,
          questions.map((q) => ({ question_id: q.id, answer: answers[q.id] ?? "", duration_ms: Math.max(0, Date.now() - startedAt.current) })),
        ),
      );
      await loadHistory();
    } catch (error) {
      toast(error);
    } finally {
      setBusy(false);
    }
  }
  const completed = questions.filter((q) => answers[q.id]?.trim()).length ?? 0;
  return (
    <>
      <PageHeader level={embedded ? "h2" : "h1"} backTo={embedded ? undefined : "/"} title="自测" description="用练习检验理解，错题自动进入复习队列" overflowActions={<>
{quiz && (
          <Button
            variant="secondary"
            disabled={busy || examRunning}
            onClick={() => {
              if (result) {
                resetQuiz();
              } else {
                setPendingConfirm({ kind: "exit" });
              }
            }}
          >
            返回出题
          </Button>
        )}
      </>} />
      {!quiz ? (
        <QuizGenerationForm
          documents={documents}
          scope={scope}
          count={count}
          types={types}
          difficulty={difficulty}
          busy={busy}
          setScope={setScope}
          setCount={setCount}
          setTypes={setTypes}
          setDifficulty={setDifficulty}
          generate={generate}
        />
      ) : (
        <>
          <QuizExportBar key={quiz.id} quiz={quiz} busy={busy} hasResult={Boolean(result)}
            checking={examEstimate === undefined && !result} needsExamAccess={serverExam || quiz.activity_kind === "summative"}
            running={examRunning} />
          {result ? (
            <Card className="mb-5 text-center">
            <RetestFeedback result={result} />
              <p className="text-sm text-muted">本次自测得分</p>
              <p className={`num my-3 text-[32px] font-normal tabular-nums ${
                result.results.length > 0 && result.results.every(item => item.grading_status === "pending")
                  ? "text-amber"
                  : result.score >= 80
                    ? "text-jade"
                    : result.score >= 60
                      ? "text-accent"
                      : "text-cinnabar"
              }`}>
                {result.results.length > 0 && result.results.every(item => item.grading_status === "pending") ? "待人工判分" : <>{result.score}<span className="ml-2 text-lg">分</span></>}
              </p>
              <p className="num text-sm text-muted">
                {result.correct_count === null ? "该历史记录仅保留总分，未保存作答明细与解析" : `答对 ${result.correct_count} / ${result.total} 题`}
              </p>
              {result.results.some(item => item.grading_status === "pending") && <p className="mt-2 text-sm text-muted">另有 {result.results.filter(item => item.grading_status === "pending").length} 题待人工判分，未计入总分</p>}
            </Card>
          ) : serverExam || examEstimate === undefined ? null : (
            <>
              <ExamStatusBar elapsedMs={examElapsedMs} />
              <div className="mb-5">
                <div className="mb-2 flex justify-between text-sm">
                  <span className="num">
                    第 {Math.min(completed + 1, questions.length)} / {questions.length} 题
                  </span>
                  <span className="num">已作答 {completed} 题</span>
                </div>
                <ProgressBar
                  value={questions.length ? (completed / questions.length) * 100 : 0}
                  tone={questions.length > 0 && completed === questions.length ? "jade" : "accent"}
                  label="答题进度"
                />
              </div>
            </>
          )}
          {examEstimate === undefined && !result ? <Skeleton /> : serverExam && examEstimate ? (
            <ExamSession
              key={quiz.id}
              quiz={quiz}
              estimate={examEstimate}
              onError={toast}
              onRunningChange={setExamRunning}
              onSealed={() => void loadHistory()}
              onResumeActive={(id) => void resumeExam(id)}
              onFocusQuestion={setFocusedQuestion}
            />
          ) : (<>
          <div className="stagger-list space-y-4">
            {questions.map((q) => {
              const item = result?.results.find((r) => r.question_id === q.id);
              return (
                <Card key={q.id} id={`question-${q.id}`} onFocusCapture={() => setFocusedQuestion(q.id)} onClick={() => setFocusedQuestion(q.id)}>
                  <div className="mb-4 flex justify-between gap-2">
                    <h2 className="min-w-0 max-w-[68ch] break-words font-sans text-[15px] font-medium leading-relaxed text-text">
                      <span className="num text-muted">{q.ordinal}. </span>
                      <MathText content={q.stem} />
                    </h2>
                    <span className={`h-fit shrink-0 rounded-row px-2 py-1 text-[13px] ${item?.grading_status === "pending" ? "badge-warning" : item?.correct ? "badge-positive" : item ? "badge-negative" : ""}`}>
                      {item ? (item.grading_status === "pending" ? "待人工" : item.correct ? "✓ 正确" : "✕ 错误") : ""}
                    </span>
                  </div>
                  <QuestionInput
                    type={q.type}
                    options={q.options}
                    value={answers[q.id] ?? ""}
                    onChange={(answer) => setAnswers((old) => ({ ...old, [q.id]: answer }))}
                    disabled={busy || !!result}
                  />
                  {item && (
                    <AnswerComparison key={`${result?.attempt_id ?? quiz.last_attempt?.id ?? "current"}-${q.id}`} quizId={quiz.id} item={item} isTrueFalse={q.type === "true_false"} canCorrect={q.type === "short_answer" || q.type === "calculation"} />
                  )}
                  {item && !item.correct && item.grading_status !== "pending" && (
                    <VariantPractice key={`${quiz.id}-${q.id}`} quizId={quiz.id} questionId={q.id} />
                  )}
                  {item && item.grading_status !== "pending" && (
                    <SelfEvalDiagnoseBox
                      key={`self-eval-${quiz.id}-${q.id}`}
                      questionId={q.id}
                      subjectId={q.subject_id}
                      chapterId={q.chapter_id}
                      stem={q.stem}
                      studentAnswer={answers[q.id] ?? ""}
                      correct={Boolean(item.correct)}
                    />
                  )}
                </Card>
              );
            })}
          </div>
          {!result && (
            <div className="my-5 flex items-center gap-3">
              <Button busy={busy} disabled={completed !== questions.length || !questions.length} onClick={() => void submit()}>
                提交答案
              </Button>
              <span className="text-sm text-muted">完成所有题目后提交</span>
            </div>
          )}
          </>)}
        </>
      )}
      <div className="mb-3 mt-8 flex items-center justify-between">
        <h2 className="font-semibold">历史自测</h2>
        <Button variant="secondary" disabled={loading || busy} onClick={() => void loadHistory()}>
          刷新
        </Button>
      </div>
      {loading ? (
        <Skeleton />
      ) : historyError ? (
        <EmptyState title="历史加载失败" action={<Button variant="secondary" onClick={() => void loadHistory()}>重试</Button>} />
      ) : history.length ? (
        <ul className="stagger-list list-hairline">
          {history.map((item) => (
            <li key={item.id} className="list-hairline-row flex items-center justify-between gap-3 px-2 py-3.5">
              <div className="min-w-0">
                <p className="truncate font-medium text-text">{item.title}</p>
                <p className="num mt-0.5 text-[13px] tabular-nums text-muted">
                  {new Date(item.created_at).toLocaleString("zh-CN")} · {item.question_count} 题 ·{" "}
                  <span className={
                    item.last_score === null
                      ? "text-muted"
                      : item.last_score >= 80
                        ? "font-medium text-jade"
                        : item.last_score >= 60
                          ? "font-medium text-accent"
                          : "font-medium text-cinnabar"
                  }>
                    {item.last_score === null ? "未提交" : `${item.last_score} 分`}
                  </span>
                </p>
              </div>
              <Button variant="secondary" className="shrink-0 whitespace-nowrap" disabled={busy || examRunning} onClick={() => open(item.id)}>
                查看
              </Button>
            </li>
          ))}
        </ul>
      ) : (
        <EmptyState
          title="还没有自测记录"
          action={
            <Button
              variant="secondary"
              onClick={() => {
                setQuiz(null);
                window.scrollTo({ top: 0, behavior: "smooth" });
              }}
            >
              开始出题
            </Button>
          }
        />
      )}
      {pendingConfirm && (
        <ConfirmActionDialog
          title={pendingConfirm.kind === "open" ? "切换自测记录" : "结束本次答题"}
          confirmLabel={pendingConfirm.kind === "open" ? "继续查看" : "确定结束"}
          description={pendingConfirm.kind === "open"
            ? "离开后本次未提交的答案将丢失，是否继续？"
            : "确定结束本次答题？未提交答案将丢失。"}
          onClose={() => setPendingConfirm(null)}
          onConfirm={async () => {
            if (pendingConfirm.kind === "open") {
              await loadQuizByKey(pendingConfirm.key);
            } else {
              resetQuiz();
            }
          }}
        />
      )}
    </>
  );
}
