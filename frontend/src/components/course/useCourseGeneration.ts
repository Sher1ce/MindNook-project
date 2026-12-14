import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { api, ApiError } from "../../api/client";
import type { Course, CourseGenerationSnapshot } from "../../api/types";
import { courseErrorMessage, isGenerationActive, isV4Course } from "../../utils/courses";

type Entry = { snapshot?: CourseGenerationSnapshot; error?: string };
const pollDelay = 2500;
const errorDelay = 6000;

export function useCourseGeneration(courses: Course[], lessonId?: string) {
  const targets = courses.filter(isV4Course);
  const targetKey = JSON.stringify(targets.map(course => course.id));
  const latest = useRef(targets);
  const entries = useRef<Record<string, Entry>>({});
  const forced = useRef(new Set<string>());
  const requiredVersions = useRef(new Map<string, number>());
  const wake = useRef<(() => void) | null>(null);
  const [results, setResults] = useState(entries.current);

  useLayoutEffect(() => {
    latest.current = targets;
    wake.current?.();
  });

  useEffect(() => {
    const ids = new Set<string>(JSON.parse(targetKey));
    if (!ids.size) return;
    forced.current = new Set([...forced.current].filter(id => ids.has(id)));
    const due = new Map<string, number>();
    const inaccessible = new Set<string>();
    let timer: number | undefined;
    let controller: AbortController | null = null;
    let stopped = false;

    function needsQuery(course: Course) {
      if (forced.current.has(course.id)) return true;
      if (inaccessible.has(course.id)) return false;
      const snapshot = entries.current[course.id]?.snapshot;
      if ((requiredVersions.current.get(course.id) ?? 0) > (snapshot?.generation_version ?? 0)) return true;
      if (snapshot && snapshot.generation_version >= (course.generation_version ?? 0)) {
        return snapshot.has_active && (!lessonId || isGenerationActive(snapshot.lessons.find(lesson => lesson.lesson_id === lessonId)?.status));
      }
      const lessons = course.lessons;
      return !lessons?.length || lessons.some(lesson => (!lessonId || lesson.id === lessonId)
        && (!lesson.generation || isGenerationActive(lesson.generation.status)));
    }

    function schedule() {
      window.clearTimeout(timer);
      if (stopped || document.hidden || controller) return;
      const queue = latest.current.filter(course => ids.has(course.id) && needsQuery(course));
      if (!queue.length) return;
      const readyAt = (id: string) => forced.current.has(id) ? 0 : due.get(id) ?? 0;
      queue.sort((a, b) => readyAt(a.id) - readyAt(b.id));
      const id = queue[0]!.id;
      timer = window.setTimeout(() => void query(id), Math.max(0, readyAt(id) - Date.now()));
    }

    async function query(id: string) {
      if (stopped || document.hidden || controller) return;
      const request = new AbortController();
      controller = request;
      forced.current.delete(id);
      let entry: Entry | undefined;
      try {
        const snapshot = await api.courseGenerationStatus(id, request.signal);
        inaccessible.delete(id);
        const version = Math.max(requiredVersions.current.get(id) ?? 0, entries.current[id]?.snapshot?.generation_version ?? 0,
          latest.current.find(course => course.id === id)?.generation_version ?? 0);
        if (snapshot.generation_version >= version) {
          requiredVersions.current.delete(id);
          entry = { snapshot };
        }
      } catch (cause) {
        if (cause instanceof ApiError && [401, 403, 404].includes(cause.status)) inaccessible.add(id);
        if (!request.signal.aborted) entry = { ...entries.current[id], error: courseErrorMessage(cause, "生成状态暂时无法查询。") };
      } finally {
        controller = null;
      }
      if (stopped) return;
      if (request.signal.aborted) forced.current.add(id);
      else {
        due.set(id, Date.now() + (entry?.error ? errorDelay : pollDelay));
        if (entry) {
          entries.current = { ...entries.current, [id]: entry };
          setResults(entries.current);
        }
      }
      schedule();
    }

    function onVisibility() {
      if (document.hidden) controller?.abort();
      else due.clear();
      schedule();
    }

    wake.current = schedule;
    document.addEventListener("visibilitychange", onVisibility);
    schedule();
    return () => {
      stopped = true;
      wake.current = null;
      controller?.abort();
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [targetKey, lessonId]);

  const refresh = useCallback((id: string, minVersion = 0) => {
    if (!latest.current.some(course => course.id === id)) return;
    if (minVersion > (requiredVersions.current.get(id) ?? 0)) requiredVersions.current.set(id, minVersion);
    forced.current.add(id);
    wake.current?.();
  }, []);
  return { results, refresh };
}

export function currentGeneration(course: Course, entry?: Entry) {
  const snapshot = entry?.snapshot;
  return snapshot && snapshot.generation_version >= (course.generation_version ?? 0) ? snapshot : undefined;
}

export function withCourseGeneration(course: Course, entry?: Entry): Course {
  const snapshot = currentGeneration(course, entry);
  if (!snapshot || !course.lessons?.length) return course;
  const byLesson = new Map(snapshot.lessons.map(lesson => [lesson.lesson_id, lesson]));
  return { ...course, generation_version: snapshot.generation_version,
    lessons: course.lessons.map(lesson => ({ ...lesson, generation: byLesson.get(lesson.id) ?? lesson.generation })) };
}
