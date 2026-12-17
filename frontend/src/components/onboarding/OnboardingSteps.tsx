import { useState } from "react";
import { Check, ChevronDown, Plus, X } from "lucide-react";
import type { EnglishStage } from "../../api/types";
import {
  BASELINE_OPTIONS,
  BUDGET_OPTIONS,
  ENGLISH_STAGE_OPTIONS,
  englishStageLabel,
  formatOffsetDate,
  GENERAL_SUBJECTS,
  GOAL_OPTIONS,
  GRADE_OPTIONS,
  MAJOR_OPTIONS,
  TEACHING_OPTIONS,
  type OnboardingDraft,
} from "./onboardingOptions";

interface OnboardingStepsProps {
  step: number;
  draft: OnboardingDraft;
  onChange: (patch: Partial<OnboardingDraft>) => void;
}

export function OnboardingSteps({ step, draft, onChange }: OnboardingStepsProps) {
  const [customSubjectInput, setCustomSubjectInput] = useState("");
  const [customMajorInput, setCustomMajorInput] = useState("");

  function toggleGeneralSubject(name: string) {
    const exists = draft.selectedGenerals.includes(name);
    onChange({
      selectedGenerals: exists
        ? draft.selectedGenerals.filter((item) => item !== name)
        : [...draft.selectedGenerals, name],
    });
  }

  function addCustomSubject() {
    const cleaned = customSubjectInput.trim();
    if (!cleaned) return;
    if (!draft.customSubjects.includes(cleaned) && !draft.selectedGenerals.includes(cleaned)) {
      onChange({ customSubjects: [...draft.customSubjects, cleaned] });
    }
    setCustomSubjectInput("");
  }

  function removeCustomSubject(name: string) {
    onChange({ customSubjects: draft.customSubjects.filter((item) => item !== name) });
  }

  if (step === 1) {
    return (
      <div className="space-y-5">
        <div>
          <label className="mb-2 block text-[13px] font-medium text-text">当前年级 / 阶段</label>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
            {GRADE_OPTIONS.map((grade) => {
              const selected = draft.grade === grade;
              return (
                <button
                  key={grade}
                  type="button"
                  aria-pressed={selected}
                  onClick={() => onChange({ grade })}
                  className={`flex h-10 items-center justify-between rounded-row border px-3 text-[13px] font-medium transition-colors ${
                    selected
                      ? "border-accent bg-accent-soft text-accent"
                      : "border-line bg-ground text-text hover:border-control hover:bg-surface/60"
                  }`}
                >
                  <span>{grade}</span>
                  {selected && <Check size={14} aria-hidden="true" />}
                </button>
              );
            })}
          </div>
        </div>

        <div>
          <label className="mb-2 block text-[13px] font-medium text-text">专业方向</label>
          <div className="flex flex-wrap gap-2">
            {MAJOR_OPTIONS.map((major) => {
              const selected = draft.major === major;
              return (
                <button
                  key={major}
                  type="button"
                  aria-pressed={selected}
                  onClick={() => {
                    onChange({ major });
                    setCustomMajorInput("");
                  }}
                  className={`rounded-full border px-3 py-1.5 text-[13px] transition-colors ${
                    selected
                      ? "border-accent bg-accent-soft font-medium text-accent"
                      : "border-line bg-ground text-text hover:border-control hover:bg-surface/60"
                  }`}
                >
                  {major}
                </button>
              );
            })}
          </div>
          <div className="mt-3 flex items-center gap-2">
            <input
              type="text"
              value={customMajorInput}
              maxLength={30}
              placeholder="或者输入你的具体专业（选填）"
              onChange={(event) => {
                setCustomMajorInput(event.target.value);
                if (event.target.value.trim()) onChange({ major: event.target.value.trim() });
              }}
              className="h-9 flex-1 text-[13px]"
            />
          </div>
        </div>
      </div>
    );
  }

  if (step === 2) {
    const englishSelected = draft.selectedGenerals.includes("英语");
    return (
      <div className="space-y-5">
        <div>
          <label className="mb-2 block text-[13px] font-medium text-text">通识与高频学科（可多选）</label>
          <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
            {GENERAL_SUBJECTS.map((item) => {
              const selected = draft.selectedGenerals.includes(item.name);
              const isEnglish = item.name === "英语";
              return (
                <div
                  key={item.name}
                  className={`rounded-panel border p-3 transition-colors ${
                    selected
                      ? "border-accent bg-accent-soft/45"
                      : "border-line bg-ground hover:border-control"
                  }`}
                >
                  <button
                    type="button"
                    aria-pressed={selected}
                    onClick={() => toggleGeneralSubject(item.name)}
                    className="flex w-full items-start justify-between gap-2 text-left"
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span className={`text-[14px] font-medium ${selected ? "text-accent" : "text-text"}`}>
                          {item.name}
                        </span>
                        {isEnglish && selected && (
                          <span className="rounded-full bg-amber-soft px-2 py-0.5 text-[11px] font-medium text-amber">
                            {englishStageLabel(draft.englishStage)}
                          </span>
                        )}
                      </div>
                      <p className="mt-0.5 text-[12px] text-muted">{item.desc}</p>
                    </div>
                    <span
                      aria-hidden="true"
                      className={`mt-0.5 grid h-5 w-5 shrink-0 place-items-center rounded-full border ${
                        selected
                          ? "border-accent bg-accent text-accent-ink"
                          : "border-control bg-ground"
                      }`}
                    >
                      {selected && <Check size={12} />}
                    </span>
                  </button>

                  {isEnglish && englishSelected && (
                    <div className="mt-2.5 flex items-center justify-between gap-2 border-t border-rule pt-2.5">
                      <label htmlFor="onboarding-english-stage" className="text-[12px] text-muted">
                        当前阶段
                      </label>
                      <div className="relative">
                        <select
                          id="onboarding-english-stage"
                          value={draft.englishStage}
                          onChange={(event) => onChange({ englishStage: event.target.value as EnglishStage })}
                          className="h-8 appearance-none rounded-control border border-control bg-ground pl-2.5 pr-7 text-[12px] font-medium text-text focus:border-accent"
                        >
                          {ENGLISH_STAGE_OPTIONS.map((opt) => (
                            <option key={opt.value} value={opt.value}>
                              {opt.label}
                            </option>
                          ))}
                        </select>
                        <ChevronDown
                          size={13}
                          aria-hidden="true"
                          className="pointer-events-none absolute right-2 top-1/2 -translate-y-1/2 text-muted"
                        />
                      </div>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>

        <div>
          <label htmlFor="onboarding-custom-subject" className="mb-2 block text-[13px] font-medium text-text">
            添加专业课 / 自定义学科
          </label>
          <div className="flex items-center gap-2">
            <input
              id="onboarding-custom-subject"
              type="text"
              value={customSubjectInput}
              maxLength={24}
              placeholder="如：操作系统、微观经济学、信号与系统"
              onChange={(event) => setCustomSubjectInput(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter") {
                  event.preventDefault();
                  addCustomSubject();
                }
              }}
              className="h-9 flex-1 text-[13px]"
            />
            <button
              type="button"
              onClick={addCustomSubject}
              className="button-secondary inline-flex h-9 shrink-0 items-center gap-1 rounded-control px-3 text-[13px] font-medium"
            >
              <Plus size={14} aria-hidden="true" />
              添加
            </button>
          </div>
          {draft.customSubjects.length > 0 && (
            <div className="mt-2.5 flex flex-wrap gap-1.5">
              {draft.customSubjects.map((name) => (
                <span
                  key={name}
                  className="inline-flex items-center gap-1 rounded-full border border-accent/30 bg-accent-soft px-2.5 py-0.5 text-[12px] font-medium text-accent"
                >
                  <span>{name}</span>
                  <button
                    type="button"
                    aria-label={`移除 ${name}`}
                    onClick={() => removeCustomSubject(name)}
                    className="rounded-full p-0.5 hover:bg-accent/15"
                  >
                    <X size={11} />
                  </button>
                </span>
              ))}
            </div>
          )}
        </div>
      </div>
    );
  }

  if (step === 3) {
    return (
      <div className="space-y-5">
        <div>
          <label className="mb-2 block text-[13px] font-medium text-text">现阶段主攻目标</label>
          <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
            {GOAL_OPTIONS.map((item) => {
              const selected = draft.goalType === item.value;
              return (
                <button
                  key={item.value}
                  type="button"
                  aria-pressed={selected}
                  onClick={() => onChange({ goalType: item.value })}
                  className={`rounded-panel border p-3 text-left transition-colors ${
                    selected
                      ? "border-accent bg-accent-soft/50"
                      : "border-line bg-ground hover:border-control"
                  }`}
                >
                  <div className="flex items-center justify-between">
                    <span className={`text-[14px] font-medium ${selected ? "text-accent" : "text-text"}`}>
                      {item.label}
                    </span>
                    {selected && <Check size={14} className="text-accent" aria-hidden="true" />}
                  </div>
                  <p className="mt-1 text-[12px] text-muted">{item.desc}</p>
                </button>
              );
            })}
          </div>
        </div>

        <div>
          <label htmlFor="onboarding-target-date" className="mb-2 block text-[13px] font-medium text-text">
            目标日期（选填，用于生成备考倒计时）
          </label>
          <div className="flex flex-wrap items-center gap-2">
            <input
              id="onboarding-target-date"
              type="date"
              value={draft.targetDate}
              onChange={(event) => onChange({ targetDate: event.target.value })}
              className="num h-9 w-44 text-[13px]"
            />
            {[
              { label: "2 周后", days: 14 },
              { label: "1 个月后", days: 30 },
              { label: "3 个月后", days: 90 },
            ].map((preset) => (
              <button
                key={preset.label}
                type="button"
                onClick={() => onChange({ targetDate: formatOffsetDate(preset.days) })}
                className="rounded-full border border-line bg-ground px-2.5 py-1 text-[12px] text-muted transition-colors hover:border-control hover:text-text"
              >
                {preset.label}
              </button>
            ))}
            {draft.targetDate && (
              <button
                type="button"
                onClick={() => onChange({ targetDate: "" })}
                className="text-[12px] text-muted hover:text-text hover:underline"
              >
                清除
              </button>
            )}
          </div>
        </div>

        <div>
          <label className="mb-2 block text-[13px] font-medium text-text">当前基础自评</label>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            {BASELINE_OPTIONS.map((item) => {
              const selected = draft.baselineLevel === item.value;
              return (
                <button
                  key={item.value}
                  type="button"
                  aria-pressed={selected}
                  onClick={() => onChange({ baselineLevel: item.value })}
                  className={`rounded-row border px-3 py-2.5 text-left transition-colors ${
                    selected
                      ? "border-accent bg-accent-soft/50"
                      : "border-line bg-ground hover:border-control"
                  }`}
                >
                  <div className={`text-[13px] font-medium ${selected ? "text-accent" : "text-text"}`}>
                    {item.label}
                  </div>
                  <p className="mt-0.5 text-[12px] text-muted">{item.desc}</p>
                </button>
              );
            })}
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <div>
        <label className="mb-2 block text-[13px] font-medium text-text">每日学习预算</label>
        <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
          {BUDGET_OPTIONS.map((minutes) => {
            const selected = draft.dailyBudgetMinutes === minutes;
            return (
              <button
                key={minutes}
                type="button"
                aria-pressed={selected}
                onClick={() => onChange({ dailyBudgetMinutes: minutes })}
                className={`flex flex-col items-center justify-center rounded-panel border py-3.5 transition-colors ${
                  selected
                    ? "border-accent bg-accent-soft text-accent"
                    : "border-line bg-ground text-text hover:border-control"
                }`}
              >
                <span className="num text-[18px] font-semibold">{minutes}</span>
                <span className="mt-0.5 text-[12px] text-muted">分钟 / 天</span>
              </button>
            );
          })}
        </div>
      </div>

      <div>
        <label className="mb-2 block text-[13px] font-medium text-text">导师讲解偏好</label>
        <div className="space-y-2">
          {TEACHING_OPTIONS.map((item) => {
            const selected = draft.teachingPreference === item.value;
            return (
              <button
                key={item.value}
                type="button"
                aria-pressed={selected}
                onClick={() => onChange({ teachingPreference: item.value })}
                className={`flex w-full items-center justify-between gap-3 rounded-panel border px-3.5 py-3 text-left transition-colors ${
                  selected
                    ? "border-accent bg-accent-soft/50"
                    : "border-line bg-ground hover:border-control"
                }`}
              >
                <div>
                  <div className={`text-[14px] font-medium ${selected ? "text-accent" : "text-text"}`}>
                    {item.label}
                  </div>
                  <p className="mt-0.5 text-[12px] text-muted">{item.desc}</p>
                </div>
                <span
                  aria-hidden="true"
                  className={`grid h-5 w-5 shrink-0 place-items-center rounded-full border ${
                    selected ? "border-accent bg-accent text-accent-ink" : "border-control bg-ground"
                  }`}
                >
                  {selected && <Check size={12} />}
                </span>
              </button>
            );
          })}
        </div>
      </div>
    </div>
  );
}
