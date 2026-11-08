import type { Course, CourseLessonState } from "../api/types";

/** Every read/write shares a sequence; canceled work cannot change data, errors or loading. */
export class CourseRequestGate {
  private sequence = 0;
  private controller: AbortController | null = null;
  private version = 0;
  acceptVersion(version = 0) {
    if (version < this.version) return false;
    this.version = version;
    return true;
  }
  begin() {
    this.cancel();
    const sequence = this.sequence;
    const controller = new AbortController();
    this.controller = controller;
    return { signal: controller.signal, current: () => sequence === this.sequence && !controller.signal.aborted };
  }
  cancel() {
    this.sequence += 1;
    this.controller?.abort();
    this.controller = null;
  }
}

export function acceptCourse(old: Course | null, incoming: Course, courseId: string): Course | null {
  if (incoming.id !== courseId) return old;
  if (old?.id === incoming.id && (old.stable_version ?? 0) > (incoming.stable_version ?? 0)) return old;
  return incoming;
}

export function applyLessonState(old: Course | null, state: CourseLessonState, courseId: string): Course | null {
  if (!old || old.id !== courseId || state.lesson?.course_id !== courseId) return old;
  const version = state.stable_version ?? state.progress?.stable_version ?? state.lesson.stable_version ?? 0;
  if (version < (old.stable_version ?? 0) || (state.progress?.course_id && state.progress.course_id !== courseId)) return old;
  return { ...old, stable_version: version, progress: state.progress,
    status: state.progress?.status ?? old.status,
    completed_lessons: state.progress?.completed ?? old.completed_lessons,
    percent: state.progress?.percent ?? old.percent,
    lessons: old.lessons?.map(item => item.id === state.lesson?.id ? state.lesson : item) };
}
