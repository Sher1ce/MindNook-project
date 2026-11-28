// Domain: assets - subject detail views and resource state.
import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError } from "../../api/client";

export const fetchSubject = async (id: string) => {
  const subject = (await api.listSubjects()).find((item) => item.id === id);
  if (!subject)
    throw new ApiError("学科不存在或已被删除，请返回学科档案。", 404);
  return subject;
};
export const fetchDocuments = (id: string) => api.listDocuments({ subjectId: id });
export const fetchKnowledge = (id: string) =>
  api.listKnowledgePoints({ subject_id: id });
export const fetchCourses = async (id: string) =>
  (await api.courses()).filter((course) => course.subject_id === id);
export const fetchDue = async (id: string) =>
  (await api.reviewSubjects()).find((item) => item.id === id)?.due_today ?? 0;

export function useSubjectResource<T>(
  id: string,
  fetchData: (id: string) => Promise<T>,
) {
  const [data, setData] = useState<T | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const generation = useRef({ value: 0 });
  const reload = useCallback(async () => {
    const current = ++generation.current.value;
    setLoading(true);
    setError("");
    try {
      const result = await fetchData(id);
      if (current === generation.current.value) setData(result);
    } catch (cause) {
      if (current === generation.current.value)
        setError(cause instanceof Error ? cause.message : "加载失败，请重试。");
    } finally {
      if (current === generation.current.value) setLoading(false);
    }
  }, [id, fetchData]);
  useEffect(() => {
    const current = generation.current;
    setData(null);
    void reload();
    return () => {
      current.value++;
    };
  }, [reload]);
  return { data, loading, error, reload };
}

export type SubjectResource<T> = ReturnType<typeof useSubjectResource<T>>;
