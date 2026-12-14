// Domain: shared. 服务端考试模式容器：选时长 → 作答（粘性顶栏/自动保存/锁定/底部交卷栏）→ 封卷结果。
import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { LockKeyhole } from "lucide-react";
import type { ExamEstimate, Quiz } from "../../api/types";
import { Button } from "../Button";
import { Card } from "../Card";
import { ConfirmActionDialog } from "../ConfirmActionDialog";
import { MathText } from "../MathText";
import { QuestionInput } from "../QuestionInput";
import { Skeleton } from "../Skeleton";
import { EXAM_ASK_LOCK_TEXT } from "./ExamMode";
import { ExamResultList, ExamResultSummary } from "./ExamResultSummary";
import { ExamRunningBar } from "./ExamRunningBar";
import { ExamSetup } from "./ExamSetup";
import { useExamSession } from "./useExamSession";

type InputType = Quiz["questions"][number]["type"];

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

function useMobile(): boolean {
  const [mobile, setMobile] = useState(() => typeof window !== "undefined" && window.matchMedia("(max-width: 767px)").matches);
  useEffect(() => {
    const query = window.matchMedia("(max-width: 767px)");
    const sync = () => setMobile(query.matches);
    sync();
    query.addEventListener("change", sync);
    return () => query.removeEventListener("change", sync);
  }, []);
  return mobile;
}

export function ExamSession({ quiz, estimate, onError, onRunningChange, onSealed, onResumeActive, onFocusQuestion }: Props) {
  const s = useExamSession(quiz.id, onError, onSealed);
  const mobile = useMobile();
  const [confirmSubmitOpen, setConfirmSubmitOpen] = useState(false);
  const running = s.phase === "running";
  useEffect(() => {
    if (!running) setConfirmSubmitOpen(false);
    onRunningChange(running);
    return () => onRunningChange(false);
  }, [running, onRunningChange]);

  if (s.phase === "checking") return <Skeleton />;
  const notice = s.notice && <p role="status" className="mb-3 rounded-row border border-line bg-ground p-3 text-sm">{s.notice}</p>;
  if (s.phase === "setup") {
    return (
      <>
        {notice}
        <ExamSetup
          estimate={estimate}
          questionCount={quiz.question_count ?? quiz.questions.length}
          busy={s.busy}
          activeConflict={s.activeConflict}
          onStart={(input) => void s.start(input)}
          onResumeActive={onResumeActive}
        />
      </>
    );
  }

  const progress = s.progress;
  // D1：summative 刷新后 quiz.questions 可能为空，题面以服务端快照为准。
  const questions = progress?.questions ?? quiz.questions ?? [];
  if (s.phase === "sealed" && progress) {
    return (
      <>
        {notice}
        <ExamResultSummary progress={progress} busy={s.busy} onReveal={() => void s.reveal()} onRestart={s.restart} />
        <ExamResultList progress={progress} questions={questions} answers={s.answers} />
      </>
    );
  }

  const answered = questions.filter((q) => (s.answers[q.id] ?? "").trim()).length;
  const left = questions.length - answered;
  const overPreset = progress?.mode !== "strict" && s.remainingSeconds === null && progress?.time_limit_seconds != null && s.elapsedSeconds > progress.time_limit_seconds;

  function confirmSubmit() {
    if (left > 0) {
      setConfirmSubmitOpen(true);
      return;
    }
    void s.submit();
  }

  const submitButton = <Button busy={s.busy} onClick={confirmSubmit}>交卷 · 已答 {answered}/{questions.length}</Button>;

  return (
    <>
      {notice}
      <ExamRunningBar
        remainingSeconds={s.remainingSeconds}
        elapsedSeconds={s.elapsedSeconds}
        overPreset={overPreset}
        saveState={s.saveState}
        onRetrySave={s.retrySave}
        questions={questions}
        answers={s.answers}
      />
      <p role="status" data-exam-ask-lock className="mb-4 flex min-w-0 items-center gap-1.5 text-[13px] text-muted">
        <LockKeyhole size={14} aria-hidden="true" className="shrink-0" />
        {EXAM_ASK_LOCK_TEXT} · 交互演示已收起
      </p>
      <div className="space-y-4">
        {questions.map((q) => (
          <Card key={q.id} id={`question-${q.id}`} className="scroll-mt-44 md:scroll-mt-36" onFocusCapture={() => onFocusQuestion?.(q.id)} onClick={() => onFocusQuestion?.(q.id)}>
            <h2 className="mb-4 min-w-0 max-w-[68ch] break-words font-sans text-[15px] font-medium leading-relaxed text-text"><span className="num text-muted">{q.ordinal}. </span><MathText content={q.stem} /></h2>
            <QuestionInput
              type={(q.type as string) === "fill_blank" ? "short_answer" : (q.type as InputType)}
              options={q.options}
              value={s.answers[q.id] ?? ""}
              onChange={(answer) => s.setAnswer(q.id, answer)}
              disabled={s.busy}
            />
          </Card>
        ))}
      </div>
      {mobile ? (
        createPortal(<div className="page-primary-mobile" data-exam-submit-bar>{submitButton}</div>, document.body)
      ) : (
        <div data-exam-submit-bar className="sticky bottom-4 z-10 mt-5 flex min-w-0 flex-wrap items-center gap-3 rounded-panel border border-line bg-ground px-4 py-3">
          {submitButton}
          <span className="min-w-0 text-[13px] text-muted">可以不答完就交卷，未答题目记为“未作答”，不算错题。</span>
        </div>
      )}
      {confirmSubmitOpen && (
        <ConfirmActionDialog
          title="确认交卷"
          confirmLabel="确认交卷"
          danger={false}
          description={`还有 ${left} 题未作答，交卷后不能再修改，确定交卷？`}
          onClose={() => setConfirmSubmitOpen(false)}
          onConfirm={() => s.submit()}
        />
      )}
    </>
  );
}
