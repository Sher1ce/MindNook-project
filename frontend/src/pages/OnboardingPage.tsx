import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { ArrowLeft, ArrowRight, Check } from "lucide-react";
import { api, ApiError } from "../api/client";
import { useToast } from "../components/Toast";
import { OnboardingPreviewCard } from "../components/onboarding/OnboardingPreviewCard";
import { OnboardingSteps } from "../components/onboarding/OnboardingSteps";
import {
  buildOnboardingSubjects,
  DEFAULT_ONBOARDING_DRAFT,
  GOAL_OPTIONS,
  STEP_META,
  writeLocalOnboardingResolved,
  type OnboardingDraft,
} from "../components/onboarding/onboardingOptions";

function isUnavailableEndpoint(error: unknown): boolean {
  return error instanceof ApiError && [404, 405, 501].includes(error.status);
}

/** 4 步冷启动建档页（/onboarding）：30 秒卡片式点选 + 实时画像预览。 */
export function OnboardingPage() {
  const navigate = useNavigate();
  const toast = useToast();
  const [step, setStep] = useState(1);
  const [draft, setDraft] = useState<OnboardingDraft>(DEFAULT_ONBOARDING_DRAFT);
  const [submitting, setSubmitting] = useState(false);

  const currentMeta = STEP_META[step - 1] ?? STEP_META[0];

  function patchDraft(patch: Partial<OnboardingDraft>) {
    setDraft((prev) => ({ ...prev, ...patch }));
  }

  async function handleSkip() {
    if (submitting) return;
    setSubmitting(true);
    try {
      await api.submitOnboarding({ action: "skip" });
    } catch (error) {
      if (!isUnavailableEndpoint(error)) {
        toast(error);
      }
    } finally {
      writeLocalOnboardingResolved("skipped");
      setSubmitting(false);
      navigate("/", { replace: true });
    }
  }

  async function handleComplete() {
    if (submitting) return;
    setSubmitting(true);
    const goalLabel = GOAL_OPTIONS.find((item) => item.value === draft.goalType)?.label ?? "日常巩固";
    const subjects = buildOnboardingSubjects(draft);
    const hasEnglish = draft.selectedGenerals.includes("英语");
    try {
      await api.submitOnboarding({
        action: "complete",
        grade: draft.grade,
        major: draft.major,
        subjects,
        english_stage: hasEnglish ? draft.englishStage : null,
        goal_type: draft.goalType,
        goal_label: goalLabel,
        target_date: draft.targetDate || null,
        baseline_level: draft.baselineLevel,
        daily_budget_minutes: draft.dailyBudgetMinutes,
        teaching_preference: draft.teachingPreference,
      });
      writeLocalOnboardingResolved("completed");
      window.dispatchEvent(new CustomEvent("mindnook:subjects-changed"));
      toast("学习画像已建档，正在为你安排今日学习", "success");
      navigate("/", { replace: true });
    } catch (error) {
      if (isUnavailableEndpoint(error)) {
        writeLocalOnboardingResolved("completed");
        toast("已保存本地偏好，进入今日学习", "success");
        navigate("/", { replace: true });
      } else {
        toast(error);
      }
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="min-h-dvh bg-transparent pt-[var(--desktop-titlebar-height)] text-text">
      <div className="mx-auto flex w-full max-w-[1040px] flex-col px-4 py-6 md:px-8 md:py-9">
        {/* 顶栏：品牌 + 跳过入口 */}
        <header className="flex items-center justify-between gap-3 border-b border-line pb-4">
          <div className="flex items-center gap-2.5">
            <span
              aria-hidden="true"
              className="grid h-7 w-7 place-items-center rounded-[6px] bg-accent font-sans text-[13px] font-semibold text-accent-ink"
            >
              M
            </span>
            <div>
              <h1 className="font-sans text-[16px] font-semibold leading-tight text-text">
                MindNook · 30 秒建立学习画像
              </h1>
              <p className="text-[12px] text-muted">点选即可完成，随时可在学习报告中微调</p>
            </div>
          </div>
          <button
            type="button"
            disabled={submitting}
            onClick={() => void handleSkip()}
            className="rounded-control px-3 py-1.5 text-[13px] text-muted transition-colors hover:bg-surface hover:text-text disabled:opacity-50"
          >
            跳过，先看看
          </button>
        </header>

        {/* 4 步进度条 */}
        <ol aria-label="建档步骤" className="mt-5 grid grid-cols-4 gap-2">
          {STEP_META.map((item) => {
            const active = item.id === step;
            const done = item.id < step;
            return (
              <li key={item.id}>
                <button
                  type="button"
                  onClick={() => setStep(item.id)}
                  className={`flex w-full items-center gap-2 rounded-row border px-2.5 py-2 text-left transition-colors ${
                    active
                      ? "border-accent bg-accent-soft/60 text-accent"
                      : done
                        ? "border-line bg-ground text-text hover:border-control"
                        : "border-line bg-right-pane text-muted hover:border-control"
                  }`}
                >
                  <span
                    className={`num grid h-5 w-5 shrink-0 place-items-center rounded-full text-[11px] font-semibold ${
                      active
                        ? "bg-accent text-accent-ink"
                        : done
                          ? "bg-jade-soft text-jade"
                          : "bg-surface text-muted"
                    }`}
                  >
                    {done ? <Check size={11} /> : item.id}
                  </span>
                  <span className="truncate text-[12px] font-medium">{item.title}</span>
                </button>
              </li>
            );
          })}
        </ol>

        {/* 主体：左 2fr 表单卡 + 右 1fr 实时画像预览 */}
        <div className="mt-6 grid grid-cols-1 items-start gap-6 lg:grid-cols-3">
          <section className="rounded-panel border border-line bg-ground p-5 lg:col-span-2 md:p-6">
            <div className="mb-5 border-b border-rule pb-3.5">
              <div className="num text-[12px] font-medium text-accent">STEP {step} / 4</div>
              <h2 className="mt-0.5 font-sans text-[18px] font-semibold text-text">{currentMeta.title}</h2>
              <p className="mt-1 text-[13px] text-muted">{currentMeta.subtitle}</p>
            </div>

            <OnboardingSteps step={step} draft={draft} onChange={patchDraft} />

            <div className="mt-6 flex flex-wrap items-center justify-between gap-3 border-t border-rule pt-4">
              <button
                type="button"
                disabled={step === 1 || submitting}
                onClick={() => setStep((prev) => Math.max(1, prev - 1))}
                className="button-secondary inline-flex h-9 items-center gap-1.5 rounded-control px-3.5 text-[13px] font-medium disabled:opacity-40"
              >
                <ArrowLeft size={14} aria-hidden="true" />
                上一步
              </button>

              {step < 4 ? (
                <button
                  type="button"
                  disabled={submitting}
                  onClick={() => setStep((prev) => Math.min(4, prev + 1))}
                  className="button-primary inline-flex h-9 items-center gap-1.5 rounded-control px-4 text-[13px] font-medium"
                >
                  下一步
                  <ArrowRight size={14} aria-hidden="true" />
                </button>
              ) : (
                <button
                  type="button"
                  disabled={submitting}
                  onClick={() => void handleComplete()}
                  className="button-primary inline-flex h-9 items-center gap-1.5 rounded-control px-4 text-[13px] font-medium disabled:opacity-50"
                >
                  {submitting ? "正在保存画像…" : "完成建档并进入今日学习"}
                  <ArrowRight size={14} aria-hidden="true" />
                </button>
              )}
            </div>
          </section>

          <OnboardingPreviewCard draft={draft} step={step} />
        </div>
      </div>
    </div>
  );
}
