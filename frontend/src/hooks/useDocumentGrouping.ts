import { useMemo } from "react";
import type { Course, Document, DocumentScope, KnowledgePoint } from "../api/types";
import {
  anomalyCounts, buildGroups, courseByDocument, duplicateDocIds, filterGroups, presentTypes, recentSubjectKey,
  type AnomalyKind, type DocumentContext, type DocumentFilters, type DocumentSort, type StatusFilter,
} from "../utils/documentGroups";

/**
 * 资料库分组派生数据（学科 → 课程 → 讲次 → 行）。
 * 只做计算，不发请求：筛选/排序/归属状态全部由调用方传入，便于页面保持单文件职责。
 */
export function useDocumentGrouping({
  documents, visibleDocs, knowledgePoints, courses, scopes,
  statusFilter, typeFilter, anomalies, sort,
}: {
  documents: Document[];
  /** 章节筛选后可见的资料（服务端只知道 q/tag/学科）。 */
  visibleDocs: Document[];
  knowledgePoints: KnowledgePoint[];
  courses: Course[];
  scopes: Map<string, DocumentScope>;
  statusFilter: StatusFilter;
  typeFilter: string;
  anomalies: AnomalyKind[];
  sort: DocumentSort;
}) {
  const docContext = useMemo<DocumentContext>(() => ({
    knowledgeDocIds: new Set(knowledgePoints.flatMap((point) => point.document_ids ?? [])),
    duplicateDocIds: duplicateDocIds(documents),
    courseByDoc: courseByDocument(courses),
    scopes,
    courseTitles: new Map(courses.map((course) => [course.id, course.title])),
  }), [knowledgePoints, documents, courses, scopes]);

  const rawGroups = useMemo(() => buildGroups(visibleDocs, docContext, "recent"), [visibleDocs, docContext]);
  const filters = useMemo<DocumentFilters>(() => ({ status: statusFilter, type: typeFilter, anomalies }), [statusFilter, typeFilter, anomalies]);
  const groups = useMemo(() => filterGroups(buildGroups(visibleDocs, docContext, sort), filters), [visibleDocs, docContext, sort, filters]);
  const docCounts = useMemo(
    () => anomalyCounts(rawGroups.flatMap((group) => group.courses.flatMap((course) => course.lectures.flatMap((lecture) => lecture.rows)))),
    [rawGroups],
  );
  const types = useMemo(() => presentTypes(visibleDocs), [visibleDocs]);
  const defaultSubject = useMemo(() => recentSubjectKey(rawGroups), [rawGroups]);
  const shownCount = groups.reduce((sum, group) => sum + group.docCount, 0);

  return { filters, groups, docCounts, types, defaultSubject, shownCount };
}
