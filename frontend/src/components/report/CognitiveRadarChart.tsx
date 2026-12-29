import { useMemo, useState } from "react";
import { Compass, GraduationCap, Info } from "lucide-react";
import type { WisdomReportPayload } from "../../api/types";

export interface ReverseTeachingSnapshot {
  topicId: string;
  topicTitle: string;
  clarityScore: number;
  rounds: number;
  blindSpotsCount: number;
}

interface CognitiveRadarChartProps {
  report: WisdomReportPayload;
  reverseTeachingSession?: ReverseTeachingSnapshot | null;
  onOpenReverseTeaching?: () => void;
}

type DimensionKey =
  | "independent"
  | "retention"
  | "transfer"
  | "expression"
  | "lowHint"
  | "errorCorrection";

interface RadarDimension {
  key: DimensionKey;
  label: string;
  shortLabel: string;
  metricDesc: string;
  score: number | null;
  evidenceText: string;
  adviceText: string;
  sampleCount: number;
}

type MineralLevel = "jade" | "accent" | "amber" | "cinnabar" | "pending";

function getScoreTone(score: number | null): {
  level: MineralLevel;
  stroke: string;
  badgeClass: string;
  textClass: string;
  label: string;
} {
  if (score === null) {
    return {
      level: "pending",
      stroke: "var(--muted)",
      badgeClass: "bg-surface text-muted border border-dashed border-control",
      textClass: "text-muted",
      label: "待验证",
    };
  }
  if (score >= 75) {
    return {
      level: "jade",
      stroke: "var(--jade)",
      badgeClass: "bg-jade-soft text-jade",
      textClass: "text-jade",
      label: "稳健",
    };
  }
  if (score >= 50) {
    return {
      level: "accent",
      stroke: "var(--accent)",
      badgeClass: "bg-accent-soft text-accent",
      textClass: "text-accent",
      label: "成长中",
    };
  }
  if (score >= 30) {
    return {
      level: "amber",
      stroke: "var(--amber)",
      badgeClass: "bg-amber-soft text-amber",
      textClass: "text-amber",
      label: "待巩固",
    };
  }
  return {
    level: "cinnabar",
    stroke: "var(--cinnabar)",
    badgeClass: "bg-cinnabar-soft text-cinnabar",
    textClass: "text-cinnabar",
    label: "需优先突破",
  };
}

function clampScore(value: number): number {
  return Math.max(0, Math.min(100, Math.round(value)));
}

function computeDimensions(
  report: WisdomReportPayload,
  reverseSession?: ReverseTeachingSnapshot | null,
): RadarDimension[] {
  const kps = report.knowledge_points ?? [];
  const timeline = report.timeline ?? [];
  const allEvidence = timeline.flatMap((item) => item.evidence ?? []);
  const evidencedKps = kps.filter((kp) => kp.evidence_count > 0 || kp.mastery_level > 0);

  // 1. 独立解题能力（无提示独立作答表现）
  let independentScore: number | null = null;
  let independentEvidence = "尚无独立作答证据，完成测验且不看提示后将自动计算。";
  let independentSamples = 0;
  if (allEvidence.length > 0) {
    const pureIndependent = allEvidence.filter((e) => e.independent && !e.used_hint).length;
    independentScore = clampScore((pureIndependent / allEvidence.length) * 100);
    independentSamples = allEvidence.length;
    independentEvidence = `统计 ${allEvidence.length} 条真实作答证据，其中 ${pureIndependent} 条为无提示独立完成。`;
  } else if (evidencedKps.length > 0) {
    const indepKps = evidencedKps.filter((kp) => kp.mastery_level >= 3).length;
    const avgRatio =
      evidencedKps.reduce((sum, kp) => sum + Math.min(kp.mastery_level, 4) / 4, 0) /
      evidencedKps.length;
    independentScore = clampScore(avgRatio * 100);
    independentSamples = evidencedKps.length;
    independentEvidence = `基于 ${evidencedKps.length} 个已建档知识点，${indepKps} 个达到 Lv.3「能独立做」及以上。`;
  }

  // 2. 长期记忆能力（延迟复测表现）
  const retestEvidence = allEvidence.filter((e) => e.source === "retest");
  const stableKps = evidencedKps.filter((kp) => kp.mastery_level >= 4);
  const dueCount = report.summary.due_retest_count;
  let retentionScore: number | null = null;
  let retentionEvidence = "尚未积累跨天延迟复测记录，完成间隔复测后自动解锁。";
  let retentionSamples = 0;
  if (retestEvidence.length > 0) {
    const passed = retestEvidence.filter((e) => e.independent && !e.error_signature).length;
    retentionScore = clampScore((passed / retestEvidence.length) * 100);
    retentionSamples = retestEvidence.length;
    retentionEvidence = `基于 ${retestEvidence.length} 条跨时延迟复测证据，${passed} 条稳定通过无回退。`;
  } else if (stableKps.length > 0) {
    const baseRatio = (stableKps.length / Math.max(1, evidencedKps.length)) * 100;
    const duePenalty = Math.min(20, dueCount * 4);
    retentionScore = clampScore(Math.max(20, baseRatio - duePenalty));
    retentionSamples = stableKps.length;
    retentionEvidence = `已有 ${stableKps.length}/${evidencedKps.length} 个知识点进入「熟练稳定」档位${
      dueCount > 0 ? `，另有 ${dueCount} 题到期复测待核验` : ""
    }。`;
  }

  // 3. 知识迁移能力（变式题表现）
  const crossItems = timeline.filter(
    (item) => item.act === "cross_verify" || item.act === "mastery_transition",
  );
  const crossEvidence = crossItems.flatMap((item) => item.evidence ?? []);
  let transferScore: number | null = null;
  let transferEvidence = "尚无跨题变式验证记录，完成同类变式题校验后自动生成。";
  let transferSamples = 0;
  if (crossEvidence.length > 0) {
    const passed = crossEvidence.filter((e) => e.independent && !e.error_signature).length;
    transferScore = clampScore((passed / crossEvidence.length) * 100);
    transferSamples = crossEvidence.length;
    transferEvidence = `基于 ${crossItems.length} 次跨题验证/跃迁节点（${passed}/${crossEvidence.length} 条变式证据独立通过）。`;
  } else if (crossItems.length > 0) {
    const promoted = crossItems.filter((item) => item.act === "mastery_transition").length;
    transferScore = clampScore(((promoted + (crossItems.length - promoted) * 0.55) / crossItems.length) * 100);
    transferSamples = crossItems.length;
    transferEvidence = `记录到 ${crossItems.length} 次跨题验证节点，其中 ${promoted} 次形成掌握跃迁。`;
  } else if (report.summary.disputed_conflicts > 0 && report.summary.mastered_transitions > 0) {
    const total = report.summary.disputed_conflicts + report.summary.mastered_transitions;
    transferScore = clampScore((report.summary.mastered_transitions / total) * 100);
    transferSamples = total;
    transferEvidence = `共 ${total} 项跨题状态记录：${report.summary.mastered_transitions} 项已通过验证，${report.summary.disputed_conflicts} 项待变式复核。`;
  }

  // 4. 知识表达能力（反向教学 / 讲明白表现）
  const teachKps = evidencedKps.filter((kp) => kp.mastery_level >= 5);
  const chatVerify = allEvidence.filter((e) => e.source === "chat" && e.independent);
  let expressionScore: number | null = null;
  let expressionEvidence = "尚无反向教学或 Lv.5「能讲明白」核验记录，可点击「反向教学体验」现场采集。";
  let expressionSamples = 0;
  if (reverseSession) {
    expressionScore = clampScore(reverseSession.clarityScore);
    expressionSamples = reverseSession.rounds;
    expressionEvidence = `来自本次「${reverseSession.topicTitle}」反向教学体验（${reverseSession.rounds} 轮苏格拉底追问，捕获 ${reverseSession.blindSpotsCount} 处盲区）。`;
  } else if (teachKps.length > 0) {
    expressionScore = clampScore((teachKps.length / Math.max(1, evidencedKps.length)) * 100);
    expressionSamples = teachKps.length;
    expressionEvidence = `已有 ${teachKps.length}/${evidencedKps.length} 个知识点达到 Lv.5「能讲明白」档位。`;
  } else if (chatVerify.length > 0) {
    expressionScore = clampScore(Math.min(85, 50 + chatVerify.length * 10));
    expressionSamples = chatVerify.length;
    expressionEvidence = `基于 ${chatVerify.length} 条对话核验中的独立概念阐述记录。`;
  }

  // 5. 低提示依赖（反向指标，越高越独立）
  let lowHintScore: number | null = null;
  let lowHintEvidence = "尚无提示使用记录，完成带提示统计的测验后自动评估独立倾向。";
  let lowHintSamples = 0;
  if (allEvidence.length > 0) {
    const noHint = allEvidence.filter((e) => !e.used_hint).length;
    lowHintScore = clampScore((noHint / allEvidence.length) * 100);
    lowHintSamples = allEvidence.length;
    lowHintEvidence = `在 ${allEvidence.length} 条作答记录中，${noHint} 条未看提示，${allEvidence.length - noHint} 条触发过提示（越高越独立）。`;
  } else if (evidencedKps.length > 0) {
    const assisted = evidencedKps.filter((kp) => kp.mastery_level === 2).length;
    const indep = evidencedKps.filter((kp) => kp.mastery_level >= 3).length;
    if (assisted + indep > 0) {
      lowHintScore = clampScore((indep / (assisted + indep)) * 100);
      lowHintSamples = assisted + indep;
      lowHintEvidence = `按真实档位统计：${indep} 个知识点可独立作答，${assisted} 个仍处于「能跟做」提示辅助阶段。`;
    }
  }

  // 6. 错误纠正能力（错题复做表现）
  const reviewEvidence = allEvidence.filter((e) => e.source === "review" || e.source === "retest");
  const suspectCount = timeline.filter((t) => t.act === "suspect_cause").length;
  const resolvedActs = timeline.filter(
    (t) => t.act === "mastery_transition" || t.act === "overturn_judgment",
  ).length;
  let correctionScore: number | null = null;
  let correctionEvidence = "尚无错题复做记录，完成错题本二次复做后将生成纠错闭环得分。";
  let correctionSamples = 0;
  if (reviewEvidence.length > 0) {
    const corrected = reviewEvidence.filter((e) => e.independent && !e.error_signature).length;
    correctionScore = clampScore((corrected / reviewEvidence.length) * 100);
    correctionSamples = reviewEvidence.length;
    correctionEvidence = `基于 ${reviewEvidence.length} 条错题复做记录，${corrected} 条已独立纠正原错因。`;
  } else if (suspectCount + resolvedActs > 0) {
    correctionScore = clampScore((resolvedActs / (suspectCount + resolvedActs)) * 100);
    correctionSamples = suspectCount + resolvedActs;
    correctionEvidence = `系统识别 ${suspectCount} 次错因，已完成 ${resolvedActs} 次复做纠偏/跃迁。`;
  } else if (report.summary.active_weak_points + report.summary.mastered_transitions > 0) {
    const total = report.summary.active_weak_points + report.summary.mastered_transitions;
    correctionScore = clampScore((report.summary.mastered_transitions / total) * 100);
    correctionSamples = total;
    correctionEvidence = `共 ${total} 项薄弱追踪：${report.summary.mastered_transitions} 项已闭环掌握，${report.summary.active_weak_points} 项活跃待纠正。`;
  }

  return [
    {
      key: "independent",
      label: "独立解题能力",
      shortLabel: "独立解题",
      metricDesc: "衡量无提示、无辅助条件下独立推导并答对题目的真实水平。",
      score: independentScore,
      evidenceText: independentEvidence,
      adviceText: "优先尝试关闭提示完成 1 组核心题，确认脱离例题脚手架仍能写清关键步骤。",
      sampleCount: independentSamples,
    },
    {
      key: "retention",
      label: "长期记忆能力",
      shortLabel: "长期记忆",
      metricDesc: "衡量跨天间隔延迟复测中的留存率，区分短期记住与长期稳固。",
      score: retentionScore,
      evidenceText: retentionEvidence,
      adviceText: "按间隔曲线完成到期复测题，避免考前集中刷题带来的短暂熟悉感。",
      sampleCount: retentionSamples,
    },
    {
      key: "transfer",
      label: "知识迁移能力",
      shortLabel: "知识迁移",
      metricDesc: "衡量换情境、换问法的同类变式题作答表现，检验是否真理解方法。",
      score: transferScore,
      evidenceText: transferEvidence,
      adviceText: "对标有「待验证冲突」的知识点做 1 道同考点变式题，核验能否迁移思路。",
      sampleCount: transferSamples,
    },
    {
      key: "expression",
      label: "知识表达能力",
      shortLabel: "知识表达",
      metricDesc: "费曼反向教学口径：能否把定义、适用条件与反例向他人讲清楚。",
      score: expressionScore,
      evidenceText: expressionEvidence,
      adviceText: "打开「反向教学体验」，用自己的话讲清 1 个高频易混考点并回应追问。",
      sampleCount: expressionSamples,
    },
    {
      key: "lowHint",
      label: "低提示依赖",
      shortLabel: "低提示依赖",
      metricDesc: "反向指标（得分越高越独立），反映脱离提示独立完成解题的比例。",
      score: lowHintScore,
      evidenceText: lowHintEvidence,
      adviceText: "遇到卡点先写下自己能推到的那一步，再决定是否查看最小粒度提示。",
      sampleCount: lowHintSamples,
    },
    {
      key: "errorCorrection",
      label: "错误纠正能力",
      shortLabel: "错误纠正",
      metricDesc: "衡量定位错因后在后续复做中不再重复同一错误的闭环能力。",
      score: correctionScore,
      evidenceText: correctionEvidence,
      adviceText: "复做错题时先复述上次错在哪一步，再独立重写完整解法。",
      sampleCount: correctionSamples,
    },
  ];
}

function buildPortraitSummary(dimensions: RadarDimension[]): string {
  const verified = dimensions.filter((d): d is RadarDimension & { score: number } => d.score !== null);
  const pending = dimensions.filter((d) => d.score === null);

  if (verified.length === 0) {
    return "当前账户尚未积累可核验的作答证据（6/6 维待验证）；完成首组独立测验或「反向教学体验」后，将自动绘出你的真实六维认知画像。";
  }

  const sorted = [...verified].sort((a, b) => b.score - a.score);
  const strongest = sorted[0];
  const weakest = sorted[sorted.length - 1];

  if (verified.length === 1) {
    return `当前已采集 1/6 维真实证据：「${strongest.label}」为 ${strongest.score} 分，其余 ${pending.length} 个维度保持诚实「待验证」，继续作答与反向教学即可逐步补全画像。`;
  }

  const gapPart =
    weakest.score < 60
      ? `「${weakest.label}」当前偏弱（${weakest.score} 分），建议列为下一轮优先突破项`
      : pending.length > 0
        ? `仍有 ${pending.length} 维（如「${pending[0].label}」）待补充真实证据`
        : `整体六维较为均衡，可挑战更高梯度变式与反向讲解`;

  return `已基于真实证据点亮 ${verified.length}/6 维画像：「${strongest.label}」表现最稳（${strongest.score} 分），${gapPart}。`;
}

const CX = 190;
const CY = 154;
const RADIUS = 96;
const RINGS = [0.25, 0.5, 0.75, 1];
const PENDING_PLOT_RATIO = 0.14;

function polarPoint(index: number, ratio: number): { x: number; y: number } {
  const angle = -Math.PI / 2 + (index * Math.PI * 2) / 6;
  return {
    x: CX + Math.cos(angle) * RADIUS * ratio,
    y: CY + Math.sin(angle) * RADIUS * ratio,
  };
}

function polygonPoints(ratios: number[]): string {
  return ratios
    .map((ratio, idx) => {
      const p = polarPoint(idx, ratio);
      return `${p.x.toFixed(1)},${p.y.toFixed(1)}`;
    })
    .join(" ");
}

/**
 * 六维认知雷达图（纯 SVG 手绘，零外部图表库，遵循书院纸墨 × 矿物四色与诚实待验证原则）。
 */
export function CognitiveRadarChart({
  report,
  reverseTeachingSession,
  onOpenReverseTeaching,
}: CognitiveRadarChartProps) {
  const dimensions = useMemo(
    () => computeDimensions(report, reverseTeachingSession),
    [report, reverseTeachingSession],
  );
  const portraitSummary = useMemo(() => buildPortraitSummary(dimensions), [dimensions]);

  const [selectedKey, setSelectedKey] = useState<DimensionKey>("independent");
  const activeDim = dimensions.find((d) => d.key === selectedKey) ?? dimensions[0];
  const activeTone = getScoreTone(activeDim.score);

  const verifiedCount = dimensions.filter((d) => d.score !== null).length;
  const dataRatios = dimensions.map((d) =>
    d.score === null ? PENDING_PLOT_RATIO : Math.max(0.14, d.score / 100),
  );

  return (
    <section
      aria-label="六维认知雷达图"
      className="rounded-panel border border-line bg-ground p-4 sm:p-5"
    >
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-rule pb-3.5">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <Compass size={16} className="shrink-0 text-accent" aria-hidden="true" />
            <h2 className="font-sans text-[15px] font-semibold text-text">六维认知能力雷达</h2>
            <span className="num rounded-full bg-accent-soft px-2 py-0.5 text-[11px] font-medium text-accent">
              已验证 {verifiedCount}/6 维
            </span>
          </div>
          <p className="mt-1.5 text-[13px] leading-6 text-text/90">{portraitSummary}</p>
        </div>

        <span className="inline-flex items-center gap-1.5 rounded-control border border-rule bg-right-pane px-2.5 py-1 text-[11px] text-muted">
          <Info size={12} className="shrink-0 text-accent" aria-hidden="true" />
          无真实证据维度诚实标为「待验证」
        </span>
      </div>

      <div className="mt-4 grid grid-cols-1 items-center gap-5 lg:grid-cols-12">
        {/* 左侧：纯 SVG 六维雷达图 */}
        <div className="flex flex-col items-center lg:col-span-6">
          <svg
            viewBox="0 0 380 310"
            role="img"
            aria-label={`六维认知雷达图，已验证 ${verifiedCount} 个维度`}
            className="h-auto w-full max-w-[380px] select-none overflow-visible"
          >
            {/* 同心六边形网格 */}
            {RINGS.map((r, ringIdx) => (
              <polygon
                key={r}
                points={polygonPoints([r, r, r, r, r, r])}
                fill={ringIdx === RINGS.length - 1 ? "color-mix(in srgb, var(--surface) 45%, transparent)" : "none"}
                stroke="var(--rule)"
                strokeWidth={ringIdx === RINGS.length - 1 ? 1.2 : 1}
              />
            ))}

            {/* 轴线 */}
            {dimensions.map((dim, idx) => {
              const end = polarPoint(idx, 1);
              const isSelected = dim.key === activeDim.key;
              return (
                <line
                  key={dim.key}
                  x1={CX}
                  y1={CY}
                  x2={end.x}
                  y2={end.y}
                  stroke={isSelected ? "var(--accent)" : "var(--rule)"}
                  strokeWidth={isSelected ? 1.4 : 1}
                  strokeDasharray={dim.score === null ? "3 3" : undefined}
                />
              );
            })}

            {/* 刻度数字 */}
            {[50, 100].map((mark) => {
              const pt = polarPoint(0, mark / 100);
              return (
                <text
                  key={mark}
                  x={pt.x + 6}
                  y={pt.y + 3}
                  fontSize="9"
                  fill="var(--muted)"
                  style={{ fontVariantNumeric: "tabular-nums" }}
                >
                  {mark}
                </text>
              );
            })}

            {/* 数据多边形 */}
            {verifiedCount > 0 ? (
              <polygon
                points={polygonPoints(dataRatios)}
                fill="color-mix(in srgb, var(--accent) 16%, transparent)"
                stroke="var(--accent)"
                strokeWidth="2"
                strokeLinejoin="round"
              />
            ) : (
              <polygon
                points={polygonPoints([0.2, 0.2, 0.2, 0.2, 0.2, 0.2])}
                fill="none"
                stroke="var(--muted)"
                strokeWidth="1.2"
                strokeDasharray="4 4"
              />
            )}

            {/* 顶点交互节点与标签 */}
            {dimensions.map((dim, idx) => {
              const pt = polarPoint(idx, dataRatios[idx]);
              const labelPt = polarPoint(idx, 1.27);
              const tone = getScoreTone(dim.score);
              const isSelected = dim.key === activeDim.key;
              const anchor =
                idx === 0 || idx === 3 ? "middle" : idx === 1 || idx === 2 ? "start" : "end";
              const labelDy = idx === 0 ? -8 : idx === 3 ? 12 : 0;

              return (
                <g
                  key={dim.key}
                  role="button"
                  tabIndex={0}
                  aria-label={`${dim.label}：${dim.score === null ? "待验证" : `${dim.score} 分`}`}
                  className="cursor-pointer outline-none"
                  onMouseEnter={() => setSelectedKey(dim.key)}
                  onFocus={() => setSelectedKey(dim.key)}
                  onClick={() => setSelectedKey(dim.key)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === " ") {
                      e.preventDefault();
                      setSelectedKey(dim.key);
                    }
                  }}
                >
                  {isSelected && (
                    <circle
                      cx={pt.x}
                      cy={pt.y}
                      r={10}
                      fill={`color-mix(in srgb, ${tone.stroke} 18%, transparent)`}
                    />
                  )}
                  <circle
                    cx={pt.x}
                    cy={pt.y}
                    r={isSelected ? 5.5 : 4.2}
                    fill={dim.score === null ? "var(--ground)" : tone.stroke}
                    stroke={tone.stroke}
                    strokeWidth={dim.score === null ? 1.8 : 1.5}
                    strokeDasharray={dim.score === null ? "2 1.5" : undefined}
                  />
                  {/* 扩大点击热区 */}
                  <circle cx={pt.x} cy={pt.y} r={14} fill="transparent" />

                  <text
                    x={labelPt.x}
                    y={labelPt.y + labelDy}
                    textAnchor={anchor}
                    fontSize="11.5"
                    fontWeight={isSelected ? 600 : 500}
                    fill={isSelected ? "var(--text)" : "var(--muted)"}
                  >
                    {dim.shortLabel}
                  </text>
                  <text
                    x={labelPt.x}
                    y={labelPt.y + labelDy + 14}
                    textAnchor={anchor}
                    fontSize="10.5"
                    fontWeight={600}
                    fill={tone.stroke}
                    style={{ fontVariantNumeric: "tabular-nums" }}
                  >
                    {dim.score === null ? "待验证" : `${dim.score} 分`}
                  </text>
                </g>
              );
            })}
          </svg>
        </div>

        {/* 右侧：选中维度依据详情 + 六维速览切换 */}
        <div className="space-y-3 lg:col-span-6">
          <div className="rounded-row border border-line bg-right-pane p-3.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span className="text-[14px] font-semibold text-text">{activeDim.label}</span>
                <span className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${activeTone.badgeClass}`}>
                  {activeDim.score === null ? "待验证" : `${activeTone.label} · ${activeDim.score} 分`}
                </span>
              </div>
              {activeDim.sampleCount > 0 && (
                <span className="num text-[11px] text-muted">样本 {activeDim.sampleCount}</span>
              )}
            </div>

            <p className="mt-2 text-[12px] leading-relaxed text-muted">{activeDim.metricDesc}</p>

            <div className="mt-2.5 space-y-1.5 border-t border-rule pt-2.5 text-[12px]">
              <p className="leading-relaxed text-text">
                <span className="font-medium text-muted">证据依据：</span>
                {activeDim.evidenceText}
              </p>
              <p className="leading-relaxed text-muted">
                <span className="font-medium text-text">建议动作：</span>
                {activeDim.adviceText}
              </p>
            </div>

            {activeDim.key === "expression" && onOpenReverseTeaching && (
              <div className="mt-3">
                <button
                  type="button"
                  onClick={onOpenReverseTeaching}
                  className="mn-press button-secondary inline-flex h-7 items-center gap-1.5 rounded-control px-2.5 text-[11px] font-medium text-accent hover:border-accent/50"
                >
                  <GraduationCap size={13} aria-hidden="true" />
                  {reverseTeachingSession ? "再试一题反向教学" : "立即通过反向教学采集该维度"}
                </button>
              </div>
            )}
          </div>

          {/* 六维速览选择格 */}
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
            {dimensions.map((dim) => {
              const tone = getScoreTone(dim.score);
              const selected = dim.key === activeDim.key;
              return (
                <button
                  key={dim.key}
                  type="button"
                  aria-pressed={selected}
                  onMouseEnter={() => setSelectedKey(dim.key)}
                  onClick={() => setSelectedKey(dim.key)}
                  className={`mn-press rounded-row border px-2.5 py-2 text-left transition-colors ${
                    selected
                      ? "border-accent bg-accent-soft/70"
                      : "border-rule bg-ground hover:border-control"
                  }`}
                >
                  <div className="truncate text-[11px] text-muted">{dim.shortLabel}</div>
                  <div className={`num mt-0.5 text-[14px] font-semibold ${tone.textClass}`}>
                    {dim.score === null ? "待验证" : `${dim.score} 分`}
                  </div>
                </button>
              );
            })}
          </div>
        </div>
      </div>
    </section>
  );
}
