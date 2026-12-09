import { BookOpen, Trash2 } from "lucide-react";
import { Link } from "react-router-dom";
import type { Course } from "../api/types";
import { courseLessonCount, coursePercent, formatCourseDate } from "../utils/courses";
import { subjectStyle } from "../utils/colors";
import { Card } from "./Card";
import { CourseStatusBadge } from "./CourseStatusBadge";
import { ProgressBar } from "./ProgressBar";

export function CourseCard({ course, onDelete }: { course: Course; onDelete?: (course: Course) => void }) {
  const total = courseLessonCount(course);
  const percent = coursePercent(course);
  const updated = formatCourseDate(course.updated_at ?? course.created_at);
  const summary = course.goal ?? course.description;
  const link = (
    <Link
      to={`/courses/${course.id}`}
      className="block h-full min-w-0 rounded-panel"
      aria-label={`打开课程：${course.title}`}
    >
      <Card interactive className="flex h-full flex-col gap-3">
        <div className={`flex items-start justify-between gap-3 ${onDelete ? "min-h-8 items-center pr-10" : ""}`}>
          <span className="flex min-w-0 items-center gap-2 text-[13px] text-muted">
            <span className="subject-dot" style={subjectStyle(course.subject_id)} aria-hidden="true" />
            <span title={course.subject_name ?? "未分学科"} className="truncate">{course.subject_name ?? "未分学科"}</span>
          </span>
          <CourseStatusBadge status={course.status} />
        </div>
        <h2 className="line-clamp-2 break-words text-base font-medium leading-6 text-text">{course.title}</h2>
        {summary && <p className="line-clamp-2 text-[13px] leading-5 text-muted">{summary}</p>}
        <div className="mt-auto pt-2">
          <div className="mb-2 flex items-baseline justify-between gap-3">
            <span className="text-[13px] text-muted">总进度</span>
            <span className="num text-sm text-text">{percent}%</span>
          </div>
          <ProgressBar value={percent} label={`${course.title} 的学习进度`} />
          <div className="mt-3 flex flex-wrap items-center justify-between gap-x-3 gap-y-1 text-[13px] text-muted">
            <span className="inline-flex items-center gap-1.5">
              <BookOpen size={14} aria-hidden="true" />
              <span className="num">{total}</span> 课时
            </span>
            {updated ? <span className="num">更新于 {updated}</span> : <span>查看课程</span>}
          </div>
        </div>
      </Card>
    </Link>
  );
  if (!onDelete) return link;
  return (
    <div className="relative min-w-0">
      {link}
      <button
        type="button"
        aria-label="删除课程"
        title="删除课程"
        className="absolute right-5 top-5 inline-flex h-8 w-8 items-center justify-center rounded-control text-muted hover:bg-surface hover:text-negative"
        onClick={(event) => {
          event.preventDefault();
          event.stopPropagation();
          onDelete(course);
        }}
      >
        <Trash2 size={16} aria-hidden="true" />
      </button>
    </div>
  );
}
