import { Link } from "react-router-dom";
import { motion } from "motion/react";
import { ArrowRight, Flame, HelpCircle, RefreshCw, Sparkles } from "lucide-react";
import type { ExamPolicyState, HomeRecommendation, MineralTone } from "../../api/types";

interface PrimaryRecommendationCardProps {
  recommendation: HomeRecommendation | null;
  switching: boolean;
  onSwitchAlternative: () => void;
  examSprint?: ExamPolicyState | null;
  sprintActive?: boolean;
  switchingExamPolicy?: boolean;
  onSwitchToNormalPolicy?: () => void;
}

const TAG_CLASS: Record<MineralTone, string> = {
  cinnabar: "bg-cinnabar-soft text-cinnabar",
  amber: "bg-amber-soft text-amber",
  jade: "bg-jade-soft text-jade",
  accent: "bg-accent-soft text-accent",
};

const FROM_TONE_CLASS = {
  amber: "bg-amber-soft text-amber",
  cinnabar: "bg-cinnabar-soft text-cinnabar",
  muted: "bg-surface text-muted",
} as const;

const TO_TONE_CLASS = {
  jade: "bg-jade-soft text-jade",
  accent: "bg-accent-soft text-accent",
} as const;

export function PrimaryRecommendationCard({
  recommendation,
  switching,
  onSwitchAlternative,
  examSprint,
  sprintActive = false,
  switchingExamPolicy = false,
  onSwitchToNormalPolicy,
}: PrimaryRecommendationCardProps) {
  if (!recommendation) {
    return (
      <section className="flex flex-col justify-between rounded-panel border-[1.5px] border-accent bg-ground p-5 lg:col-span-2">
        <div>
          <div className="flex items-center justify-between gap-2">
            <span className="inline-flex items-center gap-1.5 text-[12px] font-medium text-accent">
              <Sparkles size={13} aria-hidden="true" />
              AI 今日首要建议
            </span>
            <span className="rounded-full bg-amber-soft px-2.5 py-0.5 text-[11px] font-medium text-amber">
              起步建议
            </span>
          </div>
          <h2 className="mt-3 font-sans text-[18px] font-semibold leading-snug text-text">
            上传第一份课件或开启一门课程，建立今日学习起点
          </h2>
          <p className="mt-2 text-[13px] leading-relaxed text-muted">
            导入教材 PDF、课堂讲义或错题照片后，导师会自动拆解薄弱点并规划每日最优学习路径。
          </p>
        </div>
        <div className="mt-5 flex flex-wrap items-center gap-2.5">
          <Link
            to="/library"
            className="button-primary inline-flex h-9 items-center gap-1.5 rounded-control px-4 text-[13px] font-medium"
          >
            上传课件资料
            <ArrowRight size={14} aria-hidden="true" />
          </Link>
          <Link
            to="/onboarding"
            className="button-secondary inline-flex h-9 items-center rounded-control px-3.5 text-[13px]"
          >
            完善学习画像
          </Link>
        </div>
      </section>
    );
  }

  const transition = recommendation.mastery_transition;
  const chatHref = `/chat?prompt=${encodeURIComponent(recommendation.ask_why_prompt)}`;

  return (
    <section
      aria-label="AI 今日首要建议"
      className="flex flex-col justify-between rounded-panel border-[1.5px] border-accent bg-ground p-5 transition-transform duration-200 hover:-translate-y-[1px] lg:col-span-2"
    >
      <div>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <span className="inline-flex items-center gap-1.5 text-[12px] font-medium text-accent">
              <Sparkles size={13} aria-hidden="true" />
              AI 今日首要建议
            </span>
            {recommendation.subject_name && (
              <span className="rounded-full bg-surface px-2 py-0.5 text-[11px] font-medium text-muted">
                {recommendation.subject_name}
              </span>
            )}
          </div>
          <span className={`rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${TAG_CLASS[recommendation.tag_tone]}`}>
            {recommendation.tag_label}
          </span>
        </div>

        <h2 className="mt-3 font-sans text-[19px] font-semibold leading-snug tracking-[-0.01em] text-text">
          {recommendation.title}
        </h2>
        <p className="mt-2 max-w-[68ch] text-[13px] leading-relaxed text-muted">
          {recommendation.reason}
        </p>

        {(sprintActive || examSprint?.sprint_active) && (
          <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-row border border-amber/30 bg-amber-soft/75 px-3 py-1.5 text-[12px] text-amber">
            <span className="inline-flex items-center gap-1.5 font-medium">
              <Flame size={12} aria-hidden="true" />
              {examSprint?.message || "考期临近抢救模式"}
            </span>
            {onSwitchToNormalPolicy && (
              <button
                type="button"
                disabled={switchingExamPolicy}
                onClick={onSwitchToNormalPolicy}
                className="font-medium underline-offset-2 hover:underline disabled:opacity-50"
              >
                {switchingExamPolicy ? "切换中…" : "已随考期临近优先真题与薄弱点 · 切回常规"}
              </button>
            )}
          </div>
        )}

        {transition && (
          <motion.div
            key={`${recommendation.id}-${transition.from_label}-${transition.to_label}`}
            initial={{ opacity: 0.7, y: 2 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ type: "spring", stiffness: 380, damping: 28, duration: 0.22 }}
            className="mt-4 flex flex-wrap items-center gap-2 rounded-row border border-line bg-right-pane px-3 py-2 text-[12px]"
          >
            <span className="text-[11px] font-medium text-muted">掌握度目标</span>
            <span className={`rounded-full px-2 py-0.5 font-medium ${FROM_TONE_CLASS[transition.from_tone]}`}>
              {transition.from_label}
            </span>
            <span aria-hidden="true" className="font-mono text-[11px] tracking-tighter text-muted">
              ━━▶
            </span>
            <span className={`rounded-full px-2 py-0.5 font-semibold ${TO_TONE_CLASS[transition.to_tone]}`}>
              {transition.to_label}
            </span>
            {transition.source_note && (
              <span className="ml-auto text-[11px] text-muted">{transition.source_note}</span>
            )}
          </motion.div>
        )}
      </div>

      <div className="mt-5 flex flex-wrap items-center gap-2.5 pt-1">
        <Link
          to={recommendation.action_href}
          className="button-primary inline-flex h-9 items-center gap-1.5 rounded-control px-4 text-[13px] font-medium"
        >
          <span>{recommendation.action_label}</span>
          <ArrowRight size={14} aria-hidden="true" />
        </Link>

        <button
          type="button"
          disabled={switching}
          onClick={onSwitchAlternative}
          className="button-secondary inline-flex h-9 items-center gap-1.5 rounded-control px-3 text-[13px] font-medium disabled:opacity-50"
        >
          <RefreshCw size={13} className={switching ? "animate-spin" : ""} aria-hidden="true" />
          <span>换个安排</span>
        </button>

        <Link
          to={chatHref}
          className="inline-flex h-9 items-center gap-1 rounded-control px-2.5 text-[13px] text-muted transition-colors hover:bg-surface hover:text-text"
        >
          <HelpCircle size={13} aria-hidden="true" />
          <span>问导师为什么?</span>
        </Link>
      </div>
    </section>
  );
}
