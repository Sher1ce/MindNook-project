import type { KnowledgePointStatus } from "../api/types";
import { CalibrationMark, MasteryBadge, masteryPercent, normalizeMasteryStatus } from "./MasteryStatusBadge";

export { masteryStatuses } from "./MasteryStatusBadge";

/**
 * 掌握档位展示：六档徽章为主，百分比与证据条数只作次要小字。
 * 兼容旧五级状态和缺失的可选字段，详情页与卡片共用同一套显示逻辑。
 */
export function UnderstandingState({ status, mastery, evidenceCount, calibrated }: {
  status?: KnowledgePointStatus | string | null;
  mastery?: number | null;
  evidenceCount?: number | null;
  calibrated?: boolean | null;
}) {
  const normalized = normalizeMasteryStatus(status);
  const percent = masteryPercent(mastery);
  const hasEvidenceCount = typeof evidenceCount === "number" && Number.isFinite(evidenceCount);
  return <div className="flex min-w-0 flex-wrap items-center gap-x-2.5 gap-y-1.5" aria-label={`掌握档位：${normalized}`}>
    <MasteryBadge status={normalized} />
    <CalibrationMark calibrated={calibrated} />
    {percent !== null && <span className="num text-[13px] text-muted">掌握度 {percent}</span>}
    {hasEvidenceCount && <span className="num text-[13px] text-muted">{evidenceCount} 条证据</span>}
  </div>;
}
