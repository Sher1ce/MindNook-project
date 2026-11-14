// Domain: assets - subject detail views and resource state.
import { useCallback, useEffect, useState } from "react";
import { api } from "../../api/client";
import { useDailyInsight, useWeeklyInsight } from "../../components/learning/InsightsCards";
import { useSubjectResource, fetchSubject, fetchDocuments, fetchKnowledge, fetchCourses, fetchDue } from "./useSubjectResource";

export function useSubjectData(subjectId: string) {
  const [eventRange, setEventRange] = useState("all");
  const [eventKinds, setEventKinds] = useState<string[]>([]);
  const [eventQuery, setEventQuery] = useState("");
  const [debouncedEventQuery, setDebouncedEventQuery] = useState("");
  useEffect(() => {
    const timer = setTimeout(() => setDebouncedEventQuery(eventQuery.trim()), 300);
    return () => clearTimeout(timer);
  }, [eventQuery]);
  const since = eventRange === "all" ? undefined : new Date(
    Date.now() + 8 * 60 * 60 * 1000 - (Number(eventRange) - 1) * 24 * 60 * 60 * 1000,
  ).toISOString().slice(0, 10);
  const fetchLearningEvents = useCallback((id: string) => api.learningEvents(id, 50, {
    since, kind: eventKinds, q: debouncedEventQuery,
  }), [since, eventKinds, debouncedEventQuery]);
  const subject = useSubjectResource(subjectId, fetchSubject);
  const documents = useSubjectResource(subjectId, fetchDocuments);
  const knowledge = useSubjectResource(subjectId, fetchKnowledge);
  const courses = useSubjectResource(subjectId, fetchCourses);
  const events = useSubjectResource(subjectId, fetchLearningEvents);
  const dailyInsight = useDailyInsight(subjectId);
  const weeklyInsight = useWeeklyInsight(subjectId);
  const due = useSubjectResource(subjectId, fetchDue);
  const archives = useSubjectResource(subjectId, api.listSubjectArchives);
  return { subject, documents, knowledge, courses, events, dailyInsight, weeklyInsight, due, archives, eventRange, setEventRange, eventKinds, setEventKinds, eventQuery, setEventQuery };
}

export type SubjectData = ReturnType<typeof useSubjectData>;
