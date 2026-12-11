import { useCallback, useEffect, useMemo, useState } from "react";
import { acceptCourse, CourseRequestGate } from "../utils/courseRequests";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ArrowLeft, ArrowRight, ChevronRight, Target } from "lucide-react";
import { api, ApiError } from "../api/client";
import type { Course } from "../api/types";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { ConfirmActionDialog } from "../components/ConfirmActionDialog";
import { CourseStatusBadge, LessonStatusBadge } from "../components/CourseStatusBadge";
import { EmptyState } from "../components/EmptyState";
import { PageHeader } from "../components/PageHeader";
import { ProgressBar } from "../components/ProgressBar";
import { Skeleton } from "../components/Skeleton";
import { useToast } from "../components/Toast";
import { subjectStyle } from "../utils/colors";
import { useQuickAskRegister } from "../components/quickAsk/QuickAskContext";
import { canUseViewTransition } from "../utils/viewTransition";
import {
  courseCompletedCount, courseErrorMessage, courseLessonCount, coursePercent, formatMinutes, nextCourseLesson,
} from "../utils/courses";

export function CourseDetailPage() {
  const { courseId = "" } = useParams<{ courseId: string }>();
  const toast = useToast();
  const navigate = useNavigate();
  const [course, setCourse] = useState<Course | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notFound, setNotFound] = useState(false);
  const [confirmation, setConfirmation] = useState<{ courseId: string; action: "delete" | "regenerate" } | null>(null);
  // A new course route starts with a fresh request sequence and version floor.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const requests = useMemo(() => new CourseRequestGate(), [courseId]);
  useQuickAskRegister({ course_id: courseId, ...(course?.id === courseId ? { label: course.title, subject_id: course.subject_id ?? undefined } : {}) });

  const load = useCallback(async () => {
    const request = requests.begin();
    setLoading(true);
    setError("");
    setNotFound(false);
    try {
      const data = await api.course(courseId, request.signal);
      if (request.current() && requests.acceptVersion(data.stable_version)) setCourse(old => acceptCourse(old, data, courseId));
    } catch (cause) {
      if (!request.current()) return;
      if (cause instanceof ApiError && cause.status === 404) setNotFound(true);
      toast(cause);
      setError(courseErrorMessage(cause, "课程加载失败，请稍后重试。"));
    } finally {
      if (request.current()) setLoading(false);
    }
  }, [courseId, toast, requests]);

  useEffect(() => {
    void load();
    return () => requests.cancel();
  }, [load, requests]);

  if (loading) {
    return (
      <>
        <div role="status" aria-label="正在加载课程" className="mb-6 space-y-3">
          <span className="sr-only">正在加载课程</span>
          <div aria-hidden="true" className="h-7 w-56 max-w-full animate-pulse rounded bg-surface" />
          <div aria-hidden="true" className="h-4 w-80 max-w-full animate-pulse rounded bg-surface" />
        </div>
        <Skeleton rows={4} rowClassName="h-24" label="正在加载课时" />
      </>
    );
  }

  if (error) {
    return (
      <>
        <Link to="/courses" className="mb-4 inline-flex min-h-11 items-center gap-1.5 text-[13px] text-muted md:min-h-0">
          <ArrowLeft size={14} aria-hidden="true" />全部课程
        </Link>
        <EmptyState
          title={notFound ? "课程不存在或已被删除" : "课程加载失败"}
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
  const total = courseLessonCount(course);
  const completed = courseCompletedCount(course);
  const percent = coursePercent(course);
  const remaining = Math.max(0, total - completed);
  const next = nextCourseLesson(course);
  const lessonHref = (lessonId: string) => `/courses/${course.id}/lessons/${lessonId}`;
  const action = confirmation?.courseId === course.id ? confirmation.action : null;
  const actionLabel = action === "delete" ? "删除课程" : "重新生成课程";

  async function confirmCourseAction() {
    const request = requests.begin();
    if (action === "delete") {
      await api.deleteCourse(courseId);
      if (!request.current()) return;
      toast("课程已删除", "success");
      navigate("/courses");
      return;
    }
    const updated = await api.regenerateCourse(courseId);
    if (!request.current()) return;
    if (requests.acceptVersion(updated.stable_version)) setCourse(old => acceptCourse(old, updated, courseId));
    toast("课程已重新生成", "success");
  }

  return (
    <>
      <PageHeader
        title={course.title}
        description={`${course.subject_name ?? "未分学科"} · 共 ${total} 课时`}
        backTo="/courses"
        overflowActions={<>
          <Button variant="secondary" onClick={() => setConfirmation({ courseId, action: "regenerate" })}>
            重新生成课程
          </Button>
          <Button variant="secondary" className="hover:text-negative" onClick={() => setConfirmation({ courseId, action: "delete" })}>
            删除课程
          </Button>
        </>}
      />

      {action && (
        <ConfirmActionDialog
          title={actionLabel}
          description={action === "delete"
            ? `确定删除《${course.title}》及其课时？此操作无法撤销。知识点、资料和题目会保留。`
            : `重新生成《${course.title}》会替换全部课时并重置课程进度。确定继续吗？`}
          confirmLabel={actionLabel}
          onConfirm={confirmCourseAction}
          onClose={() => setConfirmation(current => current === confirmation ? null : current)}
        />
      )}

      <Card className="mb-6">
        <div className="flex flex-col gap-5 sm:flex-row sm:items-end sm:justify-between">
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[13px] text-muted">
              <span className="inline-flex min-w-0 items-center gap-2">
                <span className="subject-dot" style={subjectStyle(course.subject_id)} aria-hidden="true" />
                <span title={course.subject_name ?? "未分学科"} className="truncate">{course.subject_name ?? "未分学科"}</span>
              </span>
              <span aria-hidden="true">·</span>
              <CourseStatusBadge status={course.status} />
              {course.source_document_ids.length > 0 && (
                <>
                  <span aria-hidden="true">·</span>
                  <span className="num">来自 {course.source_document_ids.length} 份资料</span>
                </>
              )}
            </div>
            <p className="mt-4 flex items-baseline gap-2">
              <span className="num text-[32px] font-normal leading-none text-text">{percent}%</span>
              <span className="text-sm text-muted">总进度</span>
            </p>
            <ProgressBar className="mt-3 max-w-xl" value={percent} label="课程总进度" />
            <p className="num mt-2 text-[13px] text-muted">
              {completed} / {total} 课时已完成{remaining > 0 ? ` · 还剩 ${remaining} 课时` : ""}
            </p>
            {course.goal && (
              <p className="mt-4 flex max-w-2xl items-start gap-2 border-l-2 border-line pl-3 text-sm leading-6 text-muted">
                <Target size={14} className="mt-1 shrink-0" aria-hidden="true" />
                <span className="min-w-0 break-words"><span className="text-text">学习目标：</span>{course.goal}</span>
              </p>
            )}
          </div>
          <div className="flex shrink-0 flex-col items-start gap-1.5 sm:items-end">
            {next
              ? <>
                <Button onClick={() => navigate(lessonHref(next.id), { viewTransition: canUseViewTransition() })}>{completed > 0 ? "继续学习" : "开始学习"}<ArrowRight size={16} aria-hidden="true" /></Button>
                <span className="max-w-56 truncate text-[13px] text-muted" title={next.title}>下一节：{next.title}</span>
              </>
              : total > 0 && completed >= total
                ? <span className="badge-positive inline-flex items-center rounded-control px-3 py-2 text-[13px]">全部课时已完成</span>
                : null}
          </div>
        </div>
      </Card>

      <section aria-labelledby="course-lessons-title">
        <div className="mb-3 flex items-center justify-between gap-3">
          <h2 id="course-lessons-title" className="text-[15px] font-semibold text-text">课时</h2>
          <span className="num text-[13px] text-muted">{lessons.length || total} 节</span>
        </div>
        {lessons.length ? (
          <Card className="overflow-hidden !p-0">
            <ol className="divide-y divide-line">
              {lessons.map((lesson, index) => {
                const minutes = formatMinutes(lesson.estimated_minutes);
                return (
                  <li key={lesson.id}>
                    <Link
                      to={lessonHref(lesson.id)}
                      viewTransition={canUseViewTransition()}
                      className="group flex items-center gap-3 px-4 py-4 transition-colors duration-150 ease-out hover:bg-surface sm:gap-4 sm:px-5"
                    >
                      <span className="num w-6 shrink-0 text-[13px] text-muted" aria-hidden="true">
                        {String(index + 1).padStart(2, "0")}
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="block break-words text-sm font-medium text-text">{lesson.title}</span>
                        <span className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-[13px] text-muted">
                          {minutes && <span className="num">约 {minutes}</span>}
                          {lesson.objectives.length > 0 && <span className="num">{lesson.objectives.length} 个目标</span>}
                          {lesson.quiz_id && <span>含练习</span>}
                        </span>
                      </span>
                      <LessonStatusBadge status={lesson.status} />
                      <ChevronRight size={16} aria-hidden="true" className="shrink-0 text-muted transition-transform duration-150 ease-out group-hover:translate-x-0.5" />
                    </Link>
                  </li>
                );
              })}
            </ol>
          </Card>
        ) : (
          <EmptyState
            title="课程还没有课时"
            description="生成时没有返回课时内容，重新生成一次通常就能补全。"
            action={(
              <div className="flex flex-wrap items-center justify-center gap-2">
                <Button onClick={() => setConfirmation({ courseId, action: "regenerate" })}>重新生成课程</Button>
                <Link to="/courses" className="button-secondary inline-flex h-9 items-center justify-center rounded-control px-4 text-sm font-medium text-text">
                  返回课程列表
                </Link>
              </div>
            )}
          />
        )}
      </section>
    </>
  );
}
