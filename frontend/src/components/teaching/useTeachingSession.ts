import { useCallback, useEffect, useRef, useState } from "react";
import {
  feedback, hints, isFinished, level, mergeHints, question, readContext, record, saveContext, teachingApi, text, turns,
  type Data, type Feedback, type Hint, type TeachingContext, type TeachingQuestion, type TeachingTurn,
} from "./api";

interface SessionState {
  phase: string; question: TeachingQuestion | null; hints: Hint[]; hintLevel: number;
  revealed: boolean; explanation: string; feedback: Feedback | null; turns: TeachingTurn[];
  finished: boolean; summary: unknown; context: TeachingContext;
}
interface PendingTask { phase: string; question: TeachingQuestion | null }
const message = (cause: unknown) => cause instanceof Error ? cause.message : "请求未完成，请重试。";

export function useTeachingSession(id: string, initial: Data) {
  const [state, setState] = useState<SessionState>(() => ({
    phase: text(initial.phase), question: question(initial.question), hints: [], hintLevel: 0,
    revealed: false, explanation: "", feedback: null, turns: [], finished: false, summary: null, context: readContext(id),
  }));
  const [loading, setLoading] = useState(true);
  const [restored, setRestored] = useState(false);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [timelineWarning, setTimelineWarning] = useState("");
  const [pending, setPending] = useState<PendingTask | null>(null);
  const [loadKey, setLoadKey] = useState(0);
  const mounted = useRef(true);
  const actionLock = useRef(false);
  const timelineVersion = useRef(0);
  const restoreVersion = useRef(0);
  const stateRef = useRef(state);
  stateRef.current = state;

  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);

  const restore = useCallback(async () => {
    const version = ++restoreVersion.current;
    setRestored(false);
    ++timelineVersion.current;
    const [resumed, detail] = await Promise.allSettled([teachingApi.resume(id), teachingApi.get(id)]);
    if (!mounted.current || version !== restoreVersion.current) return;
    if (resumed.status === "rejected" && detail.status === "rejected") throw resumed.reason;
    const r = resumed.status === "fulfilled" ? record(resumed.value) : {};
    const d = detail.status === "fulfilled" ? record(detail.value) : {};
    const s = Object.keys(record(d.session)).length ? record(d.session) : d;
    const history = turns(d.turns);
    const stored = readContext(id);
    const context: TeachingContext = {
      subjectId: text(s.subject_id) || stored.subjectId,
      blockId: text(s.block_id) || stored.blockId,
      title: text(s.title ?? s.block_title ?? s.goal) || stored.title,
      since: text(s.created_at) || stored.since,
    };
    saveContext(id, context);
    // A null last_question means the server intentionally has no active question.
    const questionSource = [
      ...["last_question", "question"].map(key => ({ obj: r, key })),
      ...["last_question", "current_question", "question"].map(key => ({ obj: s, key })),
    ].find(({ obj, key }) => key in obj);
    let active = question(questionSource ? questionSource.obj[questionSource.key] : undefined);
    const serverHasQuestion = [r, s].some(obj => ["last_question", "current_question", "question"].some(key => key in obj));
    if (!active && !serverHasQuestion) {
      for (const turn of [...history].reverse()) {
        const p = record(turn.payload);
        active = question(p.next_question ?? p.question ?? (turn.kind === "question" ? p : null));
        if (active) break;
      }
      active ??= stateRef.current.question;
    }
    let currentHints: Hint[] = [];
    let currentFeedback: Feedback | null = null;
    let explanation = "";
    let revealed = false;
    let start = 0;
    history.forEach((turn, index) => {
      const p = record(turn.payload);
      const q = question(p.next_question ?? p.question ?? (turn.kind === "question" ? p : null));
      if (active && q?.id === active.id) start = index + (p.next_question ? 1 : 0);
    });
    for (const turn of history.slice(start)) {
      const p = record(turn.payload);
      const q = question(p.next_question ?? p.question ?? (turn.kind === "question" ? p : null));
      if (p.question_id && active && text(p.question_id) !== active.id) continue;
      // Stop previous-question feedback from leaking into the restored task.
      if (q && active && q.id !== active.id) continue;
      currentHints = mergeHints(currentHints, hints(p));
      if (p.verdict) currentFeedback = feedback(p);
      if (turn.kind === "reveal") { revealed = true; explanation = text(p.explanation ?? turn.payload); }
    }
    currentHints = mergeHints(currentHints, hints(r));
    const hintLevel = level(r.hint_level ?? s.hint_level ?? currentHints.at(-1)?.level);
    revealed = typeof r.reveal_used === "boolean" ? r.reveal_used : typeof s.reveal_used === "boolean" ? s.reveal_used : revealed;
    if (currentFeedback?.verdict === "independent" && (hintLevel > 0 || revealed)) currentFeedback.verdict = "dependent";
    const phase = text(r.phase ?? s.phase) || stateRef.current.phase;
    const finished = isFinished(phase) || isFinished(r.status) || isFinished(s.status) || s.finished === true;
    setState(previous => ({
      ...previous, phase, question: active, context, hintLevel, hints: currentHints,
      revealed, explanation, feedback: currentFeedback, turns: detail.status === "fulfilled" ? history : previous.turns,
      finished, summary: s.summary ?? d.summary ?? [...history].reverse().map(t => record(t.payload).summary).find(value => value != null) ?? null,
    }));
    setPending(null);
    setTimelineWarning(detail.status === "rejected" ? "时间线暂未同步，当前任务已恢复。可稍后同步会话。" : resumed.status === "rejected" ? "恢复接口暂未可用，已读取会话记录；请同步后再继续。" : "");
    if (resumed.status === "rejected") throw resumed.reason;
    setRestored(true);
  }, [id]);

  useEffect(() => {
    let live = true;
    setLoading(true); setError("");
    void restore().catch(cause => { if (live) setError(message(cause)); }).finally(() => { if (live) setLoading(false); });
    return () => { live = false; };
  }, [restore, loadKey]);

  async function syncTimeline() {
    const version = ++timelineVersion.current;
    try {
      const data = await teachingApi.get(id);
      if (!mounted.current || version !== timelineVersion.current) return;
      if (Array.isArray(data.turns)) setState(previous => ({ ...previous, turns: turns(data.turns) }));
      else setTimelineWarning("服务暂未返回时间线，当前操作已保留在本页。");
    } catch {
      if (mounted.current && version === timelineVersion.current) setTimelineWarning("时间线暂未同步，当前操作已保留在本页。");
    }
  }

  async function run(name: string, action: () => Promise<void>) {
    if (actionLock.current) return false;
    actionLock.current = true; setBusy(name); setError("");
    try { await action(); return true; }
    catch (cause) { if (mounted.current) setError(message(cause)); return false; }
    finally { actionLock.current = false; if (mounted.current) setBusy(""); }
  }

  function append(local: TeachingTurn[]) {
    setState(previous => ({ ...previous, turns: [...previous.turns, ...local] }));
    void syncTimeline();
  }

  const answer = (value: string) => run("answer", async () => {
    const previous = stateRef.current;
    const result = await teachingApi.answer(id, value);
    if (!mounted.current) return;
    const response = feedback(result);
    const incoming = hints(result);
    if (response.verdict === "independent" && (previous.hintLevel > 0 || previous.revealed)) response.verdict = "dependent";
    const nextPhase = text(result.next_phase) || previous.phase;
    const nextQuestion = question(result.next_question);
    setState(current => ({ ...current, feedback: response,
      hintLevel: Math.max(current.hintLevel, ...incoming.map(h => h.level), level(record(result.feedback).hint_level)),
      hints: mergeHints(current.hints, incoming),
      phase: response.verdict === "independent" || nextQuestion ? current.phase : nextPhase,
    }));
    if (nextQuestion || response.verdict === "independent" || isFinished(nextPhase)) setPending({ phase: nextPhase, question: nextQuestion });
    const now = new Date().toISOString();
    append([
      { role: "user", kind: "answer", payload: { answer: value, question_id: previous.question?.id }, created_at: now },
      { role: "assistant", kind: "feedback", payload: { ...result, question_id: previous.question?.id }, created_at: now },
    ]);
  });

  const reveal = () => run("reveal", async () => {
    const result = await teachingApi.reveal(id);
    if (!mounted.current) return;
    setState(previous => ({ ...previous, revealed: true, explanation: text(result.explanation),
      feedback: previous.feedback?.verdict === "independent" ? { ...previous.feedback, verdict: "dependent" } : previous.feedback,
    }));
    append([{ role: "assistant", kind: "reveal", payload: result, created_at: new Date().toISOString() }]);
  });

  const finish = () => run("finish", async () => {
    const result = await teachingApi.finish(id);
    if (!mounted.current) return;
    setState(previous => ({ ...previous, finished: true, summary: result.summary ?? null }));
    setPending(null);
    append([{ role: "assistant", kind: "finish", payload: { text: "本次会话已结束。" }, created_at: new Date().toISOString() }]);
  });

  const advance = () => run("advance", async () => {
    if (pending?.question) {
      setState(previous => ({ ...previous, phase: pending.phase, question: pending.question, hints: [], hintLevel: 0, revealed: false, explanation: "", feedback: null }));
      setPending(null);
    } else await restore();
  });

  return { state, loading, restored, busy, error, timelineWarning, pending, answer, reveal, finish, advance,
    reload: () => setLoadKey(value => value + 1),
  };
}
