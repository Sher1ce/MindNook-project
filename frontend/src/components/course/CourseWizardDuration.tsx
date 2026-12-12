import { durationOptions, type CourseDuration } from "../../utils/courses";
import { generationEta, studyDays, studyIntents } from "../../utils/courseWizard";

type Props = {
  hours: CourseDuration;
  intentId: string | null;
  materialCount: number;
  goal: string;
  onHours: (hours: CourseDuration) => void;
  onEditGoal: () => void;
};

export function CourseWizardDuration({ hours, intentId, materialCount, goal, onHours, onEditGoal }: Props) {
  const recommended = studyIntents.find((item) => item.id === intentId)?.hours;
  return (
    <section aria-labelledby="wizard-duration-title">
      <h3 id="wizard-duration-title" className="text-[15px] font-medium text-text">打算投入多少学时？</h3>
      <p className="mt-1 text-[13px] leading-5 text-muted">学时决定每节课的深度，实际课时数由内容决定。以每天约 45 分钟估算。</p>
      <fieldset className="mt-4">
        <legend className="sr-only">选择学时</legend>
        <div className="grid gap-2 sm:grid-cols-3">
          {durationOptions.map((option) => {
            const active = hours === option.hours;
            return (
              <label key={option.hours} className={`flex cursor-pointer flex-col gap-1 rounded-row border px-3.5 py-3 transition-colors duration-150 motion-reduce:transition-none focus-within:outline focus-within:outline-2 focus-within:outline-accent ${active ? "border-accent bg-surface" : "border-line hover:border-control"}`}>
                <span className="flex items-center justify-between gap-2">
                  <span className="num text-base font-medium text-text">{option.label}</span>
                  <input type="radio" name="course-duration" value={option.hours} checked={active} onChange={() => onHours(option.hours)} className="shrink-0" />
                </span>
                <span className="num text-[13px] text-text">约 {studyDays(option.hours)} 天学完</span>
                <span className="text-[13px] leading-5 text-muted">{option.hint}{recommended === option.hours ? " · 与所选方式匹配" : ""}</span>
              </label>
            );
          })}
        </div>
      </fieldset>
      <dl className="mt-6 divide-y divide-rule border-y border-rule text-sm">
        <div className="flex justify-between gap-4 py-2.5">
          <dt className="shrink-0 text-muted">依据</dt>
          <dd className="num">{materialCount > 0 ? `${materialCount} 份资料` : "仅按主题"}</dd>
        </div>
        <div className="flex items-start justify-between gap-4 py-2.5">
          <dt className="shrink-0 text-muted">目标</dt>
          <dd className="flex min-w-0 max-w-[75%] items-start gap-2">
            <span className="line-clamp-2 break-words text-right">{goal || "按资料内容安排"}</span>
            <button type="button" onClick={onEditGoal} className="shrink-0 text-[13px] text-accent">修改</button>
          </dd>
        </div>
        <div className="flex justify-between gap-4 py-2.5">
          <dt className="text-muted">预计生成</dt>
          <dd className="num">约 {generationEta(materialCount)}</dd>
        </div>
      </dl>
    </section>
  );
}
