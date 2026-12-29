import { useMemo, useState } from "react";
import { AlertTriangle, CheckCircle2, HelpCircle, ShieldCheck } from "lucide-react";
import type { WisdomReportPayload } from "../../api/types";

interface AntiIllusionShowcaseProps {
  report: WisdomReportPayload;
}

interface IllusionCase {
  id: "independent" | "hinted" | "guessed";
  student: string;
  behavior: string;
  rawScore: string;
  verdict: string;
  tone: "jade" | "amber" | "cinnabar";
  evidenceTags: string[];
  traditionalVerdict: string;
  mindnookReason: string;
  nextAction: string;
  Icon: typeof CheckCircle2;
}

const CASES: readonly IllusionCase[] = [
  {
    id: "independent",
    student: "小明",
    behavior: "独立完成",
    rawScore: "100 分",
    verdict: "Lv.3 能独立做",
    tone: "jade",
    evidenceTags: ["0 次提示", "独立完整推导", "耗时合理"],
    traditionalVerdict: "100 分 · 标记为「已掌握」",
    mindnookReason:
      "在无提示、无参考条件下独立完成关键步骤，记入高权重真实掌握证据，晋升至 Lv.3 能独立做。",
    nextAction: "系统调度：排入跨天间隔复测队列，验证长期记忆是否稳固。",
    Icon: CheckCircle2,
  },
  {
    id: "hinted",
    student: "小红",
    behavior: "查看 2 次提示",
    rawScore: "100 分",
    verdict: "Lv.2 能跟做",
    tone: "amber",
    evidenceTags: ["查看 2 次提示", "依赖脚手架", "未独立起手"],
    traditionalVerdict: "100 分 · 误标为「已掌握」",
    mindnookReason:
      "虽然最终答案正确，但解题起点依赖了 2 次提示；系统拒绝越级晋升，诚实定档在 Lv.2 能跟做。",
    nextAction: "系统调度：下发一道无提示同类变式题，核验脱离提示能否独立完成。",
    Icon: HelpCircle,
  },
  {
    id: "guessed",
    student: "小李",
    behavior: "蒙对答案",
    rawScore: "100 分",
    verdict: "待重新验证",
    tone: "cinnabar",
    evidenceTags: ["4 秒秒选", "无推导依据", "触发虚假掌握拦截"],
    traditionalVerdict: "100 分 · 误标为「已掌握」",
    mindnookReason:
      "作答耗时异常且缺乏步骤/解释依据，系统判定存在「假性掌握」风险，拒绝写入掌握度提升。",
    nextAction: "系统调度：要求补充关键推导或进入「反向教学」讲清思路后再定档。",
    Icon: AlertTriangle,
  },
];

const TONE_STYLES = {
  jade: {
    badge: "bg-jade-soft text-jade",
    activeBorder: "border-jade bg-jade-soft/35",
    dot: "bg-jade",
    text: "text-jade",
  },
  amber: {
    badge: "bg-amber-soft text-amber",
    activeBorder: "border-amber bg-amber-soft/35",
    dot: "bg-amber",
    text: "text-amber",
  },
  cinnabar: {
    badge: "bg-cinnabar-soft text-cinnabar",
    activeBorder: "border-cinnabar bg-cinnabar-soft/35",
    dot: "bg-cinnabar",
    text: "text-cinnabar",
  },
} as const;

/**
 * 「防假性掌握」横向对照卡：
 * - 用「同样答对 1 题（100 分）」三栏对比，5 秒呈现核心创新
 * - 底部同步展示当前账户的真实掌握证据分布，避免与真实数据脱节
 */
export function AntiIllusionShowcase({ report }: AntiIllusionShowcaseProps) {
  const [activeId, setActiveId] = useState<IllusionCase["id"]>("independent");
  const activeCase = CASES.find((item) => item.id === activeId) ?? CASES[0];
  const activeStyle = TONE_STYLES[activeCase.tone];

  const realStats = useMemo(() => {
    const points = report.knowledge_points ?? [];
    const independentCount = points.filter((p) => p.mastery_level >= 3).length;
    const guidedCount = points.filter((p) => p.mastery_level === 2).length;
    const verifyCount = points.filter((p) => p.mastery_level <= 1 || p.status === "disputed").length;
    const rejectedCount = (report.timeline ?? []).filter(
      (t) => t.act === "reject_false_mastery",
    ).length;
    const totalPoints = points.length;
    const totalEvidence = report.summary.total_evidence_count;
    return {
      independentCount,
      guidedCount,
      verifyCount,
      rejectedCount,
      totalPoints,
      totalEvidence,
      hasRealData: totalPoints > 0 || totalEvidence > 0,
    };
  }, [report]);

  return (
    <section
      aria-label="防假性掌握对比演示"
      className="rounded-panel border border-line bg-ground p-4 sm:p-5"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-rule pb-3">
        <div className="flex flex-wrap items-center gap-2">
          <ShieldCheck size={16} className="shrink-0 text-jade" aria-hidden="true" />
          <h2 className="font-sans text-[15px] font-semibold text-text">
            防假性掌握机制 · 同样答对 1 题（100 分）
          </h2>
        </div>
        <span className="rounded-full bg-surface px-2.5 py-0.5 text-[11px] font-medium text-muted">
          点击三栏查看证据判定差异
        </span>
      </div>

      {/* 三栏横向对照卡片 */}
      <div role="tablist" aria-label="防假性掌握三类作答对照" className="mt-3.5 grid grid-cols-1 gap-3 md:grid-cols-3">
        {CASES.map((item) => {
          const style = TONE_STYLES[item.tone];
          const selected = item.id === activeCase.id;
          const Icon = item.Icon;
          return (
            <button
              key={item.id}
              type="button"
              role="tab"
              aria-selected={selected}
              onClick={() => setActiveId(item.id)}
              className={`mn-press flex flex-col justify-between rounded-row border p-3.5 text-left transition-colors ${
                selected
                  ? style.activeBorder
                  : "border-line bg-right-pane/60 hover:border-control hover:bg-right-pane"
              }`}
            >
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-1.5">
                  <span aria-hidden="true" className={`h-2 w-2 rounded-full ${style.dot}`} />
                  <span className="text-[13px] font-semibold text-text">
                    {item.student} · {item.behavior}
                  </span>
                </div>
                <span className="num rounded bg-surface px-1.5 py-0.5 text-[11px] font-medium text-muted">
                  {item.rawScore}
                </span>
              </div>

              <div className="mt-2.5 flex flex-wrap gap-1.5">
                {item.evidenceTags.map((tag) => (
                  <span
                    key={tag}
                    className="rounded-control border border-rule bg-ground px-2 py-0.5 text-[11px] text-muted"
                  >
                    {tag}
                  </span>
                ))}
              </div>

              <div className="mt-3 flex items-center justify-between border-t border-rule pt-2.5">
                <span className="text-[11px] text-muted">MindNook 判定</span>
                <span
                  className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[12px] font-semibold ${style.badge}`}
                >
                  <Icon size={12} aria-hidden="true" />
                  {item.verdict}
                </span>
              </div>
            </button>
          );
        })}
      </div>

      {/* 选中项判定拆解条 */}
      <div className="mt-3 rounded-row border border-rule bg-right-pane px-3.5 py-3 text-[12px]">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
          <span className="text-muted">
            传统题库：<span className="line-through">{activeCase.traditionalVerdict}</span>
          </span>
          <span className={`font-semibold ${activeStyle.text}`}>
            MindNook：{activeCase.student} → {activeCase.verdict}
          </span>
        </div>
        <p className="mt-1.5 leading-relaxed text-text">{activeCase.mindnookReason}</p>
        <p className="mt-1 leading-relaxed text-muted">{activeCase.nextAction}</p>
      </div>

      {/* 当前真实账户证据分布摘要 */}
      <div className="mt-3.5 border-t border-rule pt-3">
        {realStats.hasRealData ? (
          <div className="space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2 text-[12px]">
              <span className="font-medium text-text">当前账户真实掌握证据分布</span>
              <div className="flex flex-wrap items-center gap-3">
                <span className="inline-flex items-center gap-1 text-jade">
                  <span aria-hidden="true" className="h-1.5 w-1.5 rounded-full bg-jade" />
                  Lv.3+ 独立掌握 <strong className="num">{realStats.independentCount}</strong>
                </span>
                <span className="inline-flex items-center gap-1 text-amber">
                  <span aria-hidden="true" className="h-1.5 w-1.5 rounded-full bg-amber" />
                  Lv.2 能跟做 <strong className="num">{realStats.guidedCount}</strong>
                </span>
                <span className="inline-flex items-center gap-1 text-cinnabar">
                  <span aria-hidden="true" className="h-1.5 w-1.5 rounded-full bg-cinnabar" />
                  待验证/薄弱 <strong className="num">{realStats.verifyCount}</strong>
                </span>
                <span className="num text-muted">
                  {realStats.rejectedCount > 0
                    ? `已拦截虚假掌握 ${realStats.rejectedCount} 次`
                    : `真实证据 ${realStats.totalEvidence} 条`}
                </span>
              </div>
            </div>

            {realStats.totalPoints > 0 && (
              <div
                aria-hidden="true"
                className="flex h-1.5 w-full overflow-hidden rounded-full bg-surface"
              >
                <span
                  className="bg-jade transition-all duration-300"
                  style={{ width: `${(realStats.independentCount / realStats.totalPoints) * 100}%` }}
                />
                <span
                  className="bg-amber transition-all duration-300"
                  style={{ width: `${(realStats.guidedCount / realStats.totalPoints) * 100}%` }}
                />
                <span
                  className="bg-cinnabar transition-all duration-300"
                  style={{ width: `${(realStats.verifyCount / realStats.totalPoints) * 100}%` }}
                />
              </div>
            )}
          </div>
        ) : (
          <p className="text-[12px] text-muted">
            当前账户尚无真实作答记录；上方为防假性掌握机制对照示例，完成独立测验后此处将实时同步你的真实分层分布。
          </p>
        )}
      </div>
    </section>
  );
}
