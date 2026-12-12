import type { CourseGenerateInput } from "../api/types";

const storageKey = "study-agent:pending-course-generation";
export interface PendingCourseGeneration { input: CourseGenerateInput; startedAt: string }

export function pendingCourseGeneration(): PendingCourseGeneration | null {
  try {
    const value = JSON.parse(sessionStorage.getItem(storageKey) ?? "null") as PendingCourseGeneration | null;
    return value?.input.request_id && Array.isArray(value.input.document_ids)
      && (value.input.document_ids.length > 0 || Boolean(value.input.title?.trim() || value.input.goal?.trim()))
      ? value : null;
  } catch { return null; }
}

export function saveCourseGeneration(input: CourseGenerateInput): PendingCourseGeneration {
  const pending = { input, startedAt: new Date().toISOString() };
  // Persist before sending: a storage failure must not create an unrecoverable request.
  sessionStorage.setItem(storageKey, JSON.stringify(pending));
  return pending;
}

export function clearCourseGeneration(requestId?: string) {
  if (pendingCourseGeneration()?.input.request_id === requestId) sessionStorage.removeItem(storageKey);
}
