import { useEffect } from "react";
import { CourseTutorPanel } from "../CourseTutorPanel";
import type { TutorPreset } from "./CourseLectureBlocks";

export function LessonTutorDrawer({ courseId, lessonId, lessonTitle, open, preset, onClose, onAnswered }: {
  courseId: string;
  lessonId: string;
  lessonTitle: string;
  open: boolean;
  preset: TutorPreset | null;
  onClose: () => void;
  onAnswered: () => void;
}) {
  useEffect(() => {
    if (!open) return;
    const onKeyDown = (event: KeyboardEvent) => { if (event.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  return (
    <aside
      aria-label="本节 AI 助教"
      onClick={event => { if (open && event.target === event.currentTarget) onClose(); }}
      className={open
        ? "fixed inset-0 z-50 flex items-end justify-center bg-black/35 p-0 sm:items-center sm:p-4 xl:static xl:z-auto xl:block xl:min-w-0 xl:bg-transparent xl:p-0"
        : "hidden min-w-0 xl:block"}
    >
      <div className={open
        ? "max-h-[88dvh] w-full overflow-y-auto overscroll-contain rounded-t-panel shadow-float sm:max-w-lg sm:rounded-panel xl:max-h-none xl:w-auto xl:overflow-visible xl:rounded-none xl:shadow-none"
        : "min-w-0"}
      >
        <CourseTutorPanel key={`${courseId}:${lessonId}`} courseId={courseId} lessonId={lessonId} lessonTitle={lessonTitle}
          presetDraft={preset} onCloseMobile={onClose} onAnswered={onAnswered} />
      </div>
    </aside>
  );
}
