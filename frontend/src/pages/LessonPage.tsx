import { PageHeader } from "../components/PageHeader";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ArrowLeft, LockKeyhole, MessageCircleQuestion } from "lucide-react";
import { api, ApiError } from "../api/client";
import type { Course, CourseLesson, Quiz, QuizResult } from "../api/types";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { CourseDiscussionHistory } from "../components/course/CourseDiscussionHistory";
import type { TutorPreset } from "../components/course/CourseLectureBlocks";
import { LessonTutorDrawer } from "../components/course/LessonTutorDrawer";
import { isRagLesson, RagRetrievalLab } from "../components/course/RagRetrievalLab";
import { GeneratedLessonPending, useGeneratedLesson } from "../components/course/GeneratedLessonReader";
import { GenerationBadge } from "../components/course/CourseGenerationStatus";
import { useCourseGeneration, withCourseGeneration } from "../components/course/useCourseGeneration";
import { EmptyState } from "../components/EmptyState";
import { EXAM_ASK_LOCK_TEXT, useExamMode } from "../components/exam/ExamMode";
import { LessonContentCard, type RegenerationMode } from "../components/LessonContentCard";
import { LessonQuiz } from "../components/LessonQuiz";
import { LessonMicroCheckPanel } from "../components/LessonMicroCheckPanel";
import { SlopeTransferPilotCard } from "../components/viz/pilot/SlopeTransferPilotCard";
import { LessonAttachMaterialModal } from "../components/LessonAttachMaterialModal";
import { LessonStatusBadge } from "../components/CourseStatusBadge";
import { Skeleton } from "../components/Skeleton";
import { Spinner } from "../components/Spinner";
import { useToast } from "../components/Toast";
import { courseErrorMessage, formatMinutes, isLessonReadyForLearning, isV4Course, nextCourseLesson } from "../utils/courses";
import { acceptCourse, applyLessonState, CourseRequestGate } from "../utils/courseRequests";
import {
  CONCEPT_SECTION_KEYWORDS, EXAMPLE_SECTION_KEYWORDS, extractLessonSectionHeadings,
  findMatchingSectionLabel, findSectionHeadingElement, lessonActionCopy, scrollToLessonTarget,
} from "../utils/lessonGuidance";
import { canUseViewTransition } from "../utils/viewTransition";
import { useQuickAskRegister } from "../components/quickAsk/QuickAskContext";

export function LessonPage() {
  const { courseId = "", lessonId = "" } = useParams<{ courseId: string; lessonId: string }>();
  const toast = useToast();
  const navigate = useNavigate();
  const examLocked = Boolean(useExamMode().locked);
  const [baseCourse, setCourse] = useState<Course | null>(null);
  const currentCourse = baseCourse?.id === courseId ? baseCourse : null;
  const { results, refresh } = useCourseGeneration(currentCourse ? [currentCourse] : [], lessonId);
  const course = currentCourse ? withCourseGeneration(currentCourse, results[courseId]) : null;
  const v4 = isV4Course(course);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notFound, setNotFound] = useState(false);
  const [starting, setStarting] = useState(false);
  const [exerciseBusy, setExerciseBusy] = useState(false);
  const [exerciseError, setExerciseError] = useState("");
  const [quiz, setQuiz] = useState<Quiz | null>(null);
  const [result, setResult] = useState<QuizResult | null>(null);
  const [completing, setCompleting] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [attachOpen, setAttachOpen] = useState(false);
  const [regeneratingMode, setRegeneratingMode] = useState<RegenerationMode | null>(null);
  const [generatingNote, setGeneratingNote] = useState(false);
  const [notePromptDismissed, setNotePromptDismissed] = useState(false);
  const [tutorOpen, setTutorOpen] = useState(false);
  const [tutorPreset, setTutorPreset] = useState<TutorPreset | null>(null);
  const [discussionRevision, setDiscussionRevision] = useState(0);
  const [focusedQuestionId, setFocusedQuestionId] = useState<string | null>(null);
  const startingRef = useRef(false);
  const lessonArticleRef = useRef<HTMLElement>(null);
  const presetNonceRef = useRef(0);

  // eslint-disable-next-line react-hooks/exhaustive-deps
  const requests = useMemo(() => new CourseRequestGate(), [courseId, lessonId]);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const regenerationRequests = useMemo(() => new CourseRequestGate(), [courseId, lessonId]);

  const listedLesson = course?.lessons?.find((item) => item.id === lessonId) ?? null;
  const reader = useGeneratedLesson(courseId, v4 ? listedLesson : null);
  const lesson = v4 && reader.lesson && listedLesson ? {
    ...reader.lesson,
    ...(listedLesson.stable_version !== undefined && listedLesson.stable_version >= (reader.lesson.stable_version ?? 0)
      ? { status: listedLesson.status, quiz_id: listedLesson.quiz_id } : {}),
    generation: listedLesson.generation,
  } : v4 ? null : listedLesson;
  const stableVersion = Math.max(course?.stable_version ?? 0, reader.lesson?.stable_version ?? 0);
  const generatedQuizId = v4 ? lesson?.quiz_id : null;
  useEffect(() => {
    if (!v4) return;
    if (!generatedQuizId) {
      setQuiz(null); setResult(null); setExerciseError(""); setFocusedQuestionId(null);
      return;
    }
    const controller = new AbortController();
    void api.quiz(generatedQuizId, controller.signal).then(saved => {
      if (!controller.signal.aborted) { setQuiz(saved); setResult(saved.last_attempt); }
    }).catch(cause => {
      if (!controller.signal.aborted) setExerciseError(courseErrorMessage(cause, "已有练习加载失败，请重试。"));
    });
    return () => controller.abort();
  }, [generatedQuizId, v4]);
  useQuickAskRegister(
    course && lesson ? { subject_id: course.subject_id ?? undefined, label: `课程「${course.title}」· ${lesson.title}` } : null,
    1,
  );

  const load = useCallback(async (initial = true) => {
    const request = requests.begin();
    if (initial) {
      setLoading(true); setError(""); setNotFound(false);
      setQuiz(null); setResult(null); setExerciseError("");
    }
    try {
      const data = await api.course(courseId, request.signal);
      if (!request.current() || !requests.acceptVersion(data.stable_version)) return;
      setCourse(old => acceptCourse(old, data, courseId));
      if (isV4Course(data)) return;
      const quizId = data.lessons?.find(item => item.id === lessonId)?.quiz_id;
      if (quizId) {
        try {
          const saved = await api.quiz(quizId, request.signal);
          if (!request.current()) return;
          setQuiz(saved); setResult(saved.last_attempt);
        } catch (cause) {
          if (request.current()) setExerciseError(courseErrorMessage(cause, "已有练习加载失败，请重试。"));
        }
      } else if (request.current()) {
        setQuiz(null); setResult(null);
      }
    } catch (cause) {
      if (!request.current()) return;
      if (initial) {
        if (cause instanceof ApiError && cause.status === 404) setNotFound(true);
        setError(courseErrorMessage(cause, "课时加载失败，请稍后重试。"));
      }
      toast(cause);
    } finally {
      if (request.current()) setLoading(false);
    }
  }, [courseId, lessonId, toast, requests]);

  useEffect(() => {
    startingRef.current = false;
    setStarting(false); setExerciseBusy(false); setCompleting(false); setSubmitting(false);
    setGeneratingNote(false); setNotePromptDismissed(false);
    setTutorOpen(false); setTutorPreset(null); setFocusedQuestionId(null);
    setDiscussionRevision(0);
    void load();
    return () => requests.cancel();
  }, [load, requests]);

  useEffect(() => {
    setRegeneratingMode(null);
    return () => regenerationRequests.cancel();
  }, [regenerationRequests]);

  useEffect(() => {
    if (examLocked) setTutorOpen(false);
  }, [examLocked]);

  const headings = useMemo(() => extractLessonSectionHeadings(lesson?.content_md ?? ""), [lesson?.content_md]);
  const conceptSectionLabel = useMemo(() => findMatchingSectionLabel(headings, CONCEPT_SECTION_KEYWORDS), [headings]);
  const exampleSectionLabel = useMemo(() => findMatchingSectionLabel(headings, EXAMPLE_SECTION_KEYWORDS), [headings]);

  async function regenerateLesson(mode: RegenerationMode) {
    if (regeneratingMode) return;
    const request = regenerationRequests.begin();
    setRegeneratingMode(mode);
    try {
      const updated = await api.regenerateLesson(courseId, lessonId, { mode });
      if (!request.current()) return;
      if (requests.acceptVersion(updated.stable_version)) {
        setCourse(old => applyLessonState(old, { lesson: updated, progress: updated.progress ?? null }, courseId));
      }
      toast("本节讲义已更新", "success");
    } catch (cause) {
      if (request.current()) toast(cause);
    } finally {
      if (request.current()) setRegeneratingMode(null);
    }
  }

  async function startLesson() {
    if (startingRef.current || starting || lesson?.status !== "not_started") return;
    startingRef.current = true;
    const request = requests.begin();
    setStarting(true);
    try {
      const state = await api.startLesson(courseId, lessonId, v4 ? stableVersion : course?.stable_version);
      if (!request.current()) return;
      requests.acceptVersion(state.stable_version);
      setCourse(old => applyLessonState(old, state, courseId));
      toast("已开始本节课", "success");
      setStarting(false);
      await load(false);
    } catch (cause) {
      if (request.current()) toast(cause);
    } finally {
      startingRef.current = false;
      if (request.current()) setStarting(false);
    }
  }

  async function generateExercise() {
    const request = requests.begin();
    setExerciseBusy(true); setExerciseError("");
    const key = `study-agent:exercise:${courseId}:${lessonId}`;
    try {
      const expected = sessionStorage.getItem(key) ?? quiz?.id;
      if (expected) sessionStorage.setItem(key, expected);
      const data = await api.lessonExercise(courseId, lessonId, !!expected, expected);
      if (!request.current()) return;
      sessionStorage.removeItem(key);
      setQuiz(data); setResult(data.last_attempt); setFocusedQuestionId(null);
      setExerciseBusy(false);
      await load(false);
    } catch (cause) {
      if (!request.current()) return;
      if (cause instanceof ApiError && cause.status === 409) {
        sessionStorage.removeItem(key);
        setExerciseBusy(false);
        toast("练习状态已更新，正在恢复当前练习。");
        await load(false);
      } else {
        toast(cause);
        setExerciseError(courseErrorMessage(cause, "练习生成结果尚未确认，请重试恢复。"));
      }
    } finally {
      if (request.current()) setExerciseBusy(false);
    }
  }

  async function markComplete(selfCompleted = false) {
    const request = requests.begin();
    setCompleting(true);
    try {
      const state = await api.completeLesson(courseId, lessonId, result?.score, selfCompleted, v4 ? stableVersion : course?.stable_version);
      if (!request.current()) return;
      requests.acceptVersion(state.stable_version);
      setCourse(old => applyLessonState(old, state, courseId));
      if (state.lesson?.status === "needs_review") toast("得分低于 60，本节课已标记为需复习。");
      else toast(selfCompleted && !result ? "已自主完成（自评）" : "已标记本节课完成", "success");
      setCompleting(false);
      await load(false);
    } catch (cause) {
      if (request.current()) toast(cause);
    } finally {
      if (request.current()) setCompleting(false);
    }
  }

  async function handleGenerateNote() {
    if (generatingNote) return;
    setGeneratingNote(true);
    try {
      const existing = await api.listNotes({ lessonId, limit: 1 });
      if (existing.items.length > 0) {
        toast("该讲次已有笔记，正在打开", "success");
        navigate(`/notes/${encodeURIComponent(existing.items[0].id)}`);
        return;
      }
      const note = await api.generateNote({ lesson_id: lessonId });
      toast("本节笔记已归纳", "success");
      navigate(`/notes/${encodeURIComponent(note.id)}`);
    } catch (cause) {
      toast(cause);
    } finally {
      setGeneratingNote(false);
    }
  }

  if (loading) {
    return (
      <>
        <div role="status" aria-label="正在加载课时" className="mb-6 space-y-3">
          <span className="sr-only">正在加载课时</span>
          <div aria-hidden="true" className="h-4 w-32 animate-pulse rounded bg-surface motion-reduce:animate-none" />
          <div aria-hidden="true" className="h-7 w-72 max-w-full animate-pulse rounded bg-surface motion-reduce:animate-none" />
          <div aria-hidden="true" className="h-4 w-44 animate-pulse rounded bg-surface motion-reduce:animate-none" />
        </div>
        <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_400px]">
          <Skeleton rows={3} rowClassName="h-56" label="正在加载课时内容" />
          <Skeleton rows={2} rowClassName="h-40" label="正在加载提问面板" />
        </div>
      </>
    );
  }

  if (error) {
    return (
      <>
        <Link to={`/courses/${courseId}`} className="mb-4 inline-flex min-h-11 items-center gap-1.5 text-[13px] text-muted md:min-h-0">
          <ArrowLeft size={14} aria-hidden="true" />返回课程
        </Link>
        <EmptyState
          title={notFound ? "课程不存在或已被删除" : "课时加载失败"}
          description={notFound ? undefined : error}
          action={(
            <div className="flex flex-wrap items-center justify-center gap-2">
              <Link to="/courses" className="button-secondary inline-flex h-9 items-center justify-center rounded-control px-4 text-sm font-medium text-text">
                返回课程列表
              </Link>
              {!notFound && <Button variant="secondary" onClick={() => void load()}>重试</Button>}
            </div>
          )}
        />
      </>
    );
  }

  if (!course || course.id !== courseId) return null;

  const lessons = course.lessons ?? [];
  if (v4 && listedLesson && (!isLessonReadyForLearning(course, listedLesson) || !lesson)) {
    return <GeneratedLessonPending courseId={courseId} lesson={listedLesson} readerError={reader.error} queryError={results[courseId]?.error}
      onReload={reader.reload} onRefresh={minVersion => refresh(courseId, minVersion)} />;
  }

  if (!lesson) {
    return (
      <>
        <Link to={`/courses/${courseId}`} className="mb-4 inline-flex min-h-11 items-center gap-1.5 text-[13px] text-muted md:min-h-0">
          <ArrowLeft size={14} aria-hidden="true" />返回课程
        </Link>
        <EmptyState
          title="课时不存在"
          description="该课时可能已被删除，或课程内容尚未生成完整。"
          action={(
            <Link to={`/courses/${courseId}`} className="button-secondary inline-flex h-9 items-center justify-center rounded-control px-4 text-sm font-medium text-text">
              返回课程详情
            </Link>
          )}
        />
      </>
    );
  }

  const index = lessons.findIndex((item) => item.id === lesson.id);
  const minutes = formatMinutes(lesson.estimated_minutes);
  const next = nextCourseLesson(course);
  const completed = lesson.status === "completed";
  const hasPilotBoard = /^(微积分|calculus)/i.test(course.title.trim());
  const nextHref = next ? `/courses/${courseId}/lessons/${next.id}` : `/courses/${courseId}`;
  const { title: actionTitle, hint: actionHint } = lessonActionCopy({
    completed,
    score: result?.score ?? null,
    needsReview: lesson.status === "needs_review",
    hasQuiz: Boolean(quiz),
  });

  function openScopedTutorWithPrompt(prompt: string, block?: TutorPreset["block"]) {
    if (examLocked) return;
    presetNonceRef.current += 1;
    setTutorPreset({ nonce: presetNonceRef.current, text: prompt, block });
    setTutorOpen(true);
  }

  function handleBlockLesson(updated: CourseLesson) {
    reader.replaceLesson(updated);
    if (updated.stable_version !== undefined) requests.acceptVersion(updated.stable_version);
    if (!updated.quiz_id) {
      try { sessionStorage.removeItem(`study-agent:exercise:${courseId}:${lessonId}`); } catch { /* ignore */ }
      setQuiz(null); setResult(null); setExerciseError(""); setFocusedQuestionId(null);
    }
    if (updated.course_id === courseId) {
      setCourse(old => {
        if (!old || old.id !== courseId) return old;
        if ((updated.stable_version ?? 0) < (old.stable_version ?? 0)) return old;
        return {
          ...old,
          stable_version: updated.stable_version ?? old.stable_version,
          lessons: old.lessons?.map(item => (item.id === updated.id ? { ...item, ...updated } : item)),
        };
      });
    }
  }

  return (
    <>
      <Link to={`/courses/${courseId}`} viewTransition={canUseViewTransition()} className="mb-4 inline-flex min-h-11 max-w-full items-center gap-1.5 text-[13px] text-muted md:min-h-0">
        <ArrowLeft size={14} aria-hidden="true" />
        <span title={course.title} className="min-w-0 truncate">{course.title}</span>
      </Link>

      <PageHeader
        title={lesson.title}
        description={lesson.chapter ? `${lesson.chapter} · 第 ${index + 1} 课 / 共 ${lessons.length} 课` : `第 ${index + 1} 课 / 共 ${lessons.length} 课`}
        segments={(
          <div className="flex flex-wrap items-center gap-3 text-[13px] text-muted">
            <LessonStatusBadge status={lesson.status} />
            {v4 && <GenerationBadge status={lesson.generation?.status} />}
            {lesson.exam_weight && <span className="rounded-control bg-accent/15 px-2 py-0.5 text-xs text-accent">考频：{lesson.exam_weight}</span>}
            {minutes && <span className="num">约 {minutes}</span>}
            {lesson.quiz_id && <span>含练习</span>}
          </div>
        )}
      />

      {!v4 && lesson.grounding_mode && lesson.grounding_mode !== "grounded" && (
        <div className="mb-5 flex flex-wrap items-center justify-between gap-3 rounded-panel border border-line bg-surface px-4 py-3 text-sm">
          <div className="min-w-0 flex-1">
            <span className="font-medium text-text">薄资料推演模式（{lesson.grounding_mode}）</span>
            <p className="mt-0.5 text-[13px] text-muted">
              {lesson.grounding_notice || "当前基于目录大纲/真题考纲与通用学科知识讲授，未核对教材原文，可随时补拍本节书页升级为精讲。"}
            </p>
          </div>
          <Button variant="secondary" onClick={() => setAttachOpen(true)}>
            随学随拍：补全本节资料
          </Button>
        </div>
      )}

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_400px]">
        <div className="min-w-0 space-y-6">
          {lesson.status === "not_started" && (
            <div
              role="region"
              aria-label="开始学习本节"
              className="flex flex-col gap-3 rounded-panel border border-line bg-surface px-4 py-3.5 sm:flex-row sm:items-center sm:justify-between"
            >
              <div className="min-w-0">
                <p className="text-sm font-medium text-text">预览模式 · 尚未计入学习进度</p>
                <p className="mt-0.5 text-[13px] text-muted">可先浏览下方讲义内容，准备好后点击开始记录学习。</p>
              </div>
              <Button busy={starting} disabled={starting} onClick={() => void startLesson()} className="shrink-0">
                开始本节课
              </Button>
            </div>
          )}

          <LessonContentCard
            lesson={lesson}
            articleRef={lessonArticleRef}
            regeneratingMode={regeneratingMode}
            onRegenerate={v4 ? undefined : (mode) => void regenerateLesson(mode)}
            onBlockLesson={v4 ? handleBlockLesson : undefined}
            onBlockAsk={v4 ? openScopedTutorWithPrompt : undefined}
          />

          {!examLocked && isRagLesson(lesson) && <RagRetrievalLab key={lesson.id} />}
          <CourseDiscussionHistory key={`${courseId}:${lesson.id}`} courseId={courseId} lessonId={lesson.id}
            lessons={[lesson]} revision={discussionRevision} />

          <LessonMicroCheckPanel courseId={courseId} lesson={lesson} />

          {hasPilotBoard && (
            <div id="slope-transfer-pilot">
              <SlopeTransferPilotCard courseId={courseId} />
            </div>
          )}

          {exerciseBusy && (
            <Card>
              <div role="status" className="flex flex-wrap items-center gap-3">
                <Spinner />
                <div className="min-w-0">
                  <p className="text-sm font-medium text-text">正在根据本节内容出题…</p>
                  <p className="mt-1 text-[13px] text-muted">通常需要 10–30 秒，请稍候。</p>
                </div>
              </div>
            </Card>
          )}

          {exerciseError && !exerciseBusy && (
            <Card>
              <div role="alert" className="flex flex-wrap items-center justify-between gap-3">
                <p className="min-w-0 break-words text-sm text-negative">{exerciseError}</p>
                <Button variant="secondary" onClick={() => void generateExercise()}>重试</Button>
              </div>
            </Card>
          )}

          {quiz && !exerciseBusy && (
            <LessonQuiz
              key={quiz.id}
              quiz={quiz}
              result={result}
              onResult={setResult}
              onRegenerate={() => void generateExercise()}
              regenerateBusy={exerciseBusy}
              onSubmitting={setSubmitting}
              focusedQuestionId={focusedQuestionId}
              guidanceContext={{
                lessonTitle: lesson.title,
                conceptSectionLabel,
                exampleSectionLabel,
                hasPilotBoard,
                hasNextLesson: Boolean(next),
                examLocked,
                onNavigateSection: (sectionLabel) => {
                  const target = findSectionHeadingElement(lessonArticleRef.current, sectionLabel)
                    ?? (typeof document !== "undefined" ? document.getElementById("lesson-content-top") : null);
                  scrollToLessonTarget(target);
                },
                onAskTutor: openScopedTutorWithPrompt,
                onNavigateTransferBoard: () => {
                  if (typeof document !== "undefined") {
                    scrollToLessonTarget(document.getElementById("slope-transfer-pilot"));
                  }
                },
                onContinueNext: () => navigate(nextHref, { viewTransition: canUseViewTransition() }),
                onFocusQuestion: (questionId) => {
                  setFocusedQuestionId(questionId);
                  if (typeof document !== "undefined") {
                    scrollToLessonTarget(document.getElementById(`lesson-question-${questionId}`));
                  }
                },
              }}
            />
          )}

          <div
            role="region"
            aria-label="课时进度操作"
            className="lesson-sticky-actions sticky bottom-[calc(var(--mobile-bottom-nav-height,0px)+8px+env(safe-area-inset-bottom))] z-20 rounded-panel border border-source-border bg-ground/95 px-3.5 py-2.5 shadow-card backdrop-blur-sm sm:px-4 sm:py-3 md:bottom-4"
          >
            <div className="flex flex-col gap-2.5 sm:flex-row sm:items-center sm:justify-between sm:gap-3">
              <div className="min-w-0">
                <p className="text-sm font-medium text-text">{actionTitle}</p>
                <p className="mt-0.5 hidden text-[13px] leading-5 text-muted sm:block">{actionHint}</p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                {!completed && (
                  <Button variant="secondary" busy={exerciseBusy} disabled={submitting || completing} onClick={() => void generateExercise()}>
                    {quiz ? "重新生成练习" : "生成练习"}
                  </Button>
                )}
                {completed && !quiz && (
                  <Button variant="secondary" busy={exerciseBusy} disabled={submitting} onClick={() => void generateExercise()}>再练一套</Button>
                )}
                {completed ? (
                  <Button onClick={() => navigate(nextHref, { viewTransition: canUseViewTransition() })}>{next ? "下一课" : "返回课程"}</Button>
                ) : (
                  <Button
                    busy={completing}
                    disabled={exerciseBusy || submitting}
                    variant={result ? "primary" : "secondary"}
                    onClick={() => void markComplete(!result)}
                  >
                    {result ? "按练习成绩完成" : "自主完成（自评）"}
                  </Button>
                )}
                <Button
                  variant="ghost"
                  disabled={examLocked}
                  aria-expanded={tutorOpen}
                  aria-label={examLocked ? EXAM_ASK_LOCK_TEXT : "问本节"}
                  title={examLocked ? EXAM_ASK_LOCK_TEXT : "围绕本节向 AI 提问"}
                  onClick={() => openScopedTutorWithPrompt("")}
                  className="xl:hidden"
                >
                  {examLocked ? <LockKeyhole size={15} aria-hidden="true" /> : <MessageCircleQuestion size={15} aria-hidden="true" />}
                  {examLocked ? "已锁定问答" : "问本节"}
                </Button>
              </div>
            </div>
          </div>

          {completed && !notePromptDismissed && (
            <div
              role="region"
              aria-label="课后笔记归纳提示"
              className="flex flex-col gap-3 rounded-panel border border-line bg-right-pane px-4 py-3 sm:flex-row sm:items-center sm:justify-between"
            >
              <p className="text-sm text-text">本节学习已完成，需要现在归纳本节笔记吗？</p>
              <div className="flex flex-wrap items-center gap-2">
                <Button variant="ghost" disabled={generatingNote} onClick={() => setNotePromptDismissed(true)}>暂不</Button>
                <Button busy={generatingNote} disabled={generatingNote} onClick={() => void handleGenerateNote()}>
                  {generatingNote ? "正在归纳…" : "归纳本节笔记"}
                </Button>
              </div>
            </div>
          )}
        </div>

        <LessonTutorDrawer courseId={courseId} lessonId={lesson.id} lessonTitle={lesson.title} open={tutorOpen}
          preset={tutorPreset} onClose={() => setTutorOpen(false)} onAnswered={() => setDiscussionRevision(value => value + 1)} />
      </div>

      {attachOpen && (
        <LessonAttachMaterialModal
          courseId={courseId}
          lessonId={lesson.id}
          subjectId={course.subject_id}
          onClose={() => setAttachOpen(false)}
          onAttached={() => {
            setAttachOpen(false);
            void load(false);
          }}
        />
      )}
    </>
  );
}
