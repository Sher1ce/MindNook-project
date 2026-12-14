import type { RefObject } from "react";
import { Check, CircleAlert } from "lucide-react";
import type { CourseLesson } from "../api/types";
import { Button } from "./Button";
import { Card } from "./Card";
import { CourseLectureBlocks, type TutorPreset } from "./course/CourseLectureBlocks";
import { MarkdownAnswer } from "./MarkdownAnswer";

export type RegenerationMode = "rewrite" | "expand_examples";

export function LessonContentCard({
  lesson,
  articleRef,
  regeneratingMode,
  onRegenerate,
  onBlockLesson,
  onBlockAsk,
}: {
  lesson: CourseLesson;
  articleRef: RefObject<HTMLElement>;
  regeneratingMode: RegenerationMode | null;
  onRegenerate?: (mode: RegenerationMode) => void;
  onBlockLesson?: (lesson: CourseLesson) => void;
  onBlockAsk?: (prompt: string, block: NonNullable<TutorPreset["block"]>) => void;
}) {
  return (
    <Card>
      {lesson.generation?.notice && <p className="mb-4 break-words text-[13px] text-muted">{lesson.generation.notice}</p>}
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
      {(lesson.content_md.trim() || !!lesson.lecture_blocks?.length) ? (
        <article id="lesson-content-top" ref={articleRef} aria-label="课时内容" className="relative">
          <div className="lesson-read-progress -mx-4 mb-3 sm:-mx-6" aria-hidden="true"><span /></div>
          {lesson.lecture_blocks?.length ? (
            <CourseLectureBlocks key={`${lesson.course_id}:${lesson.id}`} courseId={lesson.course_id ?? ""} lessonId={lesson.id}
              blocks={lesson.lecture_blocks} onLesson={onBlockLesson} onAsk={onBlockAsk} />
          ) : <MarkdownAnswer content={lesson.content_md} variant="lesson" />}
        </article>
      ) : (
        <div id="lesson-content-top" className="rounded-row bg-surface px-4 py-8 text-center">
          <CircleAlert className="mx-auto mb-2 text-muted" size={20} aria-hidden="true" />
          <p className="text-sm font-medium text-text">本节课还没有正文</p>
          <p className="mt-1 text-[13px] text-muted">可以生成本节讲义，或向 AI 提问。</p>
        </div>
      )}
      {onRegenerate && <div role="group" aria-label="讲义编辑" className="mt-6 flex flex-wrap items-center justify-between gap-2 border-t border-line pt-4">
        <span className="text-[13px] text-muted">觉得讲得不够透彻？可微调本节讲义</span>
        <div className="flex flex-wrap gap-2">
          <Button
            variant="secondary"
            busy={regeneratingMode === "rewrite"}
            disabled={regeneratingMode !== null}
            onClick={() => onRegenerate("rewrite")}
          >
            {regeneratingMode === "rewrite" ? "正在重写本节…" : "AI 重写本节"}
          </Button>
          <Button
            variant="secondary"
            busy={regeneratingMode === "expand_examples"}
            disabled={regeneratingMode !== null}
            onClick={() => onRegenerate("expand_examples")}
          >
            {regeneratingMode === "expand_examples" ? "正在补充例题…" : "补充例题与代码"}
          </Button>
        </div>
      </div>}
    </Card>
  );
}
