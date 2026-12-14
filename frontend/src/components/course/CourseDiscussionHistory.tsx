import { useEffect, useState } from "react";
import { api } from "../../api/client";
import type { CourseDiscussion, CourseLesson } from "../../api/types";
import { courseErrorMessage } from "../../utils/courses";
import { Button } from "../Button";
import { EXAM_ASK_LOCK_TEXT, useExamMode } from "../exam/ExamMode";
import { CourseStudyMarkdown } from "./CourseStudyMarkdown";

function DiscussionItem({ item, lesson, fullCourse }: {
  item: CourseDiscussion;
  lesson?: CourseLesson;
  fullCourse: boolean;
}) {
  const [open, setOpen] = useState(false);
  const block = lesson?.lecture_blocks?.find(row => row.id === item.block_id);
  const label = item.block_id ? (block ? `讲义块 · ${block.title}` : "讲义块提问") : "整节提问";
  const time = new Date(item.created_at);
  return (
    <li className="min-w-0 rounded-row border border-line p-3">
      <details onToggle={event => setOpen(event.currentTarget.open)}>
        <summary className="cursor-pointer font-medium text-text [overflow-wrap:anywhere]">{item.question}</summary>
        {open && <div className="mt-2"><CourseStudyMarkdown content={item.answer} variant="tutor" /></div>}
      </details>
      <div className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-[13px] text-muted [overflow-wrap:anywhere]">
        {fullCourse && <span>{lesson?.title ?? "课程中的课时"}</span>}
        <span>{label}</span>
        {Number.isFinite(time.getTime()) && <time dateTime={item.created_at}>{time.toLocaleString()}</time>}
      </div>
    </li>
  );
}

export function CourseDiscussionHistory({ courseId, lessonId, lessons, revision = 0 }: {
  courseId: string;
  lessonId?: string;
  lessons: CourseLesson[];
  revision?: number;
}) {
  const { locked } = useExamMode();
  const scopeKey = `${courseId}:${lessonId ?? ""}`;
  const [open, setOpen] = useState(false);
  const [scoped, setScoped] = useState<{ scope: string; items: CourseDiscussion[] }>({ scope: scopeKey, items: [] });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const title = lessonId ? "本节讨论记录" : "全课讨论记录";
  const items = scoped.scope === scopeKey ? scoped.items : [];

  useEffect(() => {
    setOpen(false);
    setScoped({ scope: scopeKey, items: [] });
    setError("");
    setLoading(true);
  }, [scopeKey]);

  useEffect(() => {
    if (!open || locked) return;
    const controller = new AbortController();
    setLoading(true);
    setError("");
    void api.courseDiscussions(courseId, lessonId, controller.signal).then(rows => {
      if (!controller.signal.aborted) {
        setScoped({ scope: scopeKey, items: rows.filter(row => !lessonId || row.lesson_id === lessonId) });
      }
    }).catch(cause => {
      if (!controller.signal.aborted) setError(courseErrorMessage(cause, "讨论记录读取失败，请重试。"));
    }).finally(() => {
      if (!controller.signal.aborted) setLoading(false);
    });
    return () => controller.abort();
  }, [courseId, lessonId, scopeKey, open, locked, revision, retry]);

  return (
    <details onToggle={event => setOpen(event.currentTarget.open)} className="min-w-0 rounded-row border border-line bg-ground px-4 py-3 text-sm">
      <summary className="cursor-pointer py-1 font-medium text-text">{title}</summary>
      {open && <div className="space-y-3 pt-2">
        {locked && <p role="status" className="text-muted">{EXAM_ASK_LOCK_TEXT}</p>}
        {!locked && loading && <p role="status" className="text-muted">正在读取讨论记录…</p>}
        {!locked && !loading && (
          error ? <div className="space-y-2">
              <p role="alert" className="break-words text-negative">{error}</p>
              <Button variant="secondary" onClick={() => setRetry(value => value + 1)}>重试读取讨论记录</Button>
          </div> : items.length ? <ol className="space-y-3">
            {items.map(item => <DiscussionItem key={item.id} item={item} fullCourse={!lessonId}
              lesson={lessons.find(row => row.id === item.lesson_id)} />)}
          </ol> : <p className="text-muted">暂无已完成的问答。</p>
        )}
      </div>}
    </details>
  );
}
