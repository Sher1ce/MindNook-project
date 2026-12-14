import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import type { CoursePace, CourseSpec, CourseSpecInput } from "../../api/types";
import { customLessonRange, normalizeCourseSpec, presetLessonCounts } from "../../utils/courseV4";

const levels = ["零基础", "了解基本概念", "有相关基础拔高"];
const goals = ["快速上手实操", "系统吃透原理", "应试面试突击", "解决具体项目问题"];
const styles = ["实战带练", "直观图解＋类比", "苏格拉底启发式", "严谨推导"];
const focusPresets = ["多用例题", "优先讲难点", "补齐基础"];
const customOption = "__custom__";

export function courseSpecValues(input?: CourseSpecInput | null): CourseSpec {
  return normalizeCourseSpec(input ?? {})!;
}

export function courseSpecPayload(values: CourseSpec): CourseSpecInput {
  const { target_lessons, ...preferences } = values;
  return {
    ...preferences,
    ...(values.pace === "adaptive" ? {} : { target_lessons }),
    focus_constraints: {
      ...values.focus_constraints,
      tags: [...new Set(values.focus_constraints.tags.map(tag => tag.trim()).filter(Boolean))],
      notes: values.focus_constraints.notes.trim(),
    },
  };
}

function Preference({ label, options, value, onChange }: {
  label: string;
  options: string[];
  value: string;
  onChange: (value: string) => void;
}) {
  const [editingCustom, setEditingCustom] = useState(false);
  const inOptions = options.includes(value);
  useEffect(() => {
    if (inOptions) setEditingCustom(false);
  }, [inOptions]);
  const custom = editingCustom || !inOptions;
  return (
    <div className="min-w-0 space-y-2">
      <label className="block space-y-1.5 text-[13px] font-medium text-text">
        <span>{label}</span>
        <select className="w-full min-w-0" value={custom ? customOption : value} onChange={event => {
          const next = event.target.value;
          setEditingCustom(next === customOption);
          onChange(next === customOption ? "" : next);
        }}>
          {options.map(option => <option key={option}>{option}</option>)}
          <option value={customOption}>自定义</option>
        </select>
      </label>
      {custom && <input aria-label={`自定义${label}`} maxLength={300} required pattern=".*\S.*" className="w-full" value={value} onChange={event => onChange(event.target.value)} />}
    </div>
  );
}

export function CourseSpecFields({ value, onChange, disabled, children }: {
  value: CourseSpec;
  onChange: (value: CourseSpec) => void;
  disabled?: boolean;
  children?: ReactNode;
}) {
  const tagsHint = useId();
  const tagInput = useRef<HTMLInputElement>(null);
  const parseTags = (text: string) => [...new Set(text.split(/[,，、]/).map(tag => tag.trim()).filter(Boolean))];
  const [tagText, setTagText] = useState(() => value.focus_constraints.tags.join("、"));
  const update = (changes: Partial<CourseSpec>) => onChange({ ...value, ...changes });

  useEffect(() => {
    const expected = value.focus_constraints.tags.join("、");
    if (parseTags(tagText).join("、") !== expected) {
      setTagText(expected);
      tagInput.current?.setCustomValidity("");
    }
  }, [value.focus_constraints.tags, tagText]);

  function updateTags(text: string) {
    setTagText(text);
    const tags = parseTags(text);
    tagInput.current?.setCustomValidity(tags.length > 12 || tags.some(tag => tag.length > 300) ? "最多填写 12 个标签，每个不超过 300 字。" : "");
    update({ focus_constraints: { ...value.focus_constraints, tags } });
  }

  return (
    <fieldset disabled={disabled} className="min-w-0 space-y-4">
      <legend className="sr-only">建课偏好</legend>
      <div className="grid gap-4 sm:grid-cols-2">
        <Preference label="已有基础" options={levels} value={value.learner_level} onChange={learner_level => update({ learner_level })} />
        <Preference label="学习目标类型" options={goals} value={value.goal_type} onChange={goal_type => update({ goal_type })} />
        <Preference label="讲授风格" options={styles} value={value.teaching_style} onChange={teaching_style => update({ teaching_style })} />
        <label className="block min-w-0 space-y-1.5 text-[13px] font-medium text-text">
          <span>课程节奏</span>
          <select className="w-full min-w-0" value={value.pace} onChange={event => {
            const pace = event.target.value as CoursePace;
            const target_lessons = pace === "adaptive" ? null
              : pace === "custom" ? (value.target_lessons ?? presetLessonCounts.standard) : presetLessonCounts[pace];
            update({ pace, target_lessons });
          }}>
            <option value="quick">快速（4 课）</option>
            <option value="standard">标准（6 课）</option>
            <option value="deep">深入（8 课）</option>
            <option value="adaptive">根据资料规划</option>
            <option value="custom">自定义</option>
          </select>
        </label>
        {value.pace === "custom" && <label className="block min-w-0 space-y-1.5 text-[13px] font-medium text-text">
          <span>目标课时数（{customLessonRange.min}–{customLessonRange.max}）</span>
          <input type="number" min={customLessonRange.min} max={customLessonRange.max} step={1} required className="w-full" value={value.target_lessons ?? ""} onChange={event => update({ target_lessons: event.target.value === "" ? null : Number(event.target.value) })} />
        </label>}
        <label className="block min-w-0 space-y-1.5 text-[13px] font-medium text-text">
          <span>预计总学时（1–40）</span>
          <input type="number" min={1} max={40} step={1} required className="w-full" value={value.duration_hours || ""} onChange={event => update({ duration_hours: Number(event.target.value) })} />
        </label>
      </div>
      <div className="space-y-3 rounded-row border border-line p-3">
        <p className="text-[13px] font-medium text-text">重点与限制 <span className="font-normal text-muted">（可选）</span></p>
        <div className="flex flex-wrap gap-2" role="group" aria-label="重点预设">
          {focusPresets.map(tag => {
            const tags = value.focus_constraints.tags;
            const selected = tags.includes(tag);
            return <button key={tag} type="button" aria-pressed={selected} disabled={!selected && tags.length >= 12}
              className={`min-h-9 rounded-control border px-2 text-[13px] disabled:opacity-50 ${selected ? "border-accent bg-surface text-accent" : "border-control text-muted hover:text-text"}`}
              onClick={() => updateTags((selected ? tags.filter(item => item !== tag) : [...tags, tag]).join("、"))}>{tag}</button>;
          })}
        </div>
        <label className="block space-y-1.5 text-[13px] text-text">
          <span>重点标签</span>
          <input ref={tagInput} aria-describedby={tagsHint} className="w-full" value={tagText} onChange={event => updateTags(event.target.value)} />
        </label>
        <p id={tagsHint} className="text-[13px] text-muted">用逗号或顿号分隔，最多 12 个。</p>
        <label className="block space-y-1.5 text-[13px] text-text">
          <span>其他偏好</span>
          <textarea className="w-full" rows={2} maxLength={500} value={value.focus_constraints.notes} onChange={event => update({ focus_constraints: { ...value.focus_constraints, notes: event.target.value } })} placeholder="例如先讲第三章，略过已掌握的内容" />
        </label>
      </div>
      {children}
    </fieldset>
  );
}
