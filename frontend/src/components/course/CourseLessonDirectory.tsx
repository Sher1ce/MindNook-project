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
    <div className="space-y-6">
      {[...chapters].map(([chapter, rows], chapterIdx) => (
        <section key={rows[0].lesson.id} aria-label={chapter ?? `第 ${chapterIdx + 1} 部分`}>
          {hasChapters && (
            <div className="mb-2 flex items-baseline justify-between gap-3 px-1">
              <h3 className="m-0 font-sans text-[13px] font-semibold tracking-[0.01em] text-text [overflow-wrap:anywhere]">
                {chapter ?? "未分章"}
              </h3>
              <span className="num shrink-0 text-[12px] text-muted">{rows.length} 节</span>
            </div>
          )}
          <Card className="overflow-hidden !p-0">
            <ol className="divide-y divide-line/75">
              {rows.map(({ lesson, index }) => {
                const minutes = formatMinutes(lesson.estimated_minutes);
                const isNext = nextId === lesson.id;
                const genStatus = v4 ? lesson.generation?.status : undefined;
                const isQueued = v4 && (genStatus === "pending" || genStatus === "researching" || genStatus === "generating");
                const isFailed = v4 && genStatus === "failed";
                const objectivesSummary = lesson.objectives.map(item => item.trim()).filter(Boolean).slice(0, 2).join(" · ");
                const queuedLabel = genStatus === "pending" ? "待生成" : "生成中";
                return (
                  <li key={lesson.id} className={isNext ? "relative bg-ground before:absolute before:inset-y-2.5 before:left-0 before:w-[3px] before:rounded-r-full before:bg-accent" : undefined}>
                    <Link
                      to={`/courses/${encodeURIComponent(courseId)}/lessons/${encodeURIComponent(lesson.id)}`}
                      viewTransition={canUseViewTransition()}
                      className={`group flex items-center gap-3.5 px-4 py-3.5 transition-colors duration-150 ease-out hover:bg-surface/65 motion-reduce:transition-none sm:gap-4 sm:px-5 sm:py-4 ${
                        isQueued ? "opacity-75" : ""
                      }`}
                    >
                      <span
                        className={`num grid h-7 w-7 shrink-0 place-items-center rounded-control text-[12px] font-semibold transition-colors ${
                          isNext
                            ? "bg-accent/12 text-accent"
                            : "bg-surface text-muted group-hover:bg-active group-hover:text-text"
                        }`}
                        aria-hidden="true"
                      >
                        {String(index + 1).padStart(2, "0")}
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="flex flex-wrap items-center gap-2">
                          <span className="break-words text-[14px] font-semibold leading-snug text-text">{lesson.title}</span>
                          {isNext && (
                            <span className="inline-flex items-center gap-1 rounded-full bg-accent/10 px-2 py-0.5 text-[11px] font-medium text-accent">
                              {lesson.status === "needs_review" ? "建议复习" : "当前可读"}
                            </span>
                          )}
                        </span>
                        {(objectivesSummary || (minutes && (isNext || showAllMinutes)) || lesson.quiz_id) && (
                          <span className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-[12.5px] text-muted">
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
                        className="shrink-0 text-muted/70 transition-transform duration-150 ease-out group-hover:translate-x-0.5 group-hover:text-text motion-reduce:transform-none" />
                    </Link>
                    {isFailed && lesson.generation && (
                      <div className="mx-4 mb-3.5 rounded-row border border-negative/25 bg-surface/60 px-3.5 py-2.5 sm:mx-5">
                        <LessonGenerationRetry key={lesson.generation.attempt} courseId={courseId} generation={lesson.generation} onRefresh={onRefresh} />
                      </div>
                    )}
                  </li>
                );
              })}
            </ol>
          </Card>
        </section>
      ))}
    </div>
  );
}
