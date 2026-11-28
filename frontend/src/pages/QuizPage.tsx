import { PageHeader } from "../components/PageHeader";
import { useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { ApiError, api, downloadBlob, examApi, onExamAnswersRevealed, type QuizExportFormat } from "../api/client";
import type { Document, ExamEstimate, QuestionType, Quiz, QuizResult, QuizSummary } from "../api/types";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { ConfirmActionDialog } from "../components/ConfirmActionDialog";
import { Skeleton } from "../components/Skeleton";
import { EmptyState } from "../components/EmptyState";
import { DocumentSelect } from "../components/DocumentSelect";
import { AnswerComparison } from "../components/AnswerComparison";
import { VariantPractice } from "../components/VariantPractice";
import { SelfEvalDiagnoseBox } from "../components/SelfEvalDiagnoseBox";
import { MathText } from "../components/MathText";
import { QuestionInput } from "../components/QuestionInput";
import { useToast } from "../components/Toast";
import { useQuickAskRegister } from "../components/quickAsk/QuickAskContext";
import { ExamEntryNotice, ExamStatusBar, examActive, useExamLock } from "../components/exam/ExamMode";
import { ExamSession } from "../components/exam/ExamSession";
const typeLabels: { value: QuestionType; label: string }[] = [
  { value: "single_choice", label: "单选" },
  { value: "true_false", label: "判断" },
  { value: "short_answer", label: "简答" },
  { value: "calculation", label: "计算" },
];
type QuizDifficulty = "easy" | "medium" | "hard";
const quizPresets: { label: string; count: number; difficulty: QuizDifficulty; types: QuestionType[] }[] = [
  { label: "快速小测", count: 5, difficulty: "easy", types: ["single_choice", "true_false"] },
  { label: "标准自测", count: 10, difficulty: "medium", types: ["single_choice", "short_answer"] },
  { label: "考前模拟", count: 15, difficulty: "hard", types: typeLabels.map(({ value }) => value) },
];

function showPrintableQuiz(preview: Window, html: string, title: string) {
  const doc = preview.document;
  doc.title = title;
  doc.body.style.margin = "0";
  const frame = doc.createElement("iframe");
  frame.title = title;
  frame.style.cssText = "display:block;width:100%;height:100vh;border:0";
  frame.setAttribute("sandbox", "allow-same-origin allow-modals");
  const policy = "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'";
  frame.srcdoc = `<!doctype html><meta http-equiv="Content-Security-Policy" content="${policy}">${html.replace(/^<!doctype html>/i, "")}`;
  frame.addEventListener("load", () => frame.contentWindow?.print(), { once: true });
  doc.body.replaceChildren(frame);
}

function QuizExportBar({ quiz, busy, hasResult, checking, needsExamAccess, running }: {
  quiz: Quiz; busy: boolean; hasResult: boolean; checking: boolean; needsExamAccess: boolean; running: boolean;
}) {
  const toast = useToast();
  const [includeAnswers, setIncludeAnswers] = useState(false);
  const [operation, setOperation] = useState<QuizExportFormat | "save" | null>(null);
  const [examRevealed, setExamRevealed] = useState(false);
  const [accessRefresh, setAccessRefresh] = useState(0);
  const canIncludeAnswers = !running && !checking && (needsExamAccess ? examRevealed : hasResult);
  useEffect(() => onExamAnswersRevealed((quizId) => {
    if (quizId === quiz.id) setAccessRefresh((value) => value + 1);
  }), [quiz.id]);
  useEffect(() => {
    setExamRevealed(false);
    setIncludeAnswers(false);
    if (!needsExamAccess || running || checking) return;
    let active = true;
    void examApi.currentExam(quiz.id).then((progress) => {
      if (active) setExamRevealed(progress?.status === "submitted" && Boolean(progress.revealed_at));
    }).catch((error) => { if (active) toast(error); });
    return () => { active = false; };
  }, [accessRefresh, needsExamAccess, running, checking, quiz.id, toast]);

  async function run(action: QuizExportFormat | "save") {
    const withAnswers = canIncludeAnswers && includeAnswers;
    const preview = action === "html" ? window.open("", "_blank") : null;
    if (action === "html" && !preview) {
      toast("打印窗口被拦截，请允许本站打开弹窗后重试。");
      return;
    }
    if (preview) preview.opener = null;
    setOperation(action);
    try {
      if (preview) preview.document.body.textContent = "正在准备打印视图…";
      if (action === "save") {
        const saved = await api.saveQuizToWorkspace(quiz.id, { format: "docx", include_answers: withAnswers });
        toast(`已保存至工作区：${saved.path}`, "success");
      } else {
        const file = await api.exportQuizBlob(quiz.id, action, withAnswers);
        if (preview) {
          const html = await file.blob.text();
          if (!preview.closed) showPrintableQuiz(preview, html, quiz.title);
        } else {
          downloadBlob(file);
        }
      }
    } catch (error) {
      preview?.close();
      toast(error);
    } finally {
      setOperation(null);
    }
  }

  const actions = { docx: "导出 Word (.docx)", html: "打印 / 导出 PDF", md: "导出 Markdown", save: "保存到工作区" };
  const disabled = busy || operation !== null;
  return (
    <Card className="mb-5 space-y-3 print:hidden">
      <h2 className="break-words font-semibold">{quiz.title}</h2>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={includeAnswers && canIncludeAnswers} disabled={disabled || !canIncludeAnswers}
            onChange={(event) => setIncludeAnswers(event.target.checked)} />
          附带答案与解析
        </label>
        {!canIncludeAnswers && <span className="text-sm text-muted">
          {needsExamAccess && !running ? "交卷并查看答案后可导出含答案版" : "提交后可导出含答案版"}
        </span>}
      </div>
      <div role="group" aria-label="试卷导出" className="flex flex-wrap gap-2">
        {(Object.keys(actions) as (keyof typeof actions)[]).map((value) => (
          <Button key={value} variant="secondary" disabled={disabled} busy={operation === value}
            onClick={() => void run(value)}>{actions[value]}</Button>
        ))}
      </div>
    </Card>
  );
}

export function QuizPage({ embedded = false, subjectId }: { embedded?: boolean; subjectId?: string } = {}) {
  const toast = useToast();
  const [params] = useSearchParams();
  const requestedQuiz = params.get("quiz");
  const requestedQuestion = params.get("question");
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
  }
  async function loadQuizByKey(key: string) {
    setBusy(true);
    try {
      const data = await api.quiz(key);
      setQuiz(data);
      setResult(data.last_attempt ?? null);
      setAnswers(data.last_attempt?.answers ?? {});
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
      <PageHeader level={embedded ? "h2" : "h1"} title="自测" description="用练习检验理解，错题自动进入复习队列" overflowActions={<>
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
        <Card className="mb-6">
          <h2 className="font-semibold">生成自测</h2>
          <p className="mb-4 mt-1 text-sm text-muted">选择资料范围与题型，一键生成自测或模拟考卷</p>
          <form
            id="quiz-generation"
            noValidate
            className="space-y-4"
            onSubmit={(e) => {
              e.preventDefault();
              void generate();
            }}
          >
            <div role="group" aria-label="快捷出题预设" className="flex flex-wrap gap-2">
              {quizPresets.map((preset) => (
                <Button key={preset.count} variant="secondary" disabled={busy} onClick={() => {
                  setCount(String(preset.count));
                  setDifficulty(preset.difficulty);
                  setTypes(preset.types);
                }}>
                  {preset.label} · {preset.count} 题
                </Button>
              ))}
            </div>
            <div className="flex flex-wrap items-center gap-x-5 gap-y-3">
              <div className="flex flex-wrap items-center gap-2">
                <label className="flex items-center gap-3 text-sm">
                  题目数量
                  <input
                    type="number"
                    min={1}
                    max={50}
                    step={1}
                    className="num h-9 w-20 rounded-control border-control"
                    value={count}
                    disabled={busy}
                    onChange={(event) => setCount(event.target.value)}
                  />
                </label>
                <div role="group" aria-label="常用题量" className="flex flex-wrap gap-1.5">
                  {[5, 10, 15, 20, 30].map((amount) => (
                    <Button
                      key={amount}
                      variant={count !== "" && Number(count) === amount ? "secondary" : "ghost"}
                      aria-pressed={count !== "" && Number(count) === amount}
                      aria-label={`${amount} 题`}
                      className="num min-w-9 !px-2"
                      disabled={busy}
                      onClick={() => setCount(String(amount))}
                    >
                      {amount}
                    </Button>
                  ))}
                </div>
              </div>
              <label className="flex items-center text-sm">
                难度
                <select
                  className="ml-3 h-9 rounded-control border-control !py-0"
                  value={difficulty}
                  disabled={busy}
                  onChange={(e) => setDifficulty(e.target.value as typeof difficulty)}
                >
                  <option value="easy">易</option>
                  <option value="medium">中</option>
                  <option value="hard">难</option>
                </select>
              </label>
            </div>
            <fieldset disabled={busy}>
              <legend className="mb-2 text-sm">题型（可多选）</legend>
              <div className="flex gap-4">
                {typeLabels.map((t) => (
                  <label key={t.value} className="flex items-center gap-2 text-sm">
                    <input
                      type="checkbox"
                      checked={types.includes(t.value)}
                      onChange={(e) => setTypes((old) => (e.target.checked ? [...old, t.value] : old.filter((v) => v !== t.value)))}
                    />
                    {t.label}
                  </label>
                ))}
              </div>
            </fieldset>
            <DocumentSelect documents={documents} value={scope} onChange={setScope} disabled={busy} />
            <ExamEntryNotice />
            <Button type="submit" busy={busy} disabled={!types.length}>
              {busy ? "生成中…" : "立即生成自测题"}
            </Button>
          </form>
        </Card>
      ) : (
        <>
          <QuizExportBar key={quiz.id} quiz={quiz} busy={busy} hasResult={Boolean(result)}
            checking={examEstimate === undefined && !result} needsExamAccess={serverExam || quiz.activity_kind === "summative"}
            running={examRunning} />
          {result ? (
            <Card className="mb-5 text-center">
              <p className="text-sm text-muted">本次自测得分</p>
              <p className="num my-3 text-[32px] font-normal text-text">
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
                <progress className="h-2 w-full accent-accent" value={completed} max={questions.length} />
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
                    <h2 className="num min-w-0 break-words font-medium">
                      {q.ordinal}. <MathText content={q.stem} />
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
                    <AnswerComparison key={`${result?.attempt_id ?? quiz.last_attempt?.id ?? "current"}-${q.id}`} quizId={quiz.id} item={item} canCorrect={q.type === "short_answer" || q.type === "calculation"} />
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
        <div className="stagger-list space-y-2">
          {history.map((item) => (
            <Card key={item.id} className="flex items-center justify-between gap-3">
              <div className="min-w-0">
                <p className="font-medium">{item.title}</p>
                <p className="num mt-1 text-[13px] text-muted">
                  {new Date(item.created_at).toLocaleString("zh-CN")} · {item.question_count} 题 ·{" "}
                  {item.last_score === null ? "未提交" : `${item.last_score} 分`}
                </p>
              </div>
              <Button variant="secondary" className="shrink-0 whitespace-nowrap" disabled={busy || examRunning} onClick={() => open(item.id)}>
                查看
              </Button>
            </Card>
          ))}
        </div>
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
