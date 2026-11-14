// Domain: 教 (learning).
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useLocation, useNavigate, useParams } from "react-router-dom";
import { api } from "../../api/client";
import type {
  Course, LearningAssistant, LearningDepth, LearningQuestion, LearningStart,
  LearningStyle, LearningSubmitResult, LearningSuggestion, LearningTeach,
} from "../../api/types";
import { useDailyInsight } from "../../components/learning/InsightsCards";
import { readLearningDepth } from "../../components/learning/LearningDepthControl";
import { readLearningStyle, checkpointContentKey } from "../../components/learning/LearningLecture";
import type { CheckpointState } from "../../components/learning/LearningCheckpointCard";
import { saveContext, teachingApi, text as teachingText } from "../../components/teaching/api";
import { useToast } from "../../components/Toast";
import { useQuickAsk, useQuickAskRegister } from "../../components/quickAsk/QuickAskContext";
import { newIdempotencyKey } from "../../utils/learning";
import { errorMessage, isUnavailable, loadCompatibleSession, normalizeProgress, normalizeStartBlocks, stripDuplicateLectureHeading } from "./helpers";
import type { EmptyKind, LearningSessionState, TeachSource } from "./helpers";
import { useLearningTeach } from "./useLearningTeach";

export function useLearningSession() {
  const navigate = useNavigate();
  const [creatingTeaching, setCreatingTeaching] = useState(false);
  const [teachingError, setTeachingError] = useState("");
  const teachingLock = useRef(false);
  const { subjectId = "" } = useParams<{ subjectId: string }>();
  const { state } = useLocation();
  const suggested = state?.learningSuggestion as LearningSuggestion | undefined;
  const target = suggested?.subject_id === subjectId ? suggested : undefined;
  const courseId = target?.course_id;
  const lessonId = target?.lesson_id;
  const blockId = target?.block_id;
  const notify = useToast();
  const { ask } = useQuickAsk();
  const insight = useDailyInsight(subjectId);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [emptyKind, setEmptyKind] = useState<EmptyKind | null>(null);
  const [emptyCourse, setEmptyCourse] = useState<Course | null>(null);
  const [subjectName, setSubjectName] = useState("");
  const [session, setSession] = useState<LearningSessionState | null>(null);
  const [assistant, setAssistant] = useState<LearningAssistant | null>(null);
  const [activeBlockId, setActiveBlockId] = useState("");
  const [teach, setTeach] = useState<LearningTeach | null>(null);
  const [depth, setDepth] = useState<LearningDepth>(readLearningDepth);
  const [style, setStyle] = useState<LearningStyle>(readLearningStyle);
  const [teachLoading, setTeachLoading] = useState(false);
  const [teachError, setTeachError] = useState("");
  const [teachUnavailable, setTeachUnavailable] = useState(false);
  const [teachSource, setTeachSource] = useState<TeachSource>("api");
  const [teachNonce, setTeachNonce] = useState(0);
  const [results, setResults] = useState<Record<string, LearningSubmitResult>>({});
  const [attempts, setAttempts] = useState<{ blockId: string; result: LearningSubmitResult }[]>([]);
  const [completedIds, setCompletedIds] = useState<string[]>([]);
  const [lectureRead, setLectureRead] = useState(false);
  const lectureEnd = useRef<HTMLDivElement>(null);
  const [confirmDepth, setConfirmDepth] = useState<LearningDepth | null>(null);
  const [summarizingBlock, setSummarizingBlock] = useState(false);
  const blockSummaryLock = useRef(false);
  const blockSince = useRef(new Date().toISOString());
  const submitLock = useRef(false);
  const [elapsedMs, setElapsedMs] = useState(0);
  // 换讲法可能改变 ID 与顺序，按块及题目内容保留作答。
  const [checkpointStates, setCheckpointStates] = useState<Record<string, Record<string, CheckpointState>>>({});
  const [questionErrors, setQuestionErrors] = useState<Record<string, string>>({});
  const [submittingQuestion, setSubmittingQuestion] = useState<string | null>(null);
  const [visitedIds, setVisitedIds] = useState<string[]>([]);
  const [serverNext, setServerNext] = useState<Record<string, string>>({});
  const [finished, setFinished] = useState(false);
  const [summarizerOpen, setSummarizerOpen] = useState(false);
  const [sessionSince, setSessionSince] = useState(() => new Date().toISOString());
  const lectureRecords = useRef(new Map<string, Promise<unknown>>());
  const [reloadKey, setReloadKey] = useState(0);
  const [generating, setGenerating] = useState(false);
  const loadGeneration = useRef(0);
  const teachGeneration = useRef(0);
  const idempotencyKeys = useRef<Record<string, string>>({});

  const loadAssistant = useCallback(async () => {
    try {
      setAssistant(await api.learningAssistant(subjectId));
    } catch {
      // 人设卡片不是学习主流程的阻塞项；保留空态与编辑入口。
    }
  }, [subjectId]);

  useEffect(() => {
    const current = ++loadGeneration.current;
    let live = true;
    setLoading(true);
    setError("");
    setEmptyKind(null);
    setEmptyCourse(null);
    setSubjectName("");
    setSession(null);
    setAssistant(null);
    setActiveBlockId("");
    setTeach(null);
    setTeachError("");
    setTeachUnavailable(false);
    setResults({});
    setAttempts([]);
    setCompletedIds([]);
    setLectureRead(false);
    setConfirmDepth(null);
    setElapsedMs(0);
    setCheckpointStates({});
    setQuestionErrors({});
    setVisitedIds([]);
    setServerNext({});
    setFinished(false);
    setSummarizerOpen(false);
    setSessionSince(new Date().toISOString());
    lectureRecords.current.clear();

    async function load() {
      try {
        const data: LearningStart = await api.learningStart(subjectId, courseId, lessonId);
        if (!live || current !== loadGeneration.current) return;
        const name = data.subject?.name ?? "";
        setSubjectName(name);
        if (data.assistant) setAssistant(data.assistant);
        else void loadAssistant();
        const blocks = normalizeStartBlocks(data.blocks);
        if (!data.course) {
          setEmptyKind("no-course");
          return;
        }
        if (!blocks.length) {
          setEmptyKind("no-content");
          setEmptyCourse(data.course);
          return;
        }
        const progress = normalizeProgress(data.progress, blocks.length);
        const next: LearningSessionState = {
          subject: data.subject,
          course: data.course,
          lesson: data.lesson,
          blocks,
          progress,
          compatibility: false,
        };
        setSession(next);
        setActiveBlockId(blocks.find((block) => block.id === blockId)?.id ?? blocks[0].id);
      } catch (cause) {
        if (!live || current !== loadGeneration.current) return;
        if (!isUnavailable(cause)) {
          setError(errorMessage(cause, "学习页加载失败，请稍后重试。"));
          return;
        }
        try {
          const compatible = await loadCompatibleSession(subjectId);
          if (!live || current !== loadGeneration.current) return;
          setSubjectName(compatible.subject.name);
          if (!("session" in compatible)) {
            setEmptyKind(compatible.kind);
            setEmptyCourse(compatible.course);
            return;
          }
          setSession(compatible.session);
          setActiveBlockId(compatible.initialBlockId);
          void loadAssistant();
        } catch (fallbackCause) {
          if (live && current === loadGeneration.current) {
            setError(errorMessage(fallbackCause, "学习页加载失败，请稍后重试。"));
          }
        }
      } finally {
        if (live && current === loadGeneration.current) setLoading(false);
      }
    }

    void load();
    return () => {
      live = false;
      loadGeneration.current += 1;
    };
  }, [subjectId, courseId, lessonId, blockId, loadAssistant, reloadKey]);

  const activeIndex = session
    ? session.blocks.findIndex((block) => block.id === activeBlockId)
    : -1;
  const activeBlock = session && activeIndex >= 0 ? session.blocks[activeIndex] : null;
  async function startTeaching() {
    if (!session || !activeBlock || teachingLock.current) return;
    teachingLock.current = true;
    setCreatingTeaching(true);
    setTeachingError("");
    try {
      const result = await teachingApi.create(subjectId, activeBlock.id);
      const id = teachingText(result.session_id ?? result.id);
      if (!id) throw new Error("创建响应缺少会话编号，请稍后重试。");
      saveContext(id, { subjectId, blockId: activeBlock.id, title: activeBlock.title, since: new Date().toISOString() });
      navigate(`/teaching/${encodeURIComponent(id)}`, { state: { teachingSession: result } });
    } catch (cause) {
      setTeachingError(errorMessage(cause, "教学会话创建失败，请重试。"));
    } finally {
      teachingLock.current = false;
      setCreatingTeaching(false);
    }
  }
  const activeLesson = session
    ? (session.compatibility
        ? session.course?.lessons?.find((lesson) => `lesson:${lesson.id}` === activeBlockId)
          ?? session.lesson
        : session.lesson)
    : null;
  const nextBlock = useMemo(() => {
    if (!session || activeIndex < 0) return null;
    const suggested = serverNext[activeBlockId];
    const byServer = suggested
      ? session.blocks.find((block) => block.id === suggested && block.id !== activeBlockId)
      : null;
    return byServer ?? session.blocks[activeIndex + 1] ?? null;
  }, [session, activeIndex, serverNext, activeBlockId]);

  useQuickAskRegister(
    session
      ? {
          page: "lesson",
          subject_id: session.subject.id,
          ...(session.course?.id ? { course_id: session.course.id } : {}),
          ...(activeLesson?.id ? { lesson_id: activeLesson.id } : {}),
          label: `${session.subject.name} · ${activeBlock?.title ?? "学习"}`,
        }
      : { page: "lesson", subject_id: subjectId, label: subjectName || "学习" },
  );

  useEffect(() => {
    if (!activeBlockId) return;
    blockSince.current = new Date().toISOString();
    setVisitedIds((previous) => (
      previous.includes(activeBlockId) ? previous : [...previous, activeBlockId]
    ));
  }, [activeBlockId]);

  const { updateCheckpoint, changeStyle, changeDepth } = useLearningTeach({
    session,
    activeBlockId,
    teachNonce,
    depth,
    style,
    teach,
    teachLoading,
    finished,
    lectureEnd,
    teachGeneration,
    loadGeneration,
    setTeach,
    setTeachLoading,
    setLectureRead,
    setTeachError,
    setTeachUnavailable,
    setTeachSource,
    setCheckpointStates,
    setStyle,
    setDepth,
  });

  const questions = teach?.questions ?? [];
  const lectureMarkdown = teach
    ? stripDuplicateLectureHeading(teach.lecture_md, activeBlock?.title ?? "")
    : "";
  const currentAnswerCount = questions.filter(
    (question) => results[`${activeBlockId}:${question.id}`],
  ).length;
  const unansweredCurrent = Math.max(0, questions.length - currentAnswerCount);
  const checkpointsDone = (teach?.checkpoints ?? []).every((checkpoint) => {
    const state = checkpointStates[activeBlockId]?.[checkpointContentKey(checkpoint)];
    return !state?.busy && Boolean(state?.result || state?.skipped);
  });
  const blockComplete = Boolean(teach && teach.block_id === activeBlockId && !teachLoading && !teachError
    && lectureRead && checkpointsDone && unansweredCurrent === 0 && !submittingQuestion);
  const allCompleted = Boolean(session && session.blocks.every((block) => (
    block.id === activeBlockId ? blockComplete : completedIds.includes(block.id)
  )));
  const wrongAttempts = attempts.filter((attempt) => (
    attempt.blockId === activeBlockId && attempt.result.correct === false
  )).length;
  const effectiveDepth = depth === "auto" ? teach?.depth : depth;
  const alternateDepth: "concise" | "deep" = effectiveDepth === "deep" ? "concise" : "deep";

  useEffect(() => {
    if (!teach || teach.block_id !== activeBlockId || teachLoading) return;
    setCompletedIds((previous) => blockComplete
      ? previous.includes(activeBlockId) ? previous : [...previous, activeBlockId]
      : previous.filter((id) => id !== activeBlockId));
  }, [activeBlockId, blockComplete, teach, teachLoading]);
  const positionPercent = session?.blocks.length
    ? ((activeIndex + 1) / session.blocks.length) * 100
    : 0;
  const completedPercent = session?.blocks.length
    ? (Math.min(completedIds.length, session.blocks.length) / session.blocks.length) * 100
    : 0;

  function askWithContext(label: string, prompt?: string) {
    ask({
      page: "lesson",
      subject_id: subjectId,
      ...(session?.course?.id ? { course_id: session.course.id } : {}),
      ...(activeLesson?.id ? { lesson_id: activeLesson.id } : {}),
      label,
      ...(prompt ? { prompt } : {}),
    });
  }

  function submitAnswer(
    question: LearningQuestion,
    answer: string,
    usedHint: boolean,
    durationMs: number,
  ) {
    if (!activeBlockId || submitLock.current) return;
    const resultKey = `${activeBlockId}:${question.id}`;
    if (results[resultKey]) return;
    submitLock.current = true;
    const generation = loadGeneration.current;
    const key = idempotencyKeys.current[resultKey] ?? newIdempotencyKey();
    idempotencyKeys.current[resultKey] = key;
    setSubmittingQuestion(resultKey);
    setQuestionErrors((previous) => ({ ...previous, [resultKey]: "" }));
    void api
      .learningSubmit(activeBlockId, {
        answer,
        question_id: question.id,
        used_hint: usedHint,
        duration_ms: Math.max(0, Math.round(durationMs)),
        idempotency_key: key,
      })
      .then((result) => {
        if (generation !== loadGeneration.current) return;
        delete idempotencyKeys.current[resultKey];
        setResults((previous) => ({ ...previous, [resultKey]: result }));
        setAttempts((previous) => [...previous, { blockId: activeBlockId, result }]);
        if (result.next_block_id) {
          setServerNext((previous) => ({ ...previous, [activeBlockId]: result.next_block_id! }));
        }
      })
      .catch((cause) => {
        if (generation !== loadGeneration.current) return;
        setQuestionErrors((previous) => ({
          ...previous,
          [resultKey]: errorMessage(cause, "提交失败，请稍后重试。"),
        }));
      })
      .finally(() => {
        submitLock.current = false;
        setSubmittingQuestion((current) => current === resultKey ? null : current);
      });
  }

  function retryQuestion(question: LearningQuestion) {
    const resultKey = `${activeBlockId}:${question.id}`;
    delete idempotencyKeys.current[resultKey];
    setResults((previous) => {
      if (!(resultKey in previous)) return previous;
      const next = { ...previous };
      delete next[resultKey];
      return next;
    });
    setQuestionErrors((previous) => ({ ...previous, [resultKey]: "" }));
  }

  function scrollToTop() {
    const reduce = typeof window.matchMedia === "function"
      && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    window.scrollTo({ top: 0, behavior: reduce ? "auto" : "smooth" });
  }

  const prepareSummary = useCallback(async () => {
    // 先写入实际浏览过的讲义事实，仅读讲义也能归纳；同一会话重开不重复记录。
    const records = session?.compatibility ? [] : (session?.blocks ?? [])
      .filter((block) => visitedIds.includes(block.id))
      .map((block) => {
        let record = lectureRecords.current.get(block.id);
        if (!record) {
          record = api.recordLearningLecture(subjectId, block.id, block.title).catch((cause) => {
            lectureRecords.current.delete(block.id);
            throw cause;
          });
          lectureRecords.current.set(block.id, record);
        }
        return record;
      });
    await Promise.all(records);
  }, [session, visitedIds, subjectId]);

  async function summarizeBlock() {
    if (!session || !activeBlock || blockSummaryLock.current) return;
    const since = blockSince.current;
    blockSummaryLock.current = true;
    setSummarizingBlock(true);
    try {
      if (!session.compatibility) {
        let record = lectureRecords.current.get(activeBlockId);
        if (!record) {
          record = api.recordLearningLecture(subjectId, activeBlockId, activeBlock.title).catch((cause) => {
            lectureRecords.current.delete(activeBlockId);
            throw cause;
          });
          lectureRecords.current.set(activeBlockId, record);
        }
        await record;
      }
      await api.learningSummarize(subjectId, since);
      notify("归纳师已整理这块", "success");
    } catch (cause) {
      notify(errorMessage(cause, "整理失败，请稍后重试。"), "error");
    } finally {
      blockSummaryLock.current = false;
      setSummarizingBlock(false);
    }
  }

  function goNext() {
    if (!nextBlock) {
      finish();
      return;
    }
    setFinished(false);
    setActiveBlockId(nextBlock.id);
    scrollToTop();
  }

  function finish() {
    setFinished(true);
    setElapsedMs(Math.max(0, Date.now() - Date.parse(sessionSince)));
    scrollToTop();
  }

  return {
    lectureEnd, subjectId, insight, loading, error, emptyKind,
    emptyCourse, subjectName, session, assistant, setAssistant,
    activeBlockId, teach, depth, style, teachLoading,
    teachError, teachUnavailable, teachSource, teachNonce, setTeachNonce,
    results, attempts, completedIds, confirmDepth, setConfirmDepth,
    summarizingBlock, elapsedMs, checkpointStates, questionErrors, submittingQuestion,
    visitedIds, finished, setFinished, summarizerOpen, setSummarizerOpen,
    sessionSince, setReloadKey, generating, setGenerating, activeIndex,
    activeBlock, creatingTeaching, teachingError, startTeaching, activeLesson,
    nextBlock, updateCheckpoint, changeStyle, changeDepth, questions,
    lectureMarkdown, currentAnswerCount, unansweredCurrent, blockComplete, allCompleted,
    wrongAttempts, effectiveDepth, alternateDepth, positionPercent, completedPercent,
    askWithContext, submitAnswer, retryQuestion, scrollToTop, prepareSummary,
    summarizeBlock, goNext, finish, setTeach, setTeachLoading,
    notify,
  };
}

export type LearningSessionController = ReturnType<typeof useLearningSession>;
