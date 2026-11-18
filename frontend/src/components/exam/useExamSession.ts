// Domain: shared. 考试会话状态机：服务端权威时钟、草稿自动保存（含冲突处理）、交卷与 reconcile。
import { useCallback, useEffect, useRef, useState } from "react";
import { ExamApiError, examApi, newIdempotencyKey } from "../../api/client";
import type { ExamAnswerInput, ExamProgress, ExamStartInput } from "../../api/types";

export type ExamPhase = "checking" | "setup" | "running" | "sealed";
export type SaveState = "idle" | "saving" | "saved" | "offline";

const AUTOSAVE_MS = 800;

export interface ExamSession {
  phase: ExamPhase;
  progress: ExamProgress | null;
  answers: Record<string, string>;
  remainingSeconds: number | null;
  elapsedSeconds: number;
  saveState: SaveState;
  busy: boolean;
  /** 非阻断的提示（冲突、已封卷等）。 */
  notice: string | null;
  /** 开始考试时发现已有进行中的考试。 */
  activeConflict: { quizId: string; attemptId: string } | null;
  setAnswer: (questionId: string, answer: string) => void;
  /** 离线后手动重试保存草稿。 */
  retrySave: () => void;
  start: (input: ExamStartInput) => Promise<void>;
  submit: () => Promise<void>;
  reveal: () => Promise<void>;
  restart: () => void;
}

function toInputs(progress: ExamProgress | null, answers: Record<string, string>): ExamAnswerInput[] {
  return (progress?.questions ?? []).map((q) => ({ question_id: q.id, answer: answers[q.id] ?? "", used_hint: false, used_answer: false }));
}

export function useExamSession(quizId: string, onError: (error: unknown) => void, onSealed?: () => void): ExamSession {
  const [phase, setPhase] = useState<ExamPhase>("checking");
  const [progress, setProgress] = useState<ExamProgress | null>(null);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [saveState, setSaveState] = useState<SaveState>("idle");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [activeConflict, setActiveConflict] = useState<ExamSession["activeConflict"]>(null);
  const [tick, setTick] = useState(0);
  const clockOffset = useRef(0); // 服务端时间 - 本地时间（毫秒）
  const revision = useRef(0);
  const answersRef = useRef(answers);
  const progressRef = useRef(progress);
  const phaseRef = useRef(phase);
  const dirty = useRef(false);
  const saving = useRef(false);
  const closing = useRef(false);
  const offline = useRef(false);
  const saveRef = useRef<() => Promise<boolean>>(async () => false);
  const timer = useRef<number | undefined>(undefined);
  const errorRef = useRef(onError);
  const sealedRef = useRef(onSealed);
  errorRef.current = onError;
  sealedRef.current = onSealed;
  answersRef.current = answers;
  progressRef.current = progress;
  phaseRef.current = phase;

  const syncClock = useCallback((p: ExamProgress) => {
    const server = Date.parse(p.server_now);
    if (Number.isFinite(server)) clockOffset.current = server - Date.now();
    revision.current = p.draft_revision;
  }, []);

  /** 采用服务端进度：in_progress 进入作答，否则进入封卷结果。 */
  const adopt = useCallback((p: ExamProgress, keepAnswers = false) => {
    syncClock(p);
    if (p.status === "in_progress") {
      setProgress((old) => ({ ...p, questions: p.questions ?? old?.questions }));
      if (!keepAnswers) setAnswers(p.draft ?? {});
      setPhase("running");
    } else {
      window.clearTimeout(timer.current);
      dirty.current = false;
      closing.current = true;
      setProgress((old) => ({ ...p, questions: p.questions ?? old?.questions }));
      setPhase("sealed");
      sealedRef.current?.();
    }
  }, [syncClock]);

  const reconcile = useCallback(async (reason?: string) => {
    const current = progressRef.current;
    if (!current || phaseRef.current !== "running") return;
    try {
      const next = await examApi.reconcileExam(quizId, current.attempt_id);
      if (next.status === "in_progress") {
        syncClock(next); // 仅校准时钟，不覆盖本地未保存的作答
        offline.current = false;
        setSaveState((s) => (s === "offline" ? "idle" : s));
        setTick((n) => n + 1);
      } else {
        if (reason) setNotice(reason);
        adopt(next);
      }
    } catch (error) {
      if (error instanceof ExamApiError && error.status === 0) { offline.current = true; setSaveState("offline"); }
      else errorRef.current(error);
    }
  }, [adopt, quizId, syncClock]);

  const expireNow = useCallback((message: string) => {
    closing.current = true;
    window.clearTimeout(timer.current);
    setNotice(message);
    void reconcile();
  }, [reconcile]);

  // 首次进入：恢复进行中 / 已封卷的考试，否则进入选时长。
  useEffect(() => {
    let alive = true;
    setPhase("checking");
    setProgress(null);
    setAnswers({});
    setNotice(null);
    setActiveConflict(null);
    closing.current = false;
    dirty.current = false;
    void examApi.currentExam(quizId).then(async (current) => {
      if (!alive) return;
      if (!current) { setPhase("setup"); return; }
      const full = current.status === "in_progress" && !current.questions ? await examApi.getExam(quizId, current.attempt_id) : current;
      if (alive) adopt(full);
    }).catch((error) => { if (alive) { errorRef.current(error); setPhase("setup"); } });
    return () => { alive = false; window.clearTimeout(timer.current); };
  }, [quizId, adopt]);

  const saveNow = useCallback(async (): Promise<boolean> => {
    const current = progressRef.current;
    if (!current || saving.current || closing.current || phaseRef.current !== "running") return false;
    saving.current = true;
    dirty.current = false;
    offline.current = false;
    setSaveState("saving");
    try {
      const next = await examApi.saveExamDraft(quizId, current.attempt_id, toInputs(current, answersRef.current), revision.current, newIdempotencyKey());
      revision.current = next.draft_revision;
      setSaveState("saved");
      return true;
    } catch (error) {
      if (error instanceof ExamApiError && error.code === "DRAFT_CONFLICT") {
        // 不静默覆盖：提示后采用服务端版本。
        try {
          const latest = await examApi.getExam(quizId, current.attempt_id);
          setNotice("答案已在其他窗口更新，已载入服务端最新版本，请核对后继续。");
          adopt(latest);
        } catch (inner) { errorRef.current(inner); }
      } else if (error instanceof ExamApiError && (error.code === "EXAM_EXPIRED" || error.code === "EXAM_CLOSED")) {
        expireNow(error.code === "EXAM_EXPIRED" ? "考试已超时封卷。" : "考试已结束。");
      } else if (error instanceof ExamApiError && error.status === 0) {
        dirty.current = true;
        offline.current = true;
        setSaveState("offline");
      } else {
        dirty.current = true;
        setSaveState("idle");
        errorRef.current(error);
      }
      return false;
    } finally {
      saving.current = false;
      // 保存期间又有新输入：排队再存（离线时等待 online / focus 事件补发）。
      if (dirty.current && !offline.current && !closing.current && phaseRef.current === "running") {
        window.clearTimeout(timer.current);
        timer.current = window.setTimeout(() => void saveRef.current(), AUTOSAVE_MS);
      }
    }
  }, [adopt, expireNow, quizId]);

  saveRef.current = saveNow;
  const setAnswer = useCallback((questionId: string, answer: string) => {
    if (closing.current || phaseRef.current !== "running") return;
    setAnswers((old) => ({ ...old, [questionId]: answer }));
    dirty.current = true;
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => void saveNow(), AUTOSAVE_MS);
  }, [saveNow]);

  const retrySave = useCallback(() => {
    offline.current = false;
    dirty.current = true;
    void saveNow();
  }, [saveNow]);

  // 1 秒节拍；本地时间 + 服务端偏移，归零时 reconcile。
  useEffect(() => {
    if (phase !== "running") return;
    const id = window.setInterval(() => setTick((n) => n + 1), 1000);
    return () => window.clearInterval(id);
  }, [phase]);

  const deadlineMs = progress?.deadline_at ? Date.parse(progress.deadline_at) : null;
  const nowServer = Date.now() + clockOffset.current;
  void tick;
  const remainingSeconds = phase === "running" && deadlineMs !== null && Number.isFinite(deadlineMs)
    ? Math.max(0, Math.ceil((deadlineMs - nowServer) / 1000)) : null;
  const startedMs = progress ? Date.parse(progress.started_at) : NaN;
  const elapsedSeconds = progress
    ? phase === "running" && Number.isFinite(startedMs) ? Math.max(0, Math.floor((nowServer - startedMs) / 1000)) : progress.elapsed_seconds
    : 0;

  useEffect(() => {
    if (phase === "running" && remainingSeconds === 0 && !closing.current) expireNow("时间到，已自动封卷。");
  }, [phase, remainingSeconds, expireNow]);

  // 窗口重新聚焦 / 断网恢复：reconcile，并补发离线期间未保存的草稿。
  useEffect(() => {
    if (phase !== "running") return;
    const wake = () => {
      if (document.visibilityState === "hidden") return;
      void reconcile("考试已结束。").then(() => { if (dirty.current) void saveNow(); });
    };
    window.addEventListener("focus", wake);
    window.addEventListener("online", wake);
    document.addEventListener("visibilitychange", wake);
    return () => {
      window.removeEventListener("focus", wake);
      window.removeEventListener("online", wake);
      document.removeEventListener("visibilitychange", wake);
    };
  }, [phase, reconcile, saveNow]);

  const start = useCallback(async (input: ExamStartInput) => {
    setBusy(true);
    setActiveConflict(null);
    try {
      const next = await examApi.startExam(quizId, input);
      closing.current = false;
      const full = next.questions ? next : await examApi.getExam(quizId, next.attempt_id);
      setNotice(null);
      adopt(full);
    } catch (error) {
      if (error instanceof ExamApiError && error.code === "EXAM_ALREADY_ACTIVE") {
        setActiveConflict({ quizId: String(error.body.quiz_id ?? quizId), attemptId: String(error.body.attempt_id ?? "") });
      } else errorRef.current(error);
    } finally { setBusy(false); }
  }, [adopt, quizId]);

  const submit = useCallback(async () => {
    const current = progressRef.current;
    if (!current || busy || closing.current) return;
    setBusy(true);
    window.clearTimeout(timer.current);
    // 等待在途保存结束，避免版本号竞争。
    for (let i = 0; i < 20 && saving.current; i += 1) await new Promise((r) => window.setTimeout(r, 100));
    try {
      const next = await examApi.submitExam(quizId, current.attempt_id, toInputs(current, answersRef.current), revision.current);
      if (next.late_payload_ignored) setNotice("已超过截止时间，最后一次修改未计入。");
      adopt(next);
    } catch (error) {
      if (error instanceof ExamApiError && error.code === "DRAFT_CONFLICT") {
        try {
          adopt(await examApi.getExam(quizId, current.attempt_id));
          setNotice("答案已在其他窗口更新，已载入服务端最新版本，请核对后重新交卷。");
        } catch (inner) { errorRef.current(inner); }
      } else if (error instanceof ExamApiError && (error.code === "EXAM_EXPIRED" || error.code === "EXAM_CLOSED")) {
        expireNow(error.code === "EXAM_EXPIRED" ? "考试已超时封卷。" : "考试已结束。");
      } else errorRef.current(error);
    } finally { setBusy(false); }
  }, [adopt, busy, expireNow, quizId]);

  const reveal = useCallback(async () => {
    const current = progressRef.current;
    if (!current) return;
    setBusy(true);
    try {
      const next = await examApi.revealExamAnswers(quizId, current.attempt_id);
      setProgress((old) => ({ ...(old ?? next), ...next, questions: old?.questions ?? next.questions }));
    } catch (error) { errorRef.current(error); } finally { setBusy(false); }
  }, [quizId]);

  const restart = useCallback(() => {
    closing.current = false;
    setProgress(null);
    setAnswers({});
    setNotice(null);
    setPhase("setup");
  }, []);

  return { phase, progress, answers, remainingSeconds, elapsedSeconds, saveState, busy, notice, activeConflict, setAnswer, retrySave, start, submit, reveal, restart };
}
