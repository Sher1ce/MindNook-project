import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ArrowLeft, Check, CircleAlert } from "lucide-react";
import { api, ApiError } from "../api/client";
import type { Course, Quiz, QuizResult } from "../api/types";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { CourseTutorPanel } from "../components/CourseTutorPanel";
import { EmptyState } from "../components/EmptyState";
import { LessonQuiz } from "../components/LessonQuiz";
import { LessonStatusBadge } from "../components/CourseStatusBadge";
import { MarkdownAnswer } from "../components/MarkdownAnswer";
import { Skeleton } from "../components/Skeleton";
import { Spinner } from "../components/Spinner";
import { useToast } from "../components/Toast";
import { courseErrorMessage, formatMinutes, nextCourseLesson } from "../utils/courses";

export function LessonPage() {
  const { courseId = "", lessonId = "" } = useParams<{ courseId: string; lessonId: string }>();
  const toast = useToast();
  const navigate = useNavigate();
  const [course, setCourse] = useState<Course | null>(null);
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

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    setNotFound(false);
    setQuiz(null);
    setResult(null);
    setExerciseError("");
    try {
      const data = await api.course(courseId);
      setCourse(data);
      const quizId = data.lessons?.find((item) => item.id === lessonId)?.quiz_id;
      if (quizId) {
        try {
          const saved = await api.quiz(quizId);
          setQuiz(saved);
          setResult(saved.last_attempt);
        } catch (cause) {
          setExerciseError(courseErrorMessage(cause, "已有练习加载失败，请重试。"));
        }
      }
    } catch (cause) {
      if (cause instanceof ApiError && cause.status === 404) setNotFound(true);
      toast(cause);
      setError(courseErrorMessage(cause, "课时加载失败，请稍后重试。"));
    } finally {
      setLoading(false);
    }
  }, [courseId, lessonId, toast]);

  useEffect(() => {
    void load();
  }, [load]);

  const refresh = useCallback(async () => {
    try {
      setCourse(await api.course(courseId));
    } catch (cause) {
      toast(cause);
    }
  }, [courseId, toast]);

  async function startLesson() {
    setStarting(true);
    try {
      const state = await api.startLesson(courseId, lessonId);
      setCourse((old) => (old ? {
        ...old,
        lessons: old.lessons?.map((item) => (item.id === lessonId
          ? state.lesson ?? { ...item, status: "in_progress" }
          : item)),
      } : old));
      toast("已开始本节课", "success");
      await refresh();
    } catch (cause) {
      toast(cause);
    } finally {
      setStarting(false);
    }
  }

  async function generateExercise() {
    setExerciseBusy(true);
    setExerciseError("");
    try {
      const data = await api.lessonExercise(courseId, lessonId, !!quiz);
      setQuiz(data);
      setResult(data.last_attempt);
      setCourse((old) => (old ? {
        ...old,
        lessons: old.lessons?.map((item) => (item.id === lessonId ? { ...item, quiz_id: data.id } : item)),
      } : old));
      await refresh();
    } catch (cause) {
      toast(cause);
      setExerciseError(courseErrorMessage(cause, "练习生成失败，请稍后重试。"));
    } finally {
      setExerciseBusy(false);
    }
  }

  async function markComplete() {
    setCompleting(true);
    try {
      const state = await api.completeLesson(courseId, lessonId, result?.score);
      setCourse((old) => (old ? {
        ...old,
        lessons: old.lessons?.map((item) => (item.id === lessonId
          ? state.lesson ?? { ...item, status: "completed" }
          : item)),
      } : old));
      if (state.lesson?.status === "needs_review") toast("得分低于 60，本节课已标记为需复习。");
      else toast("已标记本节课完成", "success");
      await refresh();
    } catch (cause) {
      toast(cause);
    } finally {
      setCompleting(false);
    }
  }

  if (loading) {
    return (
      <>
        <div role="status" aria-label="正在加载课时" className="mb-6 space-y-3">
          <span className="sr-only">正在加载课时</span>
          <div aria-hidden="true" className="h-4 w-32 animate-pulse rounded bg-surface" />
          <div aria-hidden="true" className="h-7 w-72 max-w-full animate-pulse rounded bg-surface" />
          <div aria-hidden="true" className="h-4 w-44 animate-pulse rounded bg-surface" />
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

  if (!course) return null;

  const lessons = course.lessons ?? [];
  const lesson = lessons.find((item) => item.id === lessonId) ?? null;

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
  const nextHref = next ? `/courses/${courseId}/lessons/${next.id}` : `/courses/${courseId}`;
  const actionTitle = completed
    ? "本节课已完成"
    : lesson.status === "not_started"
      ? "开始本节学习"
      : result
        ? `练习得分 ${result.score} 分`
        : lesson.status === "needs_review"
          ? "这节课需要复习"
          : quiz
            ? "完成随堂练习"
            : "读完后做一组练习";
  const actionHint = completed
    ? "可以再生成一套练习复习，或继续下一课。"
    : lesson.status === "not_started"
      ? "点击「开始本节课」把状态标记为进行中，然后阅读内容、生成练习。"
      : result
        ? result.score < 60
          ? "得分低于 60，标记完成后将记为需复习；建议再练一套。"
          : "可以标记本节课完成；之后仍可回来复习。"
        : lesson.status === "needs_review"
          ? "建议重新阅读内容并再练一套，完成后标记完成。"
          : "读完后生成 3–5 道题，提交判分即可标记完成。";

  return (
    <>
      <Link to={`/courses/${courseId}`} className="mb-4 inline-flex min-h-11 max-w-full items-center gap-1.5 text-[13px] text-muted md:min-h-0">
        <ArrowLeft size={14} aria-hidden="true" />
        <span className="min-w-0 truncate">{course.title}</span>
      </Link>

      <div className="mb-5 flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="num text-[13px] text-muted">第 {index + 1} 课 / 共 {lessons.length} 课</p>
          <h1 className="mt-1 max-w-[40ch] break-words text-2xl font-normal text-text">{lesson.title}</h1>
          <div className="mt-2 flex flex-wrap items-center gap-3 text-[13px] text-muted">
            <LessonStatusBadge status={lesson.status} />
            {minutes && <span className="num">约 {minutes}</span>}
            {lesson.quiz_id && <span>含练习</span>}
          </div>
        </div>
      </div>

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_400px]">
        <div className="min-w-0 space-y-6">
          <Card>
            {lesson.objectives.length > 0 && (
              <section aria-labelledby="lesson-objectives" className="mb-5 rounded-row bg-surface p-4">
                <h2 id="lesson-objectives" className="text-sm font-medium text-text">本节目标</h2>
                <ul className="mt-2 space-y-1.5 text-sm text-muted">
                  {lesson.objectives.map((objective, objectiveIndex) => (
                    <li key={`${objectiveIndex}-${objective}`} className="flex items-start gap-2">
                      <Check size={14} className="mt-0.5 shrink-0 text-positive" aria-hidden="true" />
                      <span className="min-w-0 break-words">{objective}</span>
                    </li>
                  ))}
                </ul>
              </section>
            )}
            {lesson.content_md.trim() ? (
              <article aria-label="课时内容">
                <MarkdownAnswer content={lesson.content_md} />
              </article>
            ) : (
              <div className="rounded-row bg-surface px-4 py-8 text-center">
                <CircleAlert className="mx-auto mb-2 text-muted" size={20} aria-hidden="true" />
                <p className="text-sm font-medium text-text">本节课还没有正文</p>
                <p className="mt-1 text-[13px] text-muted">可以重新生成课程，或直接在右侧向 AI 提问。</p>
              </div>
            )}
          </Card>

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
            />
          )}

          <Card>
            <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
              <div className="min-w-0">
                <p className="text-sm font-medium text-text">{actionTitle}</p>
                <p className="mt-1 text-[13px] leading-5 text-muted">{actionHint}</p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                {lesson.status === "not_started" ? (
                  <Button busy={starting} onClick={() => void startLesson()}>开始本节课</Button>
                ) : (
                  <>
                    {!completed && (
                      <Button variant="secondary" busy={exerciseBusy} disabled={submitting || completing} onClick={() => void generateExercise()}>
                        {quiz ? "重新生成练习" : "生成练习"}
                      </Button>
                    )}
                    {completed && !quiz && (
                      <Button variant="secondary" busy={exerciseBusy} disabled={submitting} onClick={() => void generateExercise()}>再练一套</Button>
                    )}
                    {completed ? (
                      <Button onClick={() => navigate(nextHref)}>{next ? "下一课" : "返回课程"}</Button>
                    ) : (
                      <Button busy={completing} disabled={exerciseBusy || submitting || (!!quiz && !result)} variant={result ? "primary" : "secondary"} onClick={() => void markComplete()}>
                        标记完成
                      </Button>
                    )}
                  </>
                )}
              </div>
            </div>
          </Card>
        </div>

        <aside className="min-w-0">
          <CourseTutorPanel courseId={courseId} lessonId={lesson.id} lessonTitle={lesson.title} />
        </aside>
      </div>
    </>
  );
}
