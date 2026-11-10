import { useState } from "react";
import { Link, useLocation, useParams } from "react-router-dom";
import { ArrowLeft, ArrowRight, RefreshCw } from "lucide-react";
import { Button } from "../components/Button";
import { Modal } from "../components/Modal";
import { Skeleton } from "../components/Skeleton";
import { SummarizerPanel } from "../components/learning/SummarizerPanel";
import { AnswerComposer } from "../components/teaching/AnswerComposer";
import { PhaseProgress } from "../components/teaching/PhaseProgress";
import { SessionSummary } from "../components/teaching/SessionSummary";
import { SessionTimeline } from "../components/teaching/SessionTimeline";
import { TaskCard } from "../components/teaching/TaskCard";
import { phaseLabel, record } from "../components/teaching/api";
import { useTeachingSession } from "../components/teaching/useTeachingSession";

export function TeachingSessionPage() {
  const { sessionId = "" } = useParams<{ sessionId: string }>();
  const location = useLocation();
  const session = useTeachingSession(sessionId, record(record(location.state).teachingSession));
  const { state, loading, busy, error, pending, timelineWarning } = session;
  const [confirm, setConfirm] = useState<"reveal" | "finish" | null>(null);
  const [summarizer, setSummarizer] = useState(false);
  const back = state.context.subjectId ? `/learning/${encodeURIComponent(state.context.subjectId)}` : "/subjects";

  return <div className="min-w-0 space-y-5" aria-busy={loading || Boolean(busy)}>
    <header className="flex flex-wrap items-start justify-between gap-4">
      <div className="min-w-0">
        <Link to={back} className="mb-2 inline-flex min-h-11 items-center gap-2 text-sm text-muted hover:text-text"><ArrowLeft size={16} aria-hidden="true" />返回学习</Link>
        <h1 className="text-2xl">教学会话</h1>
        <p className="mt-2 break-words text-sm text-muted">{state.context.title || "围绕一个目标，一步步说清思路。"}</p>
      </div>
      <div className="flex flex-wrap gap-2 sm:pt-3">
        <Button className="min-h-11" variant="ghost" disabled={loading || Boolean(busy)} onClick={session.reload}><RefreshCw size={16} aria-hidden="true" />同步会话</Button>
        {!state.finished && <Button className="min-h-11" variant="secondary" disabled={loading || Boolean(busy)} onClick={() => setConfirm("finish")}>结束学习</Button>}
      </div>
    </header>
    {loading && !state.question && !state.finished ? <Skeleton rows={3} rowClassName="h-40" label="正在恢复教学会话" /> : <>
      {loading && <p role="status" className="text-sm text-muted">正在同步会话…</p>}
      <PhaseProgress phase={state.phase} finished={state.finished} turns={state.turns} />
      {error && <div role="alert" className="rounded-row border border-line bg-ground p-4">
        <p className="break-words text-sm leading-6 text-negative">{error}</p>
        <p className="mt-1 text-sm text-muted">输入会保留。若请求已在服务端完成，请先同步会话。</p>
        <Button className="mt-3 min-h-11" variant="secondary" disabled={Boolean(busy)} onClick={session.reload}>重新同步</Button>
      </div>}
      <div className="grid min-w-0 items-start gap-5 lg:grid-cols-[240px_minmax(0,1fr)]">
        <div className="order-2 min-w-0 lg:order-1"><SessionTimeline turns={state.turns} warning={timelineWarning} /></div>
        <div className="order-1 min-w-0 space-y-4 lg:order-2">
          {state.finished ? <SessionSummary summary={state.summary} canSummarize={Boolean(state.context.subjectId)} onSummarize={() => setSummarizer(true)} /> : <>
            <TaskCard question={state.question} phase={state.phase} feedback={state.feedback} hints={state.hints} hintLevel={state.hintLevel} revealed={state.revealed} explanation={state.explanation} busy={loading || Boolean(busy)} onReveal={() => setConfirm("reveal")} onReload={session.reload} />
            {pending && <div className="flex flex-wrap items-center justify-between gap-3 rounded-row border border-line bg-ground p-4">
              <p className="text-sm text-muted">{state.feedback?.verdict === "independent" ? "这一题已独立完成，继续下一阶段。" : "反馈已记录，可以继续下一任务。"}</p>
              <Button className="min-h-11" busy={busy === "advance"} disabled={loading || Boolean(busy)} onClick={() => void session.advance()}>进入{phaseLabel(pending.phase)}阶段<ArrowRight size={16} aria-hidden="true" /></Button>
            </div>}
            {state.question && <AnswerComposer key={state.question.id} question={state.question} busy={busy === "answer"} disabled={!session.restored || loading || Boolean(busy) || Boolean(pending)} onSubmit={session.answer} />}
          </>}
        </div>
      </div>
    </>}
    {confirm && <Modal compact title={confirm === "reveal" ? "确认查看解析？" : "结束本次学习？"} onClose={() => { if (!busy) setConfirm(null); }}>
      <p className="text-base leading-7">{confirm === "reveal" ? "看过后本题不算独立掌握" : "结束后会生成本次小结，也可以让归纳师整理学习内容。"}</p>
      {confirm === "reveal" && <p className="mt-2 text-sm leading-6 text-muted">可以先回到题目，再根据提示试一次。</p>}
      <div className="mt-5 flex flex-wrap gap-2">
        <Button className="min-h-11" busy={Boolean(busy)} onClick={async () => {
          if (await (confirm === "reveal" ? session.reveal() : session.finish())) setConfirm(null);
        }}>{confirm === "reveal" ? "确认查看解析" : "结束并查看小结"}</Button>
        <Button className="min-h-11" variant="secondary" disabled={Boolean(busy)} onClick={() => setConfirm(null)}>继续思考</Button>
      </div>
      {error && <p role="alert" className="mt-3 text-sm text-negative">{error}</p>}
    </Modal>}
    {summarizer && state.context.subjectId && <SummarizerPanel subjectId={state.context.subjectId} since={state.context.since || undefined} onClose={() => setSummarizer(false)} />}
  </div>;
}
