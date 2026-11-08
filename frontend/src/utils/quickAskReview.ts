import type { ReviewItem } from "../api/types";

/**
 * /review 当前题目的只读取数点。
 *
 * ReviewPage 由另一任务维护，本轮不改它；因此这里在 api 层的 reviewItems / attempt
 * 两个出口登记「当前题」队列，供「问 AI」上下文读取。数组顺序与复习页展示顺序一致，
 * 答完一题（attempt 成功）后游标前移。
 *
 * 只在 /review 路由使用，避免其他页面的复习数据污染上下文。
 */
export interface CurrentReviewQuestion {
  question_id: string;
  subject_id?: string;
  stem: string;
}

let queue: ReviewItem[] = [];
let cursor = 0;
let version = 0;
const listeners = new Set<() => void>();

function emit(): void {
  version += 1;
  listeners.forEach((listener) => listener());
}

/** 记录一次待复习列表（复习页每次加载都会调用）。 */
export function noteReviewQueue(items: ReviewItem[]): void {
  queue = Array.isArray(items) ? items : [];
  cursor = 0;
  emit();
}

/** 记录一道题已完成；只有列表中的当前题才前移，避免误伤。 */
export function noteReviewAttempt(reviewItemId: string): void {
  if (queue[cursor]?.id !== reviewItemId) return;
  cursor += 1;
  emit();
}

/** 清空（复习页离开或重新开始时可选调用）。 */
export function clearReviewQueue(): void {
  queue = [];
  cursor = 0;
  emit();
}

export function currentReviewQuestion(): CurrentReviewQuestion | null {
  const item = queue[cursor];
  if (!item) return null;
  return {
    question_id: item.question_id,
    ...(item.subject_id ? { subject_id: item.subject_id } : {}),
    stem: item.stem,
  };
}

export function subscribeReviewQueue(listener: () => void): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function reviewQueueVersion(): number {
  return version;
}
