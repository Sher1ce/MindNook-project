import { ChevronRight } from "lucide-react";
import { Link } from "react-router-dom";
import type { CourseLesson } from "../../api/types";
import { formatMinutes } from "../../utils/courses";
import { canUseViewTransition } from "../../utils/viewTransition";
import { Card } from "../Card";
import { LessonStatusBadge } from "../CourseStatusBadge";
import { GenerationBadge, LessonGenerationRetry } from "./CourseGenerationStatus";

export function CourseLessonDirectory({ courseId, lessons, nextId, v4, onRefresh }: {
  courseId: string;
  lessons: CourseLesson[];
  nextId?: string;
  v4: boolean;
  onRefresh: (minVersion?: number) => void;
}) {
  const chapters = new Map<string | null, { lesson: CourseLesson; index: number }[]>();
  lessons.forEach((lesson, index) => {
    const chapter = lesson.chapter ?? null;
    const rows = chapters.get(chapter);
    if (rows) rows.push({ lesson, index });
    else chapters.set(chapter, [{ lesson, index }]);
  });
  const hasChapters = [...chapters.keys()].some(chapter => chapter !== null);
  const minuteValues = new Set(lessons.map(lesson => formatMinutes(lesson.estimated_minutes)).filter(Boolean));
  const showAllMinutes = minuteValues.size > 1;

  return (
    <Card className="overflow-hidden !p-0">
      {[...chapters].map(([chapter, rows]) => (
        <div key={rows[0].lesson.id} className="border-b border-line last:border-b-0">
          {hasChapters && <h3 className="bg-surface px-4 py-2.5 text-sm font-semibold text-text [overflow-wrap:anywhere] sm:px-5">{chapter ?? "未分章"}</h3>}
          <ol className="divide-y divide-line">
            {rows.map(({ lesson, index }) => {
              const minutes = formatMinutes(lesson.estimated_minutes);
              const isNext = nextId === lesson.id;
              const genStatus = v4 ? lesson.generation?.status : undefined;
              const isQueued = v4 && (genStatus === "pending" || genStatus === "researching" || genStatus === "generating");
              const isFailed = v4 && genStatus === "failed";
              const objectivesSummary = lesson.objectives.map(item => item.trim()).filter(Boolean).slice(0, 2).join(" · ");
              const queuedLabel = genStatus === "pending" ? "待生成" : "生成中";
              return (
                <li key={lesson.id}>
                  <Link
                    to={`/courses/${encodeURIComponent(courseId)}/lessons/${encodeURIComponent(lesson.id)}`}
                    viewTransition={canUseViewTransition()}
                    className={`group flex items-center gap-3 px-4 py-3.5 transition-colors duration-150 ease-out hover:bg-surface motion-reduce:transition-none sm:gap-4 sm:px-5 sm:py-4 ${
                      isNext ? "border-l-2 border-l-accent bg-surface/80" : isQueued ? "opacity-75" : ""
                    }`}
                  >
                    <span className={`num w-6 shrink-0 text-[13px] ${isNext ? "font-semibold text-accent" : "text-muted"}`} aria-hidden="true">
                      {String(index + 1).padStart(2, "0")}
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="block break-words text-sm font-medium text-text">{lesson.title}</span>
                      {(isNext || objectivesSummary || (minutes && (isNext || showAllMinutes)) || lesson.quiz_id) && (
                        <span className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-[13px] text-muted">
                          {isNext && <span className="font-medium text-accent">{lesson.status === "needs_review" ? "建议复习" : "当前可读"}</span>}
                          {objectivesSummary && (
                            <span className="min-w-0 max-w-full truncate" title={lesson.objectives.join(" · ")}>
                              {objectivesSummary}
                            </span>
                          )}
                          {minutes && (isNext || showAllMinutes) && <span className="num shrink-0">约 {minutes}</span>}
                          {lesson.quiz_id && <span className="shrink-0">含练习</span>}
                        </span>
                      )}
                    </span>
                    <span className="flex shrink-0 flex-col items-end gap-1">
                      {isFailed ? (
                        <GenerationBadge status="failed" />
                      ) : isQueued ? (
                        <span className="text-xs text-muted">{queuedLabel}</span>
                      ) : (
                        <LessonStatusBadge status={lesson.status} />
                      )}
                    </span>
                    <ChevronRight size={16} aria-hidden="true"
                      className="shrink-0 text-muted transition-transform duration-150 ease-out group-hover:translate-x-0.5 motion-reduce:transform-none" />
                  </Link>
                  {isFailed && lesson.generation && (
                    <div className="px-4 pb-3 sm:px-5">
                      <LessonGenerationRetry key={lesson.generation.attempt} courseId={courseId} generation={lesson.generation} onRefresh={onRefresh} />
                    </div>
                  )}
                </li>
              );
            })}
          </ol>
        </div>
      ))}
    </Card>
  );
}
