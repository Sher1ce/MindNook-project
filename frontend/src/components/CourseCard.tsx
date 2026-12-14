import { ArrowRight, BookOpen, Trash2 } from "lucide-react";
import { Link } from "react-router-dom";
import type { Course, CourseGenerationSnapshot } from "../api/types";
import {
  courseActionLabel, courseCompletedCount, courseGroundingLabel, courseLessonCount,
  courseNextLessonTitle, coursePercent, formatCourseDate, isV4Course,
} from "../utils/courses";
import { subjectStyle } from "../utils/colors";
import { Card } from "./Card";
import { CourseStatusBadge } from "./CourseStatusBadge";
import { ProgressBar } from "./ProgressBar";
import { CourseGenerationProgress } from "./course/CourseGenerationStatus";

export function CourseCard({ course, generation, onDelete }: { course: Course; generation?: CourseGenerationSnapshot; onDelete?: (course: Course) => void }) {
  const total = courseLessonCount(course);
  const completed = courseCompletedCount(course);
  const percent = coursePercent(course);
  const updated = formatCourseDate(course.updated_at ?? course.created_at);
  const summary = course.goal ?? course.description;
  const v4 = isV4Course(course);
  const progress = course.progress && typeof course.progress === "object" ? course.progress : null;
  const nextLessonId = course.next_lesson_id ?? progress?.next_lesson_id ?? progress?.next_lesson?.id;
  const nextTitle = v4 && !generation?.lessons.some(lesson => lesson.status === "ready"
    && lesson.lesson_id === nextLessonId) ? null : courseNextLessonTitle(course);
  const groundingLabel = courseGroundingLabel(course);
  const actionLabel = v4 ? "查看课程" : courseActionLabel(course);
  const sourceLabel = course.source_document_ids.length > 0
    ? `${course.source_document_ids.length} 份资料`
    : groundingLabel ?? "主题路径";

  const link = (
    <Link
      to={`/courses/${course.id}`}
      className="group block h-full min-w-0 rounded-panel"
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

        <h2 className="line-clamp-2 break-words text-[17px] font-semibold leading-snug tracking-[-0.01em] text-text">
          {course.title}
        </h2>

        {summary && <p className="line-clamp-2 text-[13px] leading-5 text-muted">{summary}</p>}
        {v4 && <CourseGenerationProgress counts={generation?.counts} total={total} compact />}

        <div className="mt-auto pt-2">
          <div className="mb-2 flex items-baseline justify-between gap-3 text-[13px]">
            <span className="num text-muted">
              {total > 0 ? `已学 ${completed} / ${total} 课时` : "待规划课时"}
              {sourceLabel ? ` · ${sourceLabel}` : ""}
            </span>
            <span className="num shrink-0 text-sm font-medium text-text">{percent}%</span>
          </div>
          <ProgressBar
            value={percent}
            tone={course.status === "completed" ? "positive" : "accent"}
            label={`${course.title} 的学习进度`}
          />
          <div className="mt-3 flex items-center justify-between gap-3 border-t border-rule pt-3 text-[13px]">
            <span className="min-w-0 flex-1 truncate text-muted" title={nextTitle ?? updated ?? undefined}>
              {nextTitle ? (
                <>
                  <BookOpen size={13} className="mr-1.5 inline-block -translate-y-px text-muted" aria-hidden="true" />
                  下一节：{nextTitle}
                </>
              ) : updated ? (
                <span className="num">更新于 {updated}</span>
              ) : (
                "按课时逐节推进"
              )}
            </span>
            <span className="inline-flex shrink-0 items-center gap-1 font-medium text-accent">
              {actionLabel}
              <ArrowRight
                size={14}
                aria-hidden="true"
                className="transition-transform duration-150 ease-out group-hover:translate-x-0.5 motion-reduce:transform-none motion-reduce:transition-none"
              />
            </span>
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
        className="absolute right-4 top-4 inline-flex h-9 w-9 items-center justify-center rounded-control text-muted transition-colors duration-150 hover:bg-surface hover:text-negative motion-reduce:transition-none"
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
