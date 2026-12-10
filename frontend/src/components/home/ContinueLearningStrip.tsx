import { useEffect, useState, type CSSProperties, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { BookOpen, ListTodo } from "lucide-react";
import { api } from "../../api/client";
import type { Course, DailyPlan } from "../../api/types";
import { courseCompletedCount, courseLessonCount, coursePercent, nextCourseLesson } from "../../utils/courses";
import { isPlanTaskCompleted, planKindMetaOf, planSourceText, planTaskHref } from "../../utils/dailyPlan";
import { subjectStyle } from "../../utils/colors";
import { Skeleton } from "../Skeleton";

type ContinueItem = {
  key: string;
  icon: ReactNode;
  dot?: CSSProperties;
  title: string;
  lessonTitle?: string;
  meta: string;
  href: string;
  action: string;
};

function timeOf(course: Course): number {
  const parsed = Date.parse(course.updated_at ?? course.created_at ?? "");
  return Number.isFinite(parsed) ? parsed : 0;
}

/** 最近学的那门课：优先「有进度但没学完」，按更新时间取最近一门。 */
function recentCourse(courses: Course[]): Course | null {
  const unfinished = courses.filter((course) => coursePercent(course) < 100);
  if (!unfinished.length) return null;
  const started = unfinished.filter((course) => coursePercent(course) > 0);
  const pool = started.length ? started : unfinished;
  return [...pool].sort((a, b) => timeOf(b) - timeOf(a))[0] ?? null;
}

function courseItem(course: Course): ContinueItem {
  const lesson = nextCourseLesson(course);
  // 列表接口不带 lessons：进度对象里的 next_lesson / next_lesson_id 才是「下一讲」的权威来源。
  const progress = course.progress && typeof course.progress === "object" ? course.progress : null;
  const lessonId = lesson?.id ?? course.next_lesson_id ?? progress?.next_lesson_id ?? progress?.next_lesson?.id ?? null;
  const lessonTitle = lesson?.title ?? progress?.next_lesson_title ?? progress?.next_lesson?.title ?? "";
  const base = `/courses/${encodeURIComponent(course.id)}`;
  const percent = coursePercent(course);
  const meta = [
    course.subject_name,
    `${courseCompletedCount(course)}/${courseLessonCount(course)} 课时`,
    lessonTitle ? `下一讲 ${lessonTitle}` : "",
  ].filter(Boolean).join(" · ");
  return {
    key: `course:${course.id}`,
    icon: <BookOpen size={16} aria-hidden="true" />,
    dot: subjectStyle(course.subject_id),
    title: course.title,
    lessonTitle,
    meta: percent > 0 ? `${meta} · ${percent}%` : meta,
    href: lessonId ? `${base}/lessons/${encodeURIComponent(lessonId)}` : base,
    action: lessonId ? "继续" : "查看",
  };
}

/** 今天还没做完的第一条任务：比「还剩 N 项」更具体，点一下直达该做的事。 */
function planItem(plan: DailyPlan | null): ContinueItem | null {
  const task = (plan?.tasks ?? []).find((entry) => !isPlanTaskCompleted(entry));
  if (!task) return null;
  const kind = planKindMetaOf(task.kind);
  const point = task.target_point_name?.trim() || task.point_name?.trim() || "";
  const minutes = typeof task.minutes === "number" && task.minutes > 0 ? `${task.minutes} 分钟` : "";
  return {
    key: `task:${task.id}`,
    icon: <ListTodo size={16} aria-hidden="true" />,
    title: point ? `${kind.label}：${point}` : kind.label,
    meta: [planSourceText(task), minutes].filter(Boolean).join(" · "),
    href: planTaskHref(task) ?? "/practice?tab=today",
    action: kind.action || "去做",
  };
}

/**
 * 首页「继续学习」条：只给 1–2 项「接着上次」，每项一个动作。
 * 数据全部来自已有接口（课程列表由页面传入、今日计划前端自取），不新开后端接口。
 */
export function ContinueLearningStrip({ courses }: { courses: Course[] }) {
  const [plan, setPlan] = useState<DailyPlan | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let live = true;
    setLoading(true);
    void api.learningPlan({ mode: "normal" })
      .then((data) => { if (live) setPlan(data); })
      .catch(() => { if (live) setPlan(null); })
      .finally(() => { if (live) setLoading(false); });
    return () => { live = false; };
  }, []);

  const course = recentCourse(courses);
  const items = [course ? courseItem(course) : null, planItem(plan)].filter((item): item is ContinueItem => item !== null).slice(0, 2);

  return (
    <section aria-labelledby="continue-learning-title" className="b-card mb-6 p-5">
      <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="continue-learning-title" className="text-lg font-semibold text-text">继续学习</h2>
        <span className="text-[13px] text-muted">接着上次</span>
      </div>
      {loading && !items.length ? (
        <div role="status" aria-label="正在加载继续学习" className="py-2"><Skeleton rows={1} /></div>
      ) : items.length ? (
        <ul className="space-y-2">
          {items.map((item) => (
            <li key={item.key} className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-2 rounded-row bg-surface px-4 py-3">
              {item.dot
                ? <span className="subject-dot shrink-0" style={item.dot} aria-hidden="true" />
                : <span className="shrink-0 text-muted" aria-hidden="true">{item.icon}</span>}
              <div className="min-w-0 flex-1">
                <p className="line-clamp-2 break-words text-sm font-medium text-text">{item.title}</p>
                {item.meta && <p className="num mt-1 line-clamp-2 break-words text-[13px] leading-5 text-muted">{item.meta}</p>}
              </div>
              <Link
                to={item.href}
                className="inline-flex min-h-11 shrink-0 items-center rounded-control border border-line bg-ground px-4 text-[13px] font-medium text-accent hover:border-control"
              >
                {item.action}
              </Link>
            </li>
          ))}
        </ul>
      ) : (
        <div className="flex flex-wrap items-center gap-3 rounded-row bg-surface px-4 py-3">
          <p className="min-w-0 flex-1 break-words text-[13px] text-muted">还没有进行中的学习。选一门课，从第一讲开始。</p>
          <Link to="/courses" className="inline-flex min-h-11 shrink-0 items-center rounded-control border border-line bg-ground px-4 text-[13px] font-medium text-accent hover:border-control">
            去看课程
          </Link>
        </div>
      )}
    </section>
  );
}

/** 供首页聚焦主卡复用：最近一门未学完的课 / 今日第一条未完成任务。 */
export function courseHeroItem(courses: Course[]): ContinueItem | null {
  const course = recentCourse(courses);
  return course ? courseItem(course) : null;
}
export function planHeroItem(plan: DailyPlan | null): ContinueItem | null { return planItem(plan); }
