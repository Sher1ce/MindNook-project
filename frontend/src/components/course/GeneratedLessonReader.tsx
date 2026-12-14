import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../api/client";
import type { CourseLesson } from "../../api/types";
import { courseErrorMessage, isGenerationActive } from "../../utils/courses";
import { Button } from "../Button";
import { Card } from "../Card";
import { PageHeader } from "../PageHeader";
import { GenerationBadge, GenerationQuery, LessonGenerationRetry } from "./CourseGenerationStatus";

type ReaderState = { key: string; lesson?: CourseLesson; error?: string };

export function useGeneratedLesson(courseId: string, lesson: CourseLesson | null) {
  const lessonId = lesson?.id;
  const attempt = lesson?.generation?.attempt;
  const key = lesson?.generation?.status === "ready" ? JSON.stringify([courseId, lessonId, attempt]) : null;
  const [result, setResult] = useState<ReaderState | null>(null);
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    if (!key || !lessonId) return;
    const controller = new AbortController();
    void api.courseLesson(courseId, lessonId, controller.signal).then(data => {
      if (controller.signal.aborted) return;
      if (data.generation?.status !== "ready") {
        setResult({ key, error: "本节讲义尚未就绪，请查询最新生成状态。" });
      } else {
        setResult({ key, lesson: data });
      }
    }).catch(cause => {
      if (!controller.signal.aborted) setResult({ key, error: courseErrorMessage(cause, "讲义加载失败，请重试。") });
    });
    return () => controller.abort();
  }, [key, courseId, lessonId, revision]);

  return {
    lesson: key && result?.key === key ? result.lesson : undefined,
    error: key && result?.key === key ? result.error : undefined,
    replaceLesson: (updated: CourseLesson) => { if (key) setResult({ key, lesson: updated }); },
    reload: () => { setResult(null); setRevision(value => value + 1); },
  };
}

export function GeneratedLessonPending({ courseId, lesson, readerError, queryError, onReload, onRefresh }: {
  courseId: string;
  lesson: CourseLesson;
  readerError?: string;
  queryError?: string;
  onReload: () => void;
  onRefresh: (minVersion?: number) => void;
}) {
  const generation = lesson.generation;
  const status = generation?.status ?? "pending";
  return (
    <>
      <PageHeader title={lesson.title} description={`第 ${lesson.order_index} 课`} backTo={`/courses/${encodeURIComponent(courseId)}`} />
      <Card className="space-y-3">
        <div role="status" className="space-y-2">
          <GenerationBadge status={status} />
          {isGenerationActive(status) && <p className="text-sm text-muted">本节讲义正在准备，就绪后可直接阅读。</p>}
          {status === "ready" && !readerError && <p className="text-sm text-muted">正在读取本节讲义…</p>}
        </div>
        {generation?.status === "failed" && <LessonGenerationRetry key={generation.attempt} courseId={courseId} generation={generation} onRefresh={onRefresh} />}
        {readerError && <div className="space-y-2">
          <p role="alert" className="break-words text-sm text-negative">{readerError}</p>
          <Button variant="secondary" onClick={onReload}>重试读取讲义</Button>
        </div>}
        <div className="flex flex-wrap items-center gap-3">
          <GenerationQuery error={queryError} onRefresh={() => onRefresh()} />
          <Link to={`/courses/${encodeURIComponent(courseId)}`} className="inline-flex min-h-9 items-center text-[13px] font-medium text-accent hover:underline">查看其他课时</Link>
        </div>
      </Card>
    </>
  );
}
