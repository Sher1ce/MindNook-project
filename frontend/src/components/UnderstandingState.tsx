import type { UnderstandingStatus } from "../api/types";

export const understandingStatuses: UnderstandingStatus[] = ["未接触", "初步理解", "掌握中", "基本掌握", "熟练掌握"];

const tones: Record<UnderstandingStatus, string> = {
  未接触: "bg-surface text-muted",
  初步理解: "badge-warning",
  掌握中: "bg-surface text-accent",
  基本掌握: "badge-positive",
  熟练掌握: "badge-positive",
};

export function UnderstandingState({ status = "未接触", mastery }: { status?: UnderstandingStatus; mastery: number }) {
  return <div className="space-y-1" aria-label="理解状态">
    <span className={`inline-block rounded px-2 py-1 text-sm font-medium ${tones[status]}`}>{status}</span>
    <p className="text-xs text-muted">历史掌握度 {Number.isFinite(mastery) ? Math.max(0, Math.min(100, mastery)).toFixed(1) : "0.0"}%</p>
  </div>;
}
