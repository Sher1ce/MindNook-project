import { useEffect, useRef, useState } from "react";
import { Check, ChevronDown } from "lucide-react";
import type { EnglishStage } from "../../api/types";
import { ENGLISH_STAGE_OPTIONS, englishStageLabel } from "../onboarding/onboardingOptions";

interface EnglishStageDropdownProps {
  stage: EnglishStage;
  availableStages?: EnglishStage[];
  saving?: boolean;
  onSelect: (stage: EnglishStage) => void;
}

const STAGE_HINTS: Record<EnglishStage, string> = {
  cet4: "大学英语四级 · 核心词汇与阅读基础",
  cet6: "大学英语六级 · 学术推理与高阶表达",
  kaoyan: "考研英语 · 熟词生义与长难句精析",
  ielts: "雅思学术 · 同义替换与逻辑论证",
  toefl: "托福备考 · 学科阅读与综合写作",
};

/**
 * 英语阶段折叠展开下拉器：
 * 严禁并列摊开五个阶段，顶部仅显示单一紧凑触发器「当前阶段：XXX ▾」，点击后展开单选菜单。
 */
export function EnglishStageDropdown({
  stage,
  availableStages,
  saving = false,
  onSelect,
}: EnglishStageDropdownProps) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(event.target as Node)) {
        setOpen(false);
      }
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  const options = availableStages?.length
    ? ENGLISH_STAGE_OPTIONS.filter((item) => availableStages.includes(item.value))
    : ENGLISH_STAGE_OPTIONS;

  return (
    <div ref={rootRef} className="relative inline-block">
      <button
        type="button"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-label="切换英语学习阶段"
        disabled={saving}
        onClick={() => setOpen((prev) => !prev)}
        className="inline-flex h-8 items-center gap-1.5 rounded-control border border-accent/35 bg-accent-soft px-3 text-[13px] font-medium text-accent transition-colors hover:border-accent/60 disabled:opacity-60"
      >
        <span>当前阶段：{englishStageLabel(stage)}</span>
        <ChevronDown
          size={14}
          aria-hidden="true"
          className={`transition-transform duration-150 ${open ? "rotate-180" : ""}`}
        />
      </button>

      {open && (
        <div
          role="listbox"
          aria-label="英语阶段单选列表"
          className="animate-popover-down absolute left-0 top-full z-30 mt-1.5 w-64 rounded-panel border border-line bg-ground p-1.5"
          style={{ boxShadow: "var(--shadow-float)" }}
        >
          <div className="px-2.5 py-1 text-[11px] font-medium text-muted">
            单选聚焦阶段（主区仅展示当前阶段）
          </div>
          <div className="mt-0.5 space-y-0.5">
            {options.map((opt) => {
              const selected = opt.value === stage;
              return (
                <button
                  key={opt.value}
                  type="button"
                  role="option"
                  aria-selected={selected}
                  onClick={() => {
                    setOpen(false);
                    if (!selected) onSelect(opt.value);
                  }}
                  className={`flex w-full items-start justify-between gap-2 rounded-row px-2.5 py-2 text-left transition-colors ${
                    selected
                      ? "bg-accent-soft text-accent"
                      : "text-text hover:bg-surface"
                  }`}
                >
                  <div className="min-w-0">
                    <div className="text-[13px] font-medium leading-tight">{opt.label}</div>
                    <div className="mt-0.5 text-[11px] text-muted">{STAGE_HINTS[opt.value]}</div>
                  </div>
                  {selected && <Check size={14} className="mt-0.5 shrink-0 text-accent" aria-hidden="true" />}
                </button>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );
}
