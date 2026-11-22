import { ArrowRight, LogOut, X } from "lucide-react";
import type { DiagnosisPhase, WisdomDiagnosisSummary } from "../../api/types";

const DIAGNOSIS_STEPS: { key: DiagnosisPhase; label: string }[] = [
  { key: "probe", label: "定位" },
  { key: "verify", label: "区分" },
  { key: "root_cause_lock", label: "锁定根因" },
  { key: "micro_drill", label: "微练巩固" },
  { key: "closure", label: "结案" },
];

const CLOSURE_HINT: Record<string, string> = {
  skipped: "已退出诊断，可继续直接查看完整讲解。",
  passed_on_spot: "已完成当场验证并结案。",
  delayed_retest_scheduled: "已结案并安排延后复测巩固。",
  pending_verify: "已记录当前诊断进度，待后续验证。",
  open_hypothesis: "已收束当前诊断，可继续提问或直讲。",
};

interface DiagnosisProgressRailProps {
  diagnosis: WisdomDiagnosisSummary;
  exiting?: boolean;
  onExitDiagnosis?: () => void;
  onDirectExplain?: () => void;
  onDismiss?: () => void;
  embedded?: boolean;
}

/** 极简 5 态诊断进度轨（定位 → 区分 → 锁定根因 → 微练巩固 → 结案）：克制呈现在微检验顶部或断点恢复条。 */
export function DiagnosisProgressRail({
  diagnosis,
  exiting = false,
  onExitDiagnosis,
  onDirectExplain,
  onDismiss,
  embedded = false,
}: DiagnosisProgressRailProps) {
  const activeIndex = Math.max(
    0,
    DIAGNOSIS_STEPS.findIndex((step) => step.key === diagnosis.phase),
  );
  const isClosed = diagnosis.phase === "closure";
  const probeShown = Math.min(diagnosis.probe_count, 2);

  return (
    <div
      aria-label="诊断进度"
      className={
        embedded
          ? "mb-3 space-y-1.5 border-b border-line/60 pb-2.5"
          : "rounded-panel border border-line/70 bg-surface/55 px-3.5 py-2.5 space-y-1.5"
      }
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <ol className="flex flex-wrap items-center gap-1 text-[11px]">
          {DIAGNOSIS_STEPS.map((step, index) => {
            const isCurrent = index === activeIndex;
            const isDone = index < activeIndex;
            return (
              <li key={step.key} className="inline-flex items-center gap-1">
                {index > 0 && <span className="text-muted/45" aria-hidden="true">→</span>}
                <span
                  aria-current={isCurrent ? "step" : undefined}
                  className={`inline-flex items-center gap-1 rounded-control px-1.5 py-0.5 transition-colors duration-200 ${
                    isCurrent
                      ? "bg-ground font-medium text-text shadow-2xs"
                      : isDone
                        ? "text-text/75"
                        : "text-muted/65"
                  }`}
                >
                  {isCurrent && <span className="h-1.5 w-1.5 rounded-full bg-accent" aria-hidden="true" />}
                  {step.label}
                </span>
              </li>
            );
          })}
        </ol>

        <div className="flex shrink-0 items-center gap-2">
          {!isClosed && (
            <span className="num text-[11px] text-muted" title="最多进行 2 轮定位探测">
              探测 {probeShown}/2
            </span>
          )}
          {!isClosed && onExitDiagnosis && (
            <button
              type="button"
              disabled={exiting}
              onClick={onExitDiagnosis}
              className="inline-flex h-6 items-center gap-1 rounded-control border border-line/70 bg-ground px-2 text-[11px] text-muted transition-colors duration-200 hover:border-control hover:text-text disabled:opacity-50"
            >
              <LogOut size={11} aria-hidden="true" />
              {exiting ? "退出中…" : "退出诊断"}
            </button>
          )}
          {!embedded && onDismiss && (
            <button
              type="button"
              aria-label="收起诊断条"
              onClick={onDismiss}
              className="flex h-6 w-6 items-center justify-center rounded-control text-muted transition-colors hover:bg-ground hover:text-text"
            >
              <X size={12} />
            </button>
          )}
        </div>
      </div>

      {diagnosis.locked_root_cause && (
        <p className="text-xs leading-relaxed text-muted">
          <span className="font-medium text-text">锁定根因：</span>
          {diagnosis.locked_root_cause}
        </p>
      )}

      {isClosed && (
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted">
          <span>{CLOSURE_HINT[diagnosis.closure_status ?? ""] ?? "本次诊断已结案，可继续直接查看讲解。"}</span>
          {onDirectExplain && (
            <button
              type="button"
              onClick={onDirectExplain}
              className="inline-flex items-center gap-1 font-medium text-accent hover:underline"
            >
              直接讲解 <ArrowRight size={12} aria-hidden="true" />
            </button>
          )}
        </div>
      )}
    </div>
  );
}
