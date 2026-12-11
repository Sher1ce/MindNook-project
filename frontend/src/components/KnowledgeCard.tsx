import type { KnowledgePoint } from "../api/types";
import { Button } from "./Button";
import { useQuickAsk } from "./quickAsk/QuickAskContext";
import { CalibrationMark, MasteryBadge, masteryPercent } from "./MasteryStatusBadge";

export function KnowledgeCard({ point, onOpen }: { point: KnowledgePoint; onOpen: () => void }) {
  const { ask } = useQuickAsk();
  const summary = Array.from(point.summary.trim());
  const percent = point.evidence_count === 0 ? null : masteryPercent(point.mastery);
  const hasEvidenceCount = typeof point.evidence_count === "number" && Number.isFinite(point.evidence_count);
  return <article className="knowledge-card b-card min-w-0 p-4">
    <div className="flex items-start justify-between gap-3">
      <button onClick={onOpen} className="min-h-11 min-w-0 break-words text-left text-base font-semibold hover:text-accent">{point.name}</button>
      <Button variant="ghost" className="min-h-11 shrink-0 !px-2" onClick={() => ask({ page: "knowledge", knowledge_point_id: point.id, subject_id: point.subject_id ?? undefined, label: point.name })}>问 AI</Button>
    </div>
    {summary.length > 0 && <p className="mt-2 break-words text-sm text-text">本质：{summary.length > 50 ? summary.slice(0, 49).join("") + "…" : point.summary}</p>}
    {point.detail?.trim() && point.detail.trim() !== point.summary.trim() && <p className="mt-2 line-clamp-2 break-words text-sm text-muted">易错：{point.detail}</p>}
    <div className="mt-3 flex min-w-0 flex-wrap items-center gap-x-2.5 gap-y-1.5 border-t border-line pt-3">
      <MasteryBadge status={point.understanding_status} size="sm" />
      <CalibrationMark calibrated={point.calibrated} />
      {percent !== null && <span className="num text-[13px] text-muted">掌握度 {percent}</span>}
      {hasEvidenceCount && <span className="num text-[13px] text-muted">{point.evidence_count} 条证据</span>}
    </div>
  </article>;
}
