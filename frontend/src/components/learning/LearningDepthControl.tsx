import type { LearningDepth } from "../../api/types";

export const LEARNING_DEPTH_KEY = "learning_depth";
const DEPTHS: { value: LearningDepth; label: string }[] = [
  { value: "concise", label: "速览" },
  { value: "standard", label: "标准" },
  { value: "deep", label: "深入" },
  { value: "auto", label: "自动" },
];

export function readLearningDepth(): LearningDepth {
  try {
    const stored = localStorage.getItem(LEARNING_DEPTH_KEY);
    return DEPTHS.find((item) => item.value === stored)?.value ?? "standard";
  } catch {
    return "standard";
  }
}

export function LearningDepthControl({ value, onChange }: {
  value: LearningDepth;
  onChange: (depth: LearningDepth) => void;
}) {
  return (
    <fieldset className="mt-4 min-w-0">
      <legend className="mb-2 text-sm text-muted">讲解深度</legend>
      <div className="grid w-full grid-cols-4 gap-1 rounded-control border border-line bg-surface p-1 sm:max-w-sm">
        {DEPTHS.map((item) => (
          <label key={item.value} className="relative min-w-0 cursor-pointer">
            <input
              type="radio"
              name="learning-depth"
              value={item.value}
              checked={value === item.value}
              onChange={() => onChange(item.value)}
              className="peer sr-only"
            />
            <span className="flex min-h-11 items-center justify-center rounded-control px-2 text-sm text-muted hover:text-text peer-checked:bg-ground peer-checked:font-medium peer-checked:text-text peer-focus-visible:outline peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-accent">
              {item.label}
            </span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}
