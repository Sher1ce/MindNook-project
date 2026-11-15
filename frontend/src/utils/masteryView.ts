import type { KnowledgePoint, MasteryStatus, MasterySubjectRow } from "../api/types";
import { masteryStatuses } from "../components/MasteryStatusBadge";

/**
 * 热力图页的六档口径（决策 §24）：堆叠条四段、下一步推荐、点阵分组。
 * 全部纯函数，便于断言；不再使用旧五级（未接触/初步理解/掌握中/基本掌握/熟练掌握）。
 */

export const RECENT_DAYS = 14;
/** 未接触点阵一次最多渲染/展开的数量。 */
export const UNTOUCHED_PAGE = 60;
/** 「下一步学这 5 个」的条数。 */
export const NEXT_PICK_LIMIT = 5;

export const MASTERED_STAGES: MasteryStatus[] = ["能独立做", "熟练稳定", "能讲明白"];

/** 四段堆叠条：未接触 / 初步 / 掌握 / 熟练。 */
export interface StackBucket { key: "untouched" | "basic" | "mastered" | "skilled"; label: string; count: number; ratio: number }

const BUCKET_STAGES: Record<StackBucket["key"], MasteryStatus[]> = {
  untouched: ["没接触过"],
  basic: ["见过", "能跟做"],
  mastered: ["能独立做"],
  skilled: ["熟练稳定", "能讲明白"],
};

const BUCKET_LABELS: Record<StackBucket["key"], string> = {
  untouched: "未接触", basic: "初步", mastered: "掌握", skilled: "熟练",
};

/** 0 总数时全部返回 0，绝不产生 NaN。 */
function percent(count: number, total: number): number {
  if (!Number.isFinite(count) || !Number.isFinite(total) || total <= 0) return 0;
  return Math.round((count / total) * 1000) / 10;
}

/** 六档计数 → 四段（比例已做除零保护，四段比例之和可能因四舍五入不是 100，页面按比例画宽度）。 */
export function stackBuckets(row: Pick<MasterySubjectRow, "counts" | "total">): StackBucket[] {
  const total = Number.isFinite(row.total) ? row.total : 0;
  const counts = row.counts ?? ({} as MasterySubjectRow["counts"]);
  return (Object.keys(BUCKET_STAGES) as StackBucket["key"][]).map((key) => {
    const count = BUCKET_STAGES[key].reduce((sum, stage) => sum + (Number(counts[stage]) || 0), 0);
    return { key, label: BUCKET_LABELS[key], count, ratio: percent(count, total) };
  });
}

/** 堆叠条宽度：按计数占比给宽度，四段全 0 时给等宽灰条（由页面用未接触色兜底）。 */
export function stackWidths(buckets: StackBucket[], total: number): number[] {
  if (!Number.isFinite(total) || total <= 0) return buckets.map(() => 0);
  return buckets.map((bucket) => (bucket.count / total) * 100);
}

/** 六档里「已掌握」的数量（后三档）；用于修复旧页 NaN 的显示口径。 */
export function masteredCount(counts: Partial<Record<MasteryStatus, number>>): number {
  return MASTERED_STAGES.reduce((sum, stage) => sum + (Number(counts[stage]) || 0), 0);
}

export interface PointBuckets {
  changed: KnowledgePoint[];
  untouched: KnowledgePoint[];
  others: KnowledgePoint[];
}

function timeOf(value: string | null | undefined): number {
  const parsed = Date.parse(value ?? "");
  return Number.isFinite(parsed) ? parsed : 0;
}

/** 近 14 天有活动的点算「近期有变化」。 */
export function isRecentlyChanged(point: KnowledgePoint, days = RECENT_DAYS, now = Date.now()): boolean {
  const last = timeOf(point.last_activity_at);
  if (!last) return false;
  return now - last <= days * 86_400_000;
}

/** 点阵只画「近期有变化」的点；未接触单独折叠；其余（学过但没近期变化）单列。 */
export function bucketPoints(points: KnowledgePoint[], now = Date.now()): PointBuckets {
  const changed: KnowledgePoint[] = [];
  const untouched: KnowledgePoint[] = [];
  const others: KnowledgePoint[] = [];
  for (const point of points) {
    const stage = (point.understanding_status ?? "没接触过") as MasteryStatus;
    if (stage === "没接触过") untouched.push(point);
    else if (isRecentlyChanged(point, RECENT_DAYS, now)) changed.push(point);
    else others.push(point);
  }
  const byRecent = (left: KnowledgePoint, right: KnowledgePoint) => timeOf(right.last_activity_at) - timeOf(left.last_activity_at);
  changed.sort(byRecent);
  others.sort(byRecent);
  return { changed, untouched, others };
}

export interface NextPick {
  point: KnowledgePoint;
  /** 为什么推荐：近期有变化 / 还没接触。 */
  reason: "recent" | "new";
}

/**
 * 「下一步学这 5 个」：优先近期有变化的（趁热巩固），不够再补没接触过的；
 * 都没数据时返回空数组，页面给空态。
 */
export function nextPicks(points: KnowledgePoint[], limit = NEXT_PICK_LIMIT, now = Date.now()): NextPick[] {
  const { changed, untouched } = bucketPoints(points, now);
  const picks: NextPick[] = changed.slice(0, limit).map((point) => ({ point, reason: "recent" as const }));
  if (picks.length < limit) {
    const already = new Set(picks.map((pick) => pick.point.id));
    for (const point of untouched) {
      if (picks.length >= limit) break;
      if (already.has(point.id)) continue;
      picks.push({ point, reason: "new" });
    }
  }
  return picks;
}

/** 未接触折叠后的分页切片；返回「仅展示前 N」需要的数字。 */
export function untouchedPage(points: KnowledgePoint[], shown: number): { page: KnowledgePoint[]; shownCount: number; remaining: number } {
  const limit = Math.max(UNTOUCHED_PAGE, shown);
  const page = points.slice(0, limit);
  return { page, shownCount: page.length, remaining: Math.max(0, points.length - page.length) };
}

/** 档位 → 六档顺序（用于弱项排序/展示）。 */
export function stageOrder(stage: MasteryStatus): number {
  const index = masteryStatuses.indexOf(stage);
  return index < 0 ? 0 : index;
}
