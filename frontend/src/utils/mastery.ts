import type { KnowledgePoint, MasteryStatus } from "../api/types";
import type { CategoryNode, CategorizedSubject } from "../api/categories";
import { normalizeMasteryStatus } from "../components/MasteryStatusBadge";
import { categorySubjectIds, flattenCategories } from "./categories";

/** 六档掌握度折成 0–1 的权重；「没接触过」不计分，避免把未学当已掌握。 */
const stageWeight: Record<MasteryStatus, number> = {
  没接触过: 0,
  见过: 0.2,
  能跟做: 0.4,
  能独立做: 0.6,
  熟练稳定: 0.8,
  能讲明白: 1,
};

/**
 * 一组知识点的掌握度百分比（0–100，整数）。
 * 无知识点时返回 null：调用方据此隐藏徽章，而不是显示一个没有依据的 0%。
 */
export function pointsMasteryPercent(points: KnowledgePoint[]): number | null {
  if (!points.length) return null;
  const total = points.reduce(
    (sum, point) => sum + stageWeight[normalizeMasteryStatus(point.understanding_status)],
    0,
  );
  return Math.round((total / points.length) * 100);
}

/**
 * 分类树每个节点（含根节点，键为空串）的掌握度百分比。
 * 节点取自身及全部子孙分类下的学科；根节点取全部知识点。
 * 没有知识点数据的节点不出现在结果里（＝不显示徽章）。
 */
export function categoryMasteryPercents(
  categories: CategoryNode[],
  subjects: CategorizedSubject[],
  points: KnowledgePoint[],
): Record<string, number> {
  const pointsBySubject = new Map<string, KnowledgePoint[]>();
  for (const point of points) {
    if (!point.subject_id) continue;
    const bucket = pointsBySubject.get(point.subject_id);
    if (bucket) bucket.push(point);
    else pointsBySubject.set(point.subject_id, [point]);
  }

  const result: Record<string, number> = {};
  const record = (key: string, value: number | null) => {
    // 0% 与"没数据"在界面上都不值得占位：会退化成满屏 0% 的无区分度可视化。
    if (value !== null && value > 0) result[key] = value;
  };

  for (const { node } of flattenCategories(categories)) {
    const scoped = categorySubjectIds(node, subjects)
      .flatMap((subjectId) => pointsBySubject.get(subjectId) ?? []);
    record(node.id, pointsMasteryPercent(scoped));
  }
  record("", pointsMasteryPercent(points));
  return result;
}
