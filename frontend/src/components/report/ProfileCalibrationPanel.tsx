import { CheckCircle2, RotateCcw, SlidersHorizontal, Sparkles } from "lucide-react";
import type {
  OnboardingGoalType,
  ProfileAdjustmentRecord,
  ProfileCalibrationState,
  TeachingPreference,
} from "../../api/types";
import { GOAL_OPTIONS, TEACHING_OPTIONS } from "../onboarding/onboardingOptions";

interface ProfileCalibrationPanelProps {
  calibration: ProfileCalibrationState;
  savingField: string | null;
  undoingId: string | null;
  lastNotice: string | null;
  onChangeDifficulty: (level: number) => Promise<void>;
  onChangeGoal: (goal: OnboardingGoalType) => Promise<void>;
  onChangeTeachingPreference: (pref: TeachingPreference) => Promise<void>;
  onUndoAdjustment: (record: ProfileAdjustmentRecord) => Promise<void>;
}

const DIFFICULTY_LABELS: Record<number, string> = {
  1: "1 档 · 基础打底",
  2: "2 档 · 稳步跟做",
  3: "3 档 · 标准进阶",
  4: "4 档 · 变式拔高",
  5: "5 档 · 综合压轴",
};

/**
 * 右栏：我的学习偏好
 * - 手动难度滑块（1-5 档）、主攻目标与教学偏好切换（立即生效提示）
 * - AI 近期自动校准记录 + 一键「撤销」
 */
export function ProfileCalibrationPanel({
  calibration,
  savingField,
  undoingId,
  lastNotice,
  onChangeDifficulty,
  onChangeGoal,
  onChangeTeachingPreference,
  onUndoAdjustment,
}: ProfileCalibrationPanelProps) {
  const goal = GOAL_OPTIONS.find(item => item.value === calibration.primary_goal);
  const style = TEACHING_OPTIONS.find(item => item.value === calibration.teaching_preference);
  const aiAdjustments = calibration.adjustments.filter((item) => item.actor === "ai");

  return (
    <aside aria-label="我的学习偏好" className="space-y-4">
      <section className="rounded-panel border border-line bg-right-pane p-4">
        <div className="flex items-center gap-2 border-b border-rule pb-2.5">
          <SlidersHorizontal size={15} className="text-accent" aria-hidden="true" />
          <div>
            <h2 className="font-sans text-[14px] font-semibold text-text">我的学习偏好</h2>
            <p className="text-[13px] text-muted">{[goal?.label, style?.label, DIFFICULTY_LABELS[calibration.difficulty_level]].filter(Boolean).join(" · ")}</p>
          </div>
        </div>

        {lastNotice && (
          <div
            role="status"
            className="mt-3 flex items-start gap-2 rounded-row border border-jade/35 bg-jade-soft px-3 py-2 text-[12px] text-jade"
          >
            <CheckCircle2 size={14} className="mt-0.5 shrink-0" aria-hidden="true" />
            <span>{lastNotice}</span>
          </div>
        )}

        {/* 1. 手动难度滑块（1–5 档） */}
        <div className="mt-4">
          <div className="flex items-center justify-between gap-2 text-[12px]">
            <label htmlFor="profile-difficulty-slider" className="font-medium text-text">
              手动题目难度锁定
            </label>
            <span className="num rounded-full bg-accent-soft px-2 py-0.5 text-[11px] font-medium text-accent">
              {DIFFICULTY_LABELS[calibration.difficulty_level] ?? `${calibration.difficulty_level} 档`}
            </span>
          </div>
          <input
            id="profile-difficulty-slider"
            type="range"
            min={1}
            max={5}
            step={1}
            disabled={savingField === "difficulty_level"}
            value={calibration.difficulty_level}
            onChange={(event) => void onChangeDifficulty(Number(event.target.value))}
            className="mt-2 w-full cursor-pointer accent-[var(--accent)]"
          />
          <div className="num mt-1 flex justify-between text-[10px] text-muted">
            <span>1 基础</span>
            <span>2 跟做</span>
            <span>3 标准</span>
            <span>4 拔高</span>
            <span>5 压轴</span>
          </div>
        </div>

        {/* 2. 主攻目标切换 */}
        <div className="mt-4 border-t border-rule pt-3.5">
          <div className="mb-2 text-[12px] font-medium text-text">主攻目标</div>
          <div className="grid grid-cols-2 gap-1.5">
            {GOAL_OPTIONS.map((opt) => {
              const active = calibration.primary_goal === opt.value;
              return (
                <button
                  key={opt.value}
                  type="button"
                  aria-pressed={active}
                  disabled={savingField === "primary_goal"}
                  onClick={() => {
                    if (!active) void onChangeGoal(opt.value);
                  }}
                  className={`mn-press rounded-row border px-2.5 py-2 text-left text-[12px] transition-colors ${
                    active
                      ? "border-accent bg-accent-soft font-medium text-accent"
                      : "border-line bg-ground text-muted hover:border-control hover:text-text"
                  }`}
                >
                  {opt.label}
                </button>
              );
            })}
          </div>
        </div>

        {/* 3. 教学偏好切换 */}
        <div className="mt-4 border-t border-rule pt-3.5">
          <div className="mb-2 text-[12px] font-medium text-text">教学讲解偏好</div>
          <div className="space-y-1.5">
            {TEACHING_OPTIONS.map((opt) => {
              const active = calibration.teaching_preference === opt.value;
              return (
                <button
                  key={opt.value}
                  type="button"
                  aria-pressed={active}
                  disabled={savingField === "teaching_preference"}
                  onClick={() => {
                    if (!active) void onChangeTeachingPreference(opt.value);
                  }}
                  className={`mn-press flex w-full items-start justify-between gap-2 rounded-row border px-3 py-2 text-left transition-colors ${
                    active
                      ? "border-accent bg-accent-soft text-accent"
                      : "border-line bg-ground text-text hover:border-control"
                  }`}
                >
                  <div className="min-w-0">
                    <div className="text-[12px] font-medium">{opt.label}</div>
                    <div className="mt-0.5 text-[11px] text-muted">{opt.desc}</div>
                  </div>
                </button>
              );
            })}
          </div>
        </div>

        <p className="mt-3.5 border-t border-rule pt-2.5 text-[11px] leading-relaxed text-muted">
          手动调节仅控制出题梯度与讲解风格，下一题与下一段讲解立刻生效，不影响客观错题账本与真实掌握度证据。
        </p>
      </section>

      {/* AI 近期自动校准记录 */}
      <section aria-label="AI 近期自动校准记录" className="rounded-panel border border-line bg-ground p-4">
        <div className="flex items-center justify-between gap-2 border-b border-rule pb-2.5">
          <div className="flex items-center gap-1.5">
            <Sparkles size={14} className="text-amber" aria-hidden="true" />
            <h2 className="font-sans text-[14px] font-semibold text-text">AI 近期自动校准记录</h2>
          </div>
          <span className="num text-[11px] text-muted">{aiAdjustments.length} 条</span>
        </div>

        {aiAdjustments.length === 0 ? (
          <div className="mt-3 rounded-row border border-dashed border-control bg-right-pane px-3 py-4 text-[12px] text-muted">
            近期暂无 AI 自动校准记录。当系统根据连续作答表现微调难度或节奏时，会列于此处并支持随时一键撤销。
          </div>
        ) : (
          <ul className="mt-3 space-y-2">
            {aiAdjustments.map((adj) => {
              const busy = undoingId === adj.id;
              return (
                <li
                  key={adj.id}
                  className={`rounded-row border px-3 py-2.5 text-[12px] ${
                    adj.undone
                      ? "border-rule bg-right-pane/50 opacity-70"
                      : "border-line bg-right-pane"
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className={`font-medium ${adj.undone ? "text-muted line-through" : "text-text"}`}>
                        {adj.title}
                      </div>
                      {(adj.old_value || adj.new_value) && (
                        <div className="mt-0.5 text-[11px] text-muted">
                          {adj.old_value ?? "默认"} → <span className="font-medium text-accent">{adj.new_value ?? "已更新"}</span>
                        </div>
                      )}
                      {adj.reason && <p className="mt-1 text-[11px] text-muted">{adj.reason}</p>}
                    </div>

                    {adj.undone ? (
                      <span className="shrink-0 rounded-full bg-surface px-2 py-0.5 text-[10px] text-muted">
                        已撤销
                      </span>
                    ) : adj.can_undo ? (
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void onUndoAdjustment(adj)}
                        className="mn-press inline-flex h-7 shrink-0 items-center gap-1 rounded-control border border-line bg-ground px-2 text-[11px] font-medium text-muted hover:border-cinnabar/40 hover:text-cinnabar disabled:opacity-50"
                      >
                        <RotateCcw size={11} aria-hidden="true" />
                        {busy ? "撤销中…" : "撤销"}
                      </button>
                    ) : null}
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </section>
    </aside>
  );
}
