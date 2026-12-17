import { Clock, Compass, Sparkles, Target } from "lucide-react";
import {
  BASELINE_OPTIONS,
  computeDaysLeft,
  englishStageLabel,
  GOAL_OPTIONS,
  TEACHING_OPTIONS,
  type OnboardingDraft,
} from "./onboardingOptions";

interface OnboardingPreviewCardProps {
  draft: OnboardingDraft;
  step: number;
}

export function OnboardingPreviewCard({ draft, step }: OnboardingPreviewCardProps) {
  const goalLabel = GOAL_OPTIONS.find((item) => item.value === draft.goalType)?.label ?? "日常巩固";
  const baselineLabel = BASELINE_OPTIONS.find((item) => item.value === draft.baselineLevel)?.label ?? "能跟上课堂";
  const teachingLabel = TEACHING_OPTIONS.find((item) => item.value === draft.teachingPreference)?.label ?? "先看例题";
  const daysLeft = computeDaysLeft(draft.targetDate);
  const subjects = [
    ...draft.selectedGenerals.map((name) =>
      name === "英语" ? `英语 · ${englishStageLabel(draft.englishStage)}` : name,
    ),
    ...draft.customSubjects,
  ];

  return (
    <aside
      aria-label="初步画像预览"
      className="rounded-panel border border-line bg-right-pane p-5"
    >
      <div className="flex items-center justify-between gap-2 border-b border-rule pb-3">
        <div className="flex items-center gap-2">
          <Sparkles size={14} className="text-accent" aria-hidden="true" />
          <h2 className="font-sans text-[13px] font-semibold text-text">初步学习画像预览</h2>
        </div>
        <span className="num rounded-full bg-accent-soft px-2 py-0.5 text-[11px] font-medium text-accent">
          {step} / 4
        </span>
      </div>

      <p className="mt-3 text-[12px] leading-relaxed text-muted">
        这是你的自述起点，后续学习中导师会根据真实作答与复测证据持续校准。
      </p>

      <dl className="mt-4 space-y-3.5 text-[13px]">
        <div className="rounded-row border border-line bg-ground px-3 py-2.5">
          <dt className="text-[11px] font-medium text-muted">身份背景</dt>
          <dd className="mt-1 font-medium text-text">
            {draft.grade || "未选择年级"}
            {draft.major ? ` · ${draft.major}` : ""}
          </dd>
        </div>

        <div className="rounded-row border border-line bg-ground px-3 py-2.5">
          <dt className="text-[11px] font-medium text-muted">在学学科（{subjects.length}）</dt>
          <dd className="mt-1.5 flex flex-wrap gap-1.5">
            {subjects.length > 0 ? (
              subjects.map((item) => (
                <span
                  key={item}
                  className="inline-flex items-center rounded-full bg-accent-soft px-2.5 py-0.5 text-[12px] font-medium text-accent"
                >
                  {item}
                </span>
              ))
            ) : (
              <span className="text-[12px] text-muted">暂未选择学科</span>
            )}
          </dd>
        </div>

        <div className="rounded-row border border-line bg-ground px-3 py-2.5">
          <dt className="flex items-center gap-1.5 text-[11px] font-medium text-muted">
            <Target size={12} aria-hidden="true" /> 当前目标与基础
          </dt>
          <dd className="mt-1.5 flex flex-wrap items-center gap-1.5">
            <span className="rounded-full bg-amber-soft px-2.5 py-0.5 text-[12px] font-medium text-amber">
              {goalLabel}
            </span>
            {daysLeft !== null && (
              <span className="num rounded-full bg-amber-soft px-2 py-0.5 text-[11px] font-medium text-amber">
                距目标 {daysLeft} 天
              </span>
            )}
            <span className="rounded-full bg-surface px-2.5 py-0.5 text-[12px] text-text">
              {baselineLabel}
            </span>
          </dd>
        </div>

        <div className="rounded-row border border-line bg-ground px-3 py-2.5">
          <dt className="flex items-center gap-1.5 text-[11px] font-medium text-muted">
            <Clock size={12} aria-hidden="true" /> 每日节奏与讲解偏好
          </dt>
          <dd className="mt-1.5 flex flex-wrap items-center gap-2 text-[13px] text-text">
            <span className="num font-semibold text-accent">{draft.dailyBudgetMinutes} 分钟 / 天</span>
            <span className="text-muted">·</span>
            <span className="inline-flex items-center gap-1 text-jade">
              <Compass size={12} aria-hidden="true" />
              {teachingLabel}
            </span>
          </dd>
        </div>
      </dl>
    </aside>
  );
}
