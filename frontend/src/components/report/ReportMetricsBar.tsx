import type { WisdomReportSummary } from "../../api/types";
import { CountUpNumber, StaggerGroup } from "../ui/MotionPrimitives";

interface ReportMetricsBarProps {
  summary: WisdomReportSummary;
}

/**
 * 顶层概览指标条：活跃薄弱点[朱砂]、待验证冲突[琥珀]、已掌握跃迁[竹石青]、到期复测、累计真实证据数。
 */
export function ReportMetricsBar({ summary }: ReportMetricsBarProps) {
  const items = [
    {
      label: "活跃薄弱点",
      value: summary.active_weak_points,
      unit: "项",
      valueClass: "text-cinnabar",
      dotClass: "bg-cinnabar",
      badgeClass: "bg-cinnabar-soft text-cinnabar",
      hint: "朱砂 · 待优先攻克",
    },
    {
      label: "待验证冲突",
      value: summary.disputed_conflicts,
      unit: "项",
      valueClass: "text-amber",
      dotClass: "bg-amber",
      badgeClass: "bg-amber-soft text-amber",
      hint: "琥珀 · 需跨题复核",
    },
    {
      label: "已掌握跃迁",
      value: summary.mastered_transitions,
      unit: "项",
      valueClass: "text-jade",
      dotClass: "bg-jade",
      badgeClass: "bg-jade-soft text-jade",
      hint: "竹石青 · 独立达标",
    },
    {
      label: "到期复测",
      value: summary.due_retest_count,
      unit: "题",
      valueClass: summary.due_retest_count > 0 ? "text-cinnabar" : "text-text",
      dotClass: summary.due_retest_count > 0 ? "bg-cinnabar" : "bg-muted",
      badgeClass: summary.due_retest_count > 0 ? "bg-cinnabar-soft text-cinnabar" : "bg-surface text-muted",
      hint: "按间隔曲线到期",
    },
    {
      label: "累计真实证据",
      value: summary.total_evidence_count,
      unit: "条",
      valueClass: "text-accent",
      dotClass: "bg-accent",
      badgeClass: "bg-accent-soft text-accent",
      hint: "仅独立作答/复测计入",
    },
  ];

  return (
    <StaggerGroup
      as="section"
      aria-label="学习报告概览指标"
      className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5"
    >
      {items.map((item) => (
        <div
          key={item.label}
          className="mn-card-lift rounded-panel border border-line bg-ground px-3.5 py-3"
        >
          <div className="flex items-center gap-1.5 text-[12px] text-muted">
            <span aria-hidden="true" className={`h-2 w-2 shrink-0 rounded-full ${item.dotClass}`} />
            <span className="truncate">{item.label}</span>
          </div>
          <div className="mt-2 flex items-baseline gap-1">
            <CountUpNumber
              value={item.value}
              className={`num text-[24px] font-semibold leading-none ${item.valueClass}`}
            />
            <span className="text-[12px] text-muted">{item.unit}</span>
          </div>
          <div className="mt-1.5 text-[11px] text-muted">{item.hint}</div>
        </div>
      ))}
    </StaggerGroup>
  );
}
