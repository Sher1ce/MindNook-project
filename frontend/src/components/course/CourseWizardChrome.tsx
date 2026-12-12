import type { CourseSource } from "../../utils/courseWizard";

const sourceOptions: { value: CourseSource; label: string }[] = [
  { value: "materials", label: "用我的资料" },
  { value: "topic", label: "只写主题" },
];

/** 细线分段 + 一行文字，代替“圆圈 + 连线”的模板步骤条。 */
export function WizardProgress({ labels, step }: { labels: string[]; step: number }) {
  return (
    <div className="mb-5" role="group" aria-label="生成步骤">
      <div className="flex gap-1" aria-hidden="true">
        {labels.map((label, index) => (
          <span key={label} className={`h-0.5 flex-1 rounded-full transition-colors duration-200 motion-reduce:transition-none ${index <= step ? "bg-accent" : "bg-line"}`} />
        ))}
      </div>
      <p className="mt-2 text-[13px] text-muted" aria-current="step">
        <span className="num">{step + 1} / {labels.length}</span>
        <span aria-hidden="true"> · </span>
        <span className="font-medium text-text">{labels[step]}</span>
      </p>
    </div>
  );
}

export function SourceToggle({ value, onChange, disabled }: { value: CourseSource; onChange: (value: CourseSource) => void; disabled?: boolean }) {
  return (
    <div role="radiogroup" aria-label="课程依据" className="mb-5 inline-flex rounded-control bg-surface p-0.5 text-[13px]">
      {sourceOptions.map((option) => {
        const active = value === option.value;
        return (
          <button
            key={option.value}
            type="button"
            role="radio"
            aria-checked={active}
            disabled={disabled}
            onClick={() => onChange(option.value)}
            className={`min-h-8 rounded-control px-3 transition-[background-color,color] duration-150 motion-reduce:transition-none disabled:opacity-50 ${active ? "bg-ground font-medium text-text shadow-card" : "text-muted hover:text-text"}`}
          >
            {option.label}
          </button>
        );
      })}
    </div>
  );
}
