// Domain: 资 - 学科档案分组列表的一份总览快照（学科 / 分类 / 掌握 / 复习 / 课程）。
import { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "../../api/client";
import type { CategoryNode, CategorizedSubject } from "../../api/categories";
import type { Course, MasteryMap, ReviewSubject } from "../../api/types";
import { useCategoryTree } from "../../hooks/useCategoryTree";
import { categoryPath } from "../../utils/categories";

export const UNASSIGNED_GROUP_ID = "__unassigned";
export const UNASSIGNED_GROUP_NAME = "未分类学科";

/** 学科行需要的一列数字；某项接口降级时为 null，展示成「—」。 */
export type SubjectMetrics = {
  documents: number;
  chunks: number;
  /** 知识点总数。 */
  knowledge: number | null;
  /** 已掌握（能独立做及以上）的知识点数。 */
  mastered: number | null;
  /** 已掌握百分比 0–100；无知识点时为 null。 */
  mastery: number | null;
  /** 今天到期的复习数；复习接口降级时为 null。 */
  due: number | null;
  /** 最近一次作答证据时间（ISO）；没有证据时为 null。 */
  activity: string | null;
};

export type SubjectGroup = { id: string; name: string; subjects: CategorizedSubject[] };

/** 六档掌握度里算「已掌握」的档位。 */
const MASTERED_LEVELS = ["能独立做", "熟练稳定", "能讲明白"];
/** 兼容旧五级取值（基本掌握 / 熟练掌握）。 */
const LEGACY_MASTERED_LEVELS = ["基本掌握", "熟练掌握"];

function masteredCount(levels: Record<string, number> | undefined): number {
  if (!levels) return 0;
  const sum = (keys: string[]) => keys.reduce((total, key) => total + (Number(levels[key]) || 0), 0);
  return Math.max(sum(MASTERED_LEVELS), sum(LEGACY_MASTERED_LEVELS));
}

function newest(current: string | null, next: string): string {
  if (!current) return next;
  const candidate = Date.parse(next);
  return Number.isFinite(candidate) && candidate > Date.parse(current) ? next : current;
}

/** 学科挂在子分类时，归到最上层的大类；没有分类的进「未分类学科」。 */
function groupSubjects(categories: CategoryNode[], subjects: CategorizedSubject[]): SubjectGroup[] {
  const rank = new Map(categories.map((node, index) => [node.id, index]));
  const buckets = new Map<string, { name: string; rank: number; subjects: CategorizedSubject[] }>();
  for (const subject of subjects) {
    const root = categoryPath(categories, subject.category_id ?? "")[0];
    const key = root?.id ?? UNASSIGNED_GROUP_ID;
    const bucket = buckets.get(key) ?? {
      name: root?.name ?? UNASSIGNED_GROUP_NAME,
      rank: root ? rank.get(root.id) ?? Number.MAX_SAFE_INTEGER : Number.MAX_SAFE_INTEGER,
      subjects: [],
    };
    bucket.subjects.push(subject);
    buckets.set(key, bucket);
  }
  return [...buckets.entries()]
    .sort(([, left], [, right]) => left.rank - right.rank)
    .map(([id, bucket]) => ({ id, name: bucket.name, subjects: bucket.subjects }));
}

export function useSubjectsOverview() {
  const { categories, loading: categoriesLoading, error: categoriesError, reload: reloadCategories } = useCategoryTree();
  const [subjects, setSubjects] = useState<CategorizedSubject[]>([]);
  const [mastery, setMastery] = useState<MasteryMap | null>(null);
  const [due, setDue] = useState<ReviewSubject[]>([]);
  const [courses, setCourses] = useState<Course[]>([]);
  const [unclassified, setUnclassified] = useState<{ count: number; capped: boolean } | null>(null);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const [version, setVersion] = useState(0);

  const reload = useCallback(() => setVersion((value) => value + 1), []);

  useEffect(() => {
    let live = true;
    setLoading(true);
    setFailed(false);
    // 学科是主数据，失败即整页失败；其余四份是行内数字，单项降级只留「—」。
    void Promise.allSettled([
      api.listSubjects(),
      api.getMasteryMap(),
      api.reviewSubjects(),
      api.courses(),
      api.listDocuments({ subjectId: "none" }),
    ]).then(([subjectResult, masteryResult, dueResult, courseResult, looseResult]) => {
      if (!live) return;
      if (subjectResult.status === "rejected") {
        setFailed(true);
        setLoading(false);
        return;
      }
      setSubjects(subjectResult.value);
      setMastery(masteryResult.status === "fulfilled" ? masteryResult.value : null);
      setDue(dueResult.status === "fulfilled" ? dueResult.value : []);
      setCourses(courseResult.status === "fulfilled" ? courseResult.value : []);
      const loose = looseResult.status === "fulfilled" ? looseResult.value : null;
      setUnclassified(loose ? { count: loose.length, capped: loose.length >= 100 } : null);
      setLoading(false);
    });
    return () => { live = false; };
  }, [version]);

  const metrics = useMemo(() => {
    const result: Record<string, SubjectMetrics> = {};
    for (const subject of subjects) {
      result[subject.id] = {
        documents: subject.document_count,
        chunks: subject.chunk_count,
        knowledge: null, mastered: null, mastery: null, due: null, activity: null,
      };
    }
    for (const row of mastery?.subjects ?? []) {
      if (!row.id || !result[row.id]) continue;
      const levels = row.levels as unknown as Record<string, number>;
      const mastered = masteredCount(levels);
      const item = result[row.id];
      item.knowledge = row.total;
      item.mastered = mastered;
      item.mastery = row.total > 0 ? Math.round((mastered / row.total) * 100) : null;
    }
    for (const point of mastery?.points ?? []) {
      // 只有真的留下作答证据才算「活动」，导入时生成的知识点时间不算。
      if (!point.subject_id || !result[point.subject_id] || !point.evidence_count || !point.last_activity_at) continue;
      const item = result[point.subject_id];
      item.activity = newest(item.activity, point.last_activity_at);
    }
    for (const row of due) {
      if (row.id && result[row.id]) result[row.id].due = row.due_today;
    }
    return result;
  }, [subjects, mastery, due]);

  const coursesBySubject = useMemo(() => {
    const grouped: Record<string, Course[]> = {};
    for (const course of courses) {
      if (!course.subject_id) continue;
      (grouped[course.subject_id] ??= []).push(course);
    }
    return grouped;
  }, [courses]);

  const groups = useMemo(() => groupSubjects(categories, subjects), [categories, subjects]);

  return {
    subjects, groups, metrics, coursesBySubject, unclassified,
    loading: loading || categoriesLoading,
    failed, reload,
    categoriesError, reloadCategories,
  };
}

export type SubjectsOverview = ReturnType<typeof useSubjectsOverview>;
