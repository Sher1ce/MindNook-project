import { useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertTriangle, CheckCircle2, ChevronDown, FileSearch, RefreshCw, ShieldOff, Sparkles,
} from "lucide-react";
import type { CognitiveEvolutionItem, EvolutionActType } from "../../api/types";
import { AnimatedCollapse } from "../ui/MotionPrimitives";

interface CognitiveTimelinePanelProps {
  timeline: CognitiveEvolutionItem[];
}

const ACT_STYLE: Record<
  EvolutionActType,
  {
    badge: string;
    dot: string;
    border: string;
    Icon: typeof AlertTriangle;
    actNumber: string;
  }
> = {
  suspect_cause: {
    badge: "bg-amber-soft text-amber",
    dot: "bg-amber",
    border: "border-l-amber",
    Icon: AlertTriangle,
    actNumber: "第一幕",
  },
  cross_verify: {
    badge: "bg-accent-soft text-accent",
    dot: "bg-accent",
    border: "border-l-accent",
    Icon: FileSearch,
    actNumber: "第二幕",
  },
  reject_false_mastery: {
    badge: "bg-cinnabar-soft text-cinnabar",
    dot: "bg-cinnabar",
    border: "border-l-cinnabar",
    Icon: ShieldOff,
    actNumber: "第三幕",
  },
  overturn_judgment: {
    badge: "bg-cinnabar-soft text-cinnabar border border-accent/30",
    dot: "bg-accent ring-2 ring-cinnabar/40",
    border: "border-l-cinnabar",
    Icon: RefreshCw,
    actNumber: "第四幕",
  },
  mastery_transition: {
    badge: "bg-jade-soft text-jade",
    dot: "bg-jade",
    border: "border-l-jade",
    Icon: CheckCircle2,
    actNumber: "第五幕",
  },
};

function formatTime(raw?: string | null): string {
  if (!raw) return "近期";
  const d = new Date(raw);
  if (Number.isNaN(d.getTime())) return raw.slice(0, 16);
  const mm = String(d.getMonth() + 1).padStart(2, "0");
  const dd = String(d.getDate()).padStart(2, "0");
  const hh = String(d.getHours()).padStart(2, "0");
  const mi = String(d.getMinutes()).padStart(2, "0");
  return `${mm}-${dd} ${hh}:${mi}`;
}

/**
 * 智慧库认知演化时间线（5 幕可视化 + 可展开原题证据抽屉）。
 */
export function CognitiveTimelinePanel({ timeline }: CognitiveTimelinePanelProps) {
  const [expandedIds, setExpandedIds] = useState<Set<string>>(() => new Set());

  function toggleEvidence(itemId: string) {
    setExpandedIds((prev) => {
      const next = new Set(prev);
      if (next.has(itemId)) next.delete(itemId);
      else next.add(itemId);
      return next;
    });
  }

  return (
    <section aria-label="智慧库认知演化时间线" className="rounded-panel border border-line bg-ground p-4">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-rule pb-3">
        <div>
          <h2 className="font-sans text-[15px] font-semibold text-text">智慧库认知演化时间线</h2>
          <p className="mt-0.5 text-[12px] text-muted">
            按五幕证据链路记录 AI 对你掌握状态的判断与自我纠偏，点开任意节点可溯源原题证据
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
          <span className="rounded-full bg-amber-soft px-2 py-0.5 text-amber">发现错因</span>
          <span className="rounded-full bg-accent-soft px-2 py-0.5 text-accent">跨题验证</span>
          <span className="rounded-full bg-cinnabar-soft px-2 py-0.5 text-cinnabar">拒绝虚假/推翻</span>
          <span className="rounded-full bg-jade-soft px-2 py-0.5 text-jade">掌握跃迁</span>
        </div>
      </div>

      {timeline.length === 0 ? (
        <div className="mt-4 rounded-row border border-dashed border-control bg-right-pane px-4 py-6 text-center">
          <Sparkles size={18} className="mx-auto text-accent" aria-hidden="true" />
          <p className="mt-2 text-[14px] font-medium text-text">还没有形成认知演化时间线</p>
          <p className="mt-1 text-[12px] text-muted">
            完成独立测验、错题复测或拍题诊断后，系统会基于真实作答证据自动记录五幕演化轨迹（自评与看答案不写入）。
          </p>
          <div className="mt-3.5 flex flex-wrap items-center justify-center gap-2">
            <Link to="/practice?tab=quiz" className="mn-press button-primary inline-flex h-8 items-center rounded-control px-3.5 text-[12px] font-medium">
              去做一组测验
            </Link>
            <Link to="/ocr" className="mn-press button-secondary inline-flex h-8 items-center rounded-control px-3.5 text-[12px] font-medium">
              拍题答疑
            </Link>
          </div>
        </div>
      ) : (
        <ol className="mn-stagger relative mt-4 space-y-3 before:absolute before:bottom-3 before:left-[9px] before:top-3 before:w-px before:bg-rule">
          {timeline.map((item) => {
            const style = ACT_STYLE[item.act];
            const Icon = style.Icon;
            const expanded = expandedIds.has(item.id);
            return (
              <li key={item.id} className="relative pl-7">
                <span
                  aria-hidden="true"
                  className={`absolute left-[5px] top-3.5 h-2.5 w-2.5 rounded-full ${style.dot}`}
                />
                <div className={`mn-card-lift overflow-hidden rounded-row border border-line border-l-[3px] bg-right-pane/60 ${style.border}`}>
                  <button
                    type="button"
                    aria-expanded={expanded}
                    onClick={() => toggleEvidence(item.id)}
                    className="mn-press flex w-full items-start justify-between gap-3 px-3.5 py-3 text-left transition-colors hover:bg-surface/60"
                  >
                    <div className="min-w-0 flex-1">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium ${style.badge}`}>
                          <Icon size={11} aria-hidden="true" />
                          {item.act_label}
                        </span>
                        <span className="text-[11px] text-muted">{style.actNumber}</span>
                        {item.subject_name && (
                          <span className="rounded-full bg-surface px-2 py-0.5 text-[11px] text-muted">
                            {item.subject_name}
                          </span>
                        )}
                        <span className="num ml-auto text-[11px] text-muted">{formatTime(item.created_at)}</span>
                      </div>

                      <div className="mt-1.5 text-[14px] font-medium text-text">{item.title}</div>
                      <p className="mt-0.5 text-[12px] leading-relaxed text-muted">{item.summary}</p>

                      {(item.from_state || item.to_state) && (
                        <div className="mt-2 flex flex-wrap items-center gap-1.5 text-[11px]">
                          {item.from_state && (
                            <span className="rounded bg-surface px-1.5 py-0.5 text-muted">{item.from_state}</span>
                          )}
                          {item.from_state && item.to_state && <span className="text-muted">→</span>}
                          {item.to_state && (
                            <span className={`rounded px-1.5 py-0.5 font-medium ${style.badge}`}>{item.to_state}</span>
                          )}
                        </div>
                      )}
                    </div>

                    <span className="mt-1 inline-flex shrink-0 items-center gap-0.5 text-[11px] font-medium text-accent">
                      <span>原题证据</span>
                      <ChevronDown
                        size={13}
                        aria-hidden="true"
                        className={`transition-transform duration-200 ${expanded ? "rotate-0" : "-rotate-90"}`}
                      />
                    </span>
                  </button>

                  {/* 原题证据抽屉：grid-template-rows 平滑折叠 */}
                  <AnimatedCollapse open={expanded}>
                    <div className="border-t border-rule bg-ground px-3.5 py-3">
                      <div className="mb-2 flex items-center justify-between text-[11px] font-medium text-muted">
                        <span>原题证据抽屉（真实作答溯源）</span>
                        <span className="num">{item.evidence.length} 条记录</span>
                      </div>
                      {item.evidence.length === 0 ? (
                        <p className="text-[12px] text-muted">
                          该演化节点暂未附带明细原题片段，系统已记录对应的知识点证据计数。
                        </p>
                      ) : (
                        <div className="space-y-2">
                          {item.evidence.map((ev, idx) => (
                            <div
                              key={ev.id ?? `${item.id}-ev-${idx}`}
                              className="rounded-row border border-rule bg-right-pane px-3 py-2.5 text-[12px]"
                            >
                              <div className="flex flex-wrap items-center gap-1.5">
                                <span className="rounded-full bg-accent-soft px-2 py-0.5 text-[11px] font-medium text-accent">
                                  来源：{ev.source_label}
                                </span>
                                <span
                                  className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${
                                    ev.independent
                                      ? "bg-jade-soft text-jade"
                                      : "bg-amber-soft text-amber"
                                  }`}
                                >
                                  {ev.independent ? "独立作答" : "非独立 / 引导完成"}
                                </span>
                                <span
                                  className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${
                                    ev.used_hint
                                      ? "bg-cinnabar-soft text-cinnabar"
                                      : "bg-surface text-muted"
                                  }`}
                                >
                                  {ev.used_hint ? "查看过提示" : "未看提示"}
                                </span>
                                {ev.occurred_at && (
                                  <span className="num ml-auto text-[11px] text-muted">
                                    {formatTime(ev.occurred_at)}
                                  </span>
                                )}
                              </div>

                              {ev.question_stem && (
                                <p className="mt-2 leading-relaxed text-text">
                                  <span className="font-medium text-muted">原题：</span>
                                  {ev.question_stem}
                                </p>
                              )}
                              {ev.user_answer && (
                                <p className="mt-1 text-muted">
                                  <span className="font-medium">作答记录：</span>
                                  {ev.user_answer}
                                </p>
                              )}
                              {ev.error_signature && (
                                <p className="mt-1 text-cinnabar">
                                  <span className="font-medium">错因锚点：</span>
                                  {ev.error_signature}
                                </p>
                              )}
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  </AnimatedCollapse>
                </div>
              </li>
            );
          })}
        </ol>
      )}
    </section>
  );
}
