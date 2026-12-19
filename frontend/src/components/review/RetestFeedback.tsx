import type { QuizResult, ReviewMasteryTransition } from "../../api/types";
import { masteryStatuses } from "../MasteryStatusBadge";

export function promotion(value?: ReviewMasteryTransition | null) {
  if (value?.promoted) return value;
  const from = masteryStatuses.findIndex(stage => stage === value?.before);
  const to = masteryStatuses.findIndex(stage => stage === value?.after);
  return from >= 0 && to > from
    ? { ...value, promoted: true, from_label: value?.before, to_label: value?.after }
    : null;
}

export function RetestFeedback({ result }: { result: QuizResult }) {
  const change = promotion(result.mastery_transition);
  if (change) return <p role="status" className="text-sm text-accent">掌握度提升 · {change.from_label} → {change.to_label}</p>;
  if (!result.auto_retest_scheduled) return null;
  return <p role="status" className="text-sm text-muted">已安排 24 小时后复测，到时可从首页独立作答。</p>;
}
