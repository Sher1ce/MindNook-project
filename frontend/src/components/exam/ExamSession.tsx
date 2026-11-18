// Domain: shared. 服务端考试模式容器：选时长 → 作答（自动保存/倒计时/锁定）→ 封卷结果。
import { useEffect } from "react";
import { Clock3, LockKeyhole } from "lucide-react";
import type { ExamEstimate, Quiz } from "../../api/types";
import { Button } from "../Button";
import { Card } from "../Card";
import { MathText } from "../MathText";
import { QuestionInput } from "../QuestionInput";
import { Skeleton } from "../Skeleton";
import { EXAM_ASK_LOCK_TEXT, formatExamTime } from "./ExamMode";
import { ExamQuestionResult, ExamResultSummary, resultBadge } from "./ExamResultSummary";
import { ExamSetup } from "./ExamSetup";
import { useExamSession, type SaveState } from "./useExamSession";

const SAVE_TEXT: Record<SaveState, string> = { idle: "", saving: "保存中…", saved: "草稿已保存", offline: "网络断开，恢复后自动保存" };

interface Props {
  quiz: Quiz;
  estimate: ExamEstimate;
  onError: (error: unknown) => void;
  /** 作答中（服务端 locks.ask）为 true，由页面汇总到全局锁。 */
  onRunningChange: (running: boolean) => void;
  onSealed: () => void;
  onResumeActive: (quizId: string) => void;
  onFocusQuestion?: (questionId: string) => void;
}

export function ExamSession({ quiz, estimate, onError, onRunningChange, onSealed, onResumeActive, onFocusQuestion }: Props) {
  const s = useExamSession(quiz.id, onError, onSealed);
  const running = s.phase === "running";
  useEffect(() => {
    onRunningChange(running);
    return () => onRunningChange(false);
  }, [running, onRunningChange]);

  if (s.phase === "checking") return <Skeleton />;
  if (s.phase === "setup") {
    return (
      <>
        {s.notice && <p role="status" className="mb-3 text-sm text-muted">{s.notice}</p>}
        <ExamSetup estimate={estimate} questionCount={quiz.questions.length} busy={s.busy} activeConflict={s.activeConflict} onStart={(input) => void s.start(input)} onResumeActive={onResumeActive} />
      </>
    );
  }

  const progress = s.progress;
  const results = new Map((progress?.results ?? []).map((r) => [r.question_id, r]));
  const sealed = s.phase === "sealed";
  const questions = sealed ? quiz.questions : (progress?.questions ?? quiz.questions);
  const answered = questions.filter((q) => (s.answers[q.id] ?? "").trim()).length;
  const urgent = s.remainingSeconds !== null && s.remainingSeconds <= 60;
  const overSuggested = progress?.timing_choice !== "strict" && s.remainingSeconds === null && progress?.time_limit_seconds != null && s.elapsedSeconds > progress.time_limit_seconds;

  function confirmSubmit() {
    const left = questions.length - answered;
    if (left > 0 && !window.confirm(`还有 ${left} 题未作答，交卷后不能再修改，确定交卷？`)) return;
    void s.submit();
  }

  return (
    <>
      {s.notice && <p role="status" className="mb-3 rounded-row border border-line bg-ground p-3 text-sm">{s.notice}</p>}
      {sealed && progress ? (
        <ExamResultSummary progress={progress} busy={s.busy} onReveal={() => void s.reveal()} onRestart={s.restart} />
      ) : (
        <section data-exam-mode="active" aria-label="考试模式" className="mb-4 space-y-2 rounded-panel border border-line bg-ground px-4 py-3">
          <div className="flex min-w-0 flex-wrap items-center justify-between gap-2">
            <p className="flex min-w-0 items-center gap-2 text-sm">
              <Clock3 size={16} aria-hidden="true" className="shrink-0 text-accent" />
              <span className="font-medium">考试模式</span>
              {s.remainingSeconds !== null ? (
                <span role="timer" aria-label="剩余时间" data-exam-timer className={`num tabular-nums ${urgent ? "font-semibold text-negative" : ""}`}>剩余 {formatExamTime(s.remainingSeconds * 1000)}</span>
              ) : (
                <span role="timer" aria-label="已用时" data-exam-timer className="num tabular-nums">已用 {formatExamTime(s.elapsedSeconds * 1000)}{overSuggested ? "（已超出预设时长）" : ""}</span>
              )}
            </p>
            <p className="num text-[13px] text-muted" aria-live="polite">{SAVE_TEXT[s.saveState]}</p>
          </div>
          <p role="status" data-exam-ask-lock className="flex min-w-0 items-center gap-1.5 text-[13px] text-muted">
            <LockKeyhole size={14} aria-hidden="true" className="shrink-0" />
            {EXAM_ASK_LOCK_TEXT} · 交互演示已收起
          </p>
          <div className="num flex justify-between text-sm"><span>共 {questions.length} 题</span><span>已作答 {answered} 题</span></div>
          <progress className="h-2 w-full accent-accent" value={answered} max={Math.max(1, questions.length)} />
        </section>
      )}
      <div className="stagger-list space-y-4">
        {questions.map((q) => {
          const item = results.get(q.id);
          const badge = sealed ? resultBadge(item) : null;
          return (
            <Card key={q.id} id={`question-${q.id}`} onFocusCapture={() => onFocusQuestion?.(q.id)} onClick={() => onFocusQuestion?.(q.id)}>
              <div className="mb-4 flex justify-between gap-2">
                <h2 className="num min-w-0 break-words font-medium">{q.ordinal}. <MathText content={q.stem} /></h2>
                {badge && <span className={`h-fit shrink-0 rounded-row px-2 py-1 text-[13px] ${badge.className}`}>{badge.text}</span>}
              </div>
              {sealed ? (
                <ExamQuestionResult item={item} answer={s.answers[q.id]} />
              ) : (
                <QuestionInput
                  type={(q.type as string) === "fill_blank" ? "short_answer" : (q.type as Quiz["questions"][number]["type"])}
                  options={q.options}
                  value={s.answers[q.id] ?? ""}
                  onChange={(answer) => s.setAnswer(q.id, answer)}
                  disabled={s.busy}
                />
              )}
            </Card>
          );
        })}
      </div>
      {running && (
        <div className="my-5 flex flex-wrap items-center gap-3">
          <Button busy={s.busy} onClick={confirmSubmit}>交卷</Button>
          <span className="text-sm text-muted">可以不答完就交卷，未答题目会标为“未作答”。</span>
        </div>
      )}
    </>
  );
}
