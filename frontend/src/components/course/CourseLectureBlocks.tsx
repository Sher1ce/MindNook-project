import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "../../api/client";
import type { CourseBlockRegenerateInput, CourseLectureBlock, CourseLesson } from "../../api/types";
import { courseErrorMessage } from "../../utils/courses";
import { Button } from "../Button";
import { EXAM_ASK_LOCK_TEXT, useExamMode } from "../exam/ExamMode";
import { CourseStudyMarkdown } from "./CourseStudyMarkdown";

type Mode = CourseBlockRegenerateInput["mode"];
type BlockTarget = Pick<CourseLectureBlock, "id" | "title">;
export type TutorPreset = { nonce: number; text: string; block?: BlockTarget };

const blockPrompts = [
  { label: "针对本块追问", text: "" },
  { label: "换个比方", text: "请用另一个具体的比方解释这块讲义。" },
  { label: "变式练习", text: "请围绕这块讲义出一道变式练习，只给题目，先不要给答案或解析。" },
];

export function CourseLectureBlocks({ courseId, lessonId, blocks, onLesson, onAsk }: {
  courseId: string;
  lessonId: string;
  blocks: CourseLectureBlock[];
  onLesson?: (lesson: CourseLesson) => void;
  onAsk?: (prompt: string, block: BlockTarget) => void;
}) {
  const { locked } = useExamMode();
  const inFlight = useRef<AbortController | null>(null);
  const [busy, setBusy] = useState<{ blockId: string; mode: Mode } | "refresh" | null>(null);
  const [status, setStatus] = useState("");
  const [error, setError] = useState("");
  const [needsRefresh, setNeedsRefresh] = useState(false);
  const disabled = !!busy || locked || needsRefresh;

  useEffect(() => {
    inFlight.current?.abort();
    inFlight.current = null;
    setBusy(null);
    setStatus("");
    setError("");
    setNeedsRefresh(false);
    return () => inFlight.current?.abort();
  }, [courseId, lessonId]);

  async function refresh(controller: AbortController) {
    setBusy("refresh");
    try {
      const lesson = await api.courseLesson(courseId, lessonId, controller.signal);
      if (controller.signal.aborted) return;
      onLesson?.(lesson);
      setNeedsRefresh(false);
      setError("");
      setStatus("讲义已有更新，已刷新。请核对后重新选择操作。");
    } catch (cause) {
      if (controller.signal.aborted) return;
      setError(courseErrorMessage(cause, "讲义刷新失败，请刷新后再编辑。"));
    }
  }

  async function update(action?: { block: CourseLectureBlock; mode: Mode }) {
    if (!onLesson || inFlight.current || locked || (action && needsRefresh)) return;
    const controller = new AbortController();
    inFlight.current = controller;
    setError("");
    setStatus("");
    try {
      if (!action) {
        await refresh(controller);
        return;
      }
      const { block, mode } = action;
      setBusy({ blockId: block.id, mode });
      const lesson = await api.regenerateLessonBlock(courseId, lessonId, block.id, {
        expected_version: block.version, mode,
      }, controller.signal);
      if (controller.signal.aborted) return;
      onLesson(lesson);
      setStatus(`「${block.title}」已${mode === "rewrite" ? "重写" : "扩写"}。`);
    } catch (cause) {
      if (controller.signal.aborted) return;
      if (cause instanceof ApiError && cause.status === 409 && cause.code !== "EXAM_ACTIVE") {
        setNeedsRefresh(true);
        await refresh(controller);
      } else {
        setError(courseErrorMessage(cause, "讲义块更新失败，请重试。"));
      }
    } finally {
      if (!controller.signal.aborted) setBusy(null);
      inFlight.current = null;
    }
  }

  return (
    <div className="space-y-6">
      {blocks.map(block => (
        <section key={block.id} id={`lecture-block-${block.id}`} aria-labelledby={`lecture-heading-${block.id}`}
          className="min-w-0 border-b border-line pb-4 last:border-b-0">
          <h2 id={`lecture-heading-${block.id}`} className="mb-3 text-base font-semibold text-text [overflow-wrap:anywhere]">{block.title}</h2>
          <CourseStudyMarkdown content={block.content_md} variant="lesson" />
          {(onLesson || onAsk) && (
            <details className="mt-3 text-[13px]">
              <summary className="w-fit cursor-pointer py-2 font-medium text-muted hover:text-text">讲义块操作</summary>
              {locked && <p className="mb-2 text-muted">{EXAM_ASK_LOCK_TEXT}</p>}
              <div className="flex flex-wrap gap-2">
                {onLesson && (["rewrite", "expand"] as const).map(mode => (
                  <Button key={mode} variant="secondary" disabled={disabled}
                    busy={busy !== null && busy !== "refresh" && busy.blockId === block.id && busy.mode === mode}
                    onClick={() => void update({ block, mode })}>{mode === "rewrite" ? "重写本块" : "扩写本块"}</Button>
                ))}
                {onAsk && blockPrompts.map(prompt => <Button key={prompt.label} variant="ghost" disabled={disabled}
                  onClick={() => onAsk(prompt.text, { id: block.id, title: block.title })}>{prompt.label}</Button>)}
              </div>
            </details>
          )}
        </section>
      ))}
      <div className="space-y-2">
        {busy === "refresh" && <p role="status" className="text-sm text-muted">正在刷新讲义…</p>}
        {status && <p role="status" className="text-sm text-muted [overflow-wrap:anywhere]">{status}</p>}
        {error && <p role="alert" className="text-sm text-negative [overflow-wrap:anywhere]">{error}</p>}
        {needsRefresh && busy !== "refresh" && <Button variant="secondary" disabled={locked} onClick={() => void update()}>刷新讲义</Button>}
      </div>
    </div>
  );
}
