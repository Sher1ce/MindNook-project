import { useSearchParams } from "react-router-dom";
import { useEffect, useState } from "react";
import { RotateCcw } from "lucide-react";
import { PageHeader } from "../components/PageHeader";
import { TodayPage } from "./TodayPage";
import { QuizPage } from "./QuizPage";
import { ReviewPage } from "./ReviewPage";
import { GoodQuestionsPage } from "./GoodQuestionsPage";
import { CramPage } from "./CramPage";
import { LearningSuggestionCard } from "../components/LearningSuggestionCard";
import { DailyPlanPanel } from "../components/DailyPlanPanel";
import { Button } from "../components/Button";
import { Modal } from "../components/Modal";
import { api } from "../api/client";
import type { RetentionAnswer, RetentionDueItem, RetentionSummary } from "../api/types";
import { DailyPlanProvider, useDailyPlan, useOptionalDailyPlan } from "../hooks/useDailyPlan";
import { r7PlanEnabled } from "../utils/r7";
import { planPendingCount } from "../utils/dailyPlan";

function formatDue(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? value
    : date.toLocaleString("zh-CN", { month: "numeric", day: "numeric", hour: "2-digit", minute: "2-digit" });
}

/** 今日任务顶部的待复测入口；没有到期题目时不占位。 */
function RetentionCard() {
  const [summary, setSummary] = useState<RetentionSummary | null>(null);
  const [open, setOpen] = useState(false);
  const [revision, setRevision] = useState(0);
  // R7：复测作答与计划共享状态，作答成功 / 关闭弹窗后统一失效计划缓存。
  const planCtx = useOptionalDailyPlan();
  const invalidatePlan = planCtx?.invalidate;

  useEffect(() => {
    const controller = new AbortController();
    void api.retentionSummary(undefined, controller.signal).then((data) => {
      if (!controller.signal.aborted) setSummary(data);
    }).catch(() => {
      // 概览不可用时保持页面原样，不阻断今日任务。
      if (!controller.signal.aborted) setSummary(null);
    });
    return () => controller.abort();
  }, [revision, invalidatePlan]);

  if (!summary || summary.due_today <= 0) return null;
  const rate = summary.passed_rate_7d === null ? "近 7 天暂无判定" : `近 7 天通过率 ${summary.passed_rate_7d}%`;
  return (
    <section aria-label="今日复测" className="mb-6">
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="b-card flex w-full flex-wrap items-center justify-between gap-4 p-5 text-left transition-colors hover:border-accent"
      >
        <span className="flex min-w-0 items-center gap-3">
          <span aria-hidden="true" className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-surface text-accent">
            <RotateCcw size={20} />
          </span>
          <span className="min-w-0">
            <span className="block text-base font-semibold text-text">待复测 {summary.due_today} 题</span>
            <span className="mt-0.5 block break-words text-sm text-muted">到期错题按 3 天间隔回访 · {rate}</span>
          </span>
        </span>
        <span className="shrink-0 text-sm font-medium text-accent">去复测 →</span>
      </button>
      {open && (
        <RetentionModal
          summary={summary}
          onClose={() => {
            setOpen(false);
            setRevision((value) => value + 1);
            planCtx?.invalidate();
          }}
          onAnswered={() => planCtx?.invalidate()}
        />
      )}
    </section>
  );
}

function RetentionModal({ summary, onClose, onAnswered }: {
  summary: RetentionSummary;
  onClose: () => void;
  onAnswered?: () => void;
}) {
  const [items, setItems] = useState<RetentionDueItem[] | null>(null);
  const [loadError, setLoadError] = useState("");
  const [revision, setRevision] = useState(0);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [results, setResults] = useState<Record<string, RetentionAnswer>>({});
  const [busyId, setBusyId] = useState("");
  const [activeId, setActiveId] = useState<string | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    setLoadError("");
    setItems(null);
    void api.retentionDue(undefined, controller.signal).then((data) => {
      if (!controller.signal.aborted) setItems(data);
    }).catch((cause: unknown) => {
      if (!controller.signal.aborted) {
        setLoadError(cause instanceof Error ? cause.message : "请稍后重试");
      }
    });
    return () => controller.abort();
  }, [revision]);

  async function submit(item: RetentionDueItem) {
    const answer = (answers[item.event_id] ?? "").trim();
    if (!answer || busyId) return;
    setBusyId(item.event_id);
    setError("");
    try {
      const result = await api.answerRetention(item.event_id, answer);
      setResults((old) => ({ ...old, [item.event_id]: result }));
      onAnswered?.();
      const next = items?.find((entry) => entry.event_id !== item.event_id
        && results[entry.event_id] === undefined);
      setActiveId(next?.event_id ?? null);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "提交失败，请重试");
    } finally {
      setBusyId("");
    }
  }

  const finished = items !== null && items.length > 0
    && items.every((item) => results[item.event_id] !== undefined);
  return (
    <Modal title="今日复测" onClose={onClose}>
      <p className="break-words text-sm text-muted">
        按 3 天间隔回访学过的内容，复测结果会写入学习记录并计入报告。
        {summary.passed_rate_7d !== null && `近 7 天通过率 ${summary.passed_rate_7d}%。`}
      </p>
      {loadError ? (
        <div role="alert" className="mt-4 flex flex-wrap items-center gap-3">
          <p className="min-w-0 break-words text-sm text-negative">复测列表加载失败，{loadError}</p>
          <Button variant="secondary" onClick={() => setRevision((value) => value + 1)}>重试</Button>
        </div>
      ) : items === null ? (
        <p role="status" className="mt-4 text-sm text-muted">正在加载待复测题目…</p>
      ) : items.length === 0 ? (
        <p role="status" className="mt-4 text-sm text-muted">今天没有到期的复测，去完成今日任务吧。</p>
      ) : (
        <>
          <ol className="mt-4 space-y-4">
            {items.map((item, index) => {
              const result = results[item.event_id];
              return (
                <li key={item.event_id} className="rounded-row border border-line p-4">
                  <p className="break-words text-sm font-medium text-text">
                    <span className="num mr-2 text-muted">{index + 1}.</span>
                    <span className="whitespace-pre-wrap">{item.question}</span>
                  </p>
                  <p className="mt-1 text-xs text-muted">到期时间 {formatDue(item.due_at)}</p>
                  {result ? (
                    <div role="status" className="mt-3 rounded-row border border-line bg-surface p-3 text-sm">
                      <p className={`font-medium ${result.correct ? "text-positive" : "text-negative"}`}>
                        {result.correct ? "回答正确，已巩固" : "回答错误，建议回看讲义块"}
                      </p>
                      <p className="mt-1 whitespace-pre-wrap break-words text-text">{result.feedback}</p>
                      <p className="mt-1 break-words text-xs text-muted">
                        {result.correct ? "建议：保持 3 天间隔，下次复测确认还记得。" : "建议：回看对应讲义块后，再排一次复测。"}
                      </p>
                    </div>
                  ) : activeId === item.event_id ? (
                    <div className="mt-3">
                      <label htmlFor={`retention-${item.event_id}`} className="block text-sm text-muted">你的作答</label>
                      <textarea
                        id={`retention-${item.event_id}`}
                        className="mt-2 min-h-24 w-full"
                        maxLength={16000}
                        autoFocus
                        value={answers[item.event_id] ?? ""}
                        placeholder="用自己的话回答，判分只依据讲义原文"
                        disabled={busyId === item.event_id}
                        onChange={(event) => setAnswers((old) => ({ ...old, [item.event_id]: event.target.value }))}
                      />
                      <div className="mt-2 flex justify-end gap-2">
                        <Button variant="ghost" onClick={() => setActiveId(null)}>收起</Button>
                        <Button
                          variant="secondary"
                          busy={busyId === item.event_id}
                          disabled={!answers[item.event_id]?.trim()}
                          onClick={() => void submit(item)}
                        >
                          提交复测
                        </Button>
                      </div>
                    </div>
                  ) : (
                    <div className="mt-3 flex justify-end">
                      <Button variant="secondary" onClick={() => setActiveId(item.event_id)}>去作答</Button>
                    </div>
                  )}
                </li>
              );
            })}
          </ol>
          {finished && (
            <p role="status" className="mt-4 rounded-row border border-line bg-surface p-3 text-sm text-positive">
              本次 {items.length} 道复测已完成，结果已写入学情记录。
            </p>
          )}
        </>
      )}
      {error && <p role="alert" className="mt-3 break-words text-sm text-negative">{error}</p>}
      {summary.failed_recent.length > 0 && (
        <section aria-label="最近复测未通过" className="mt-5 border-t border-line pt-4">
          <h3 className="text-sm font-medium text-text">最近未通过</h3>
          <ul className="mt-2 space-y-1">
            {summary.failed_recent.map((item) => (
              <li key={item.event_id} className="break-words text-sm text-muted">
                {item.question}
                {item.due_at && <span className="ml-2 text-xs">原定 {formatDue(item.due_at)}</span>}
              </li>
            ))}
          </ul>
        </section>
      )}
    </Modal>
  );
}

export function PracticePage() {
  if (r7PlanEnabled) return <R7PracticePage />;
  return <LegacyPracticePage />;
}

/* ------------------------------ R7：单队列收敛 ------------------------------ */

function PlanModeSync({ tab }: { tab: string }) {
  const { setMode, mode } = useDailyPlan();
  useEffect(() => {
    const next = tab === "cram" ? "cram" : "normal";
    if (next !== mode) setMode(next);
    // tab 驱动模式；面板内的手动切换不被这里的 effect 覆盖（仅在 tab 变化时执行）。
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tab]);
  return null;
}

/** 计划空态时把学习推荐作为解释入口，不另算今日队列。 */
function SuggestionWhenIdle() {
  const { plan, loading } = useDailyPlan();
  if (loading || !plan) return null;
  if (planPendingCount(plan) > 0) return null;
  return <LearningSuggestionCard />;
}

function R7PracticePage() {
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") ?? "review";
  const select = (value: string) => { const next = new URLSearchParams(params); next.set("tab", value); setParams(next); };
  return <DailyPlanProvider>
    <PlanModeSync tab={tab} />
    <PageHeader title="练习" description="从错题、自测和复测中巩固所学"
      primaryAction={tab !== "quiz" && <Button onClick={() => select("quiz")}>开始练习</Button>}
      segments={<div role="tablist" aria-label="练习分区" className="flex flex-wrap gap-2">{([["review", "错题"], ["quiz", "自测"], ["retest", "复测"]] as const).map(([value, label]) => <Button key={value} variant="secondary" role="tab" aria-selected={tab === value} aria-controls="practice-content" onClick={() => select(value)}>{label}</Button>)}</div>}
      overflowActions={<><Button variant="ghost" onClick={() => select("today")}>今日任务</Button><Button variant="ghost" onClick={() => select("good-questions")}>好题库</Button><Button variant="ghost" onClick={() => select("cram")}>考试救急</Button></>} />
    <div id="practice-content" role="tabpanel" className="min-w-0">
      {tab === "quiz" ? <QuizPage embedded />
        : tab === "retest" ? <RetentionCard />
        : tab === "today" ? <><DailyPlanPanel /><SuggestionWhenIdle /></>
        : tab === "good-questions" ? <GoodQuestionsPage embedded />
        : tab === "cram" ? <CramPage embedded />
        : <ReviewPage embedded />}
    </div>
  </DailyPlanProvider>;
}

/* ------------------------------ 旧实现（开关关闭时完全沿用） ------------------------------ */

function LegacyPracticePage() {
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") ?? "review";
  const select = (value: string) => { const next = new URLSearchParams(params); next.set("tab", value); setParams(next); };
  return <>
    <PageHeader title="练习" description="从错题、自测和复测中巩固所学"
      primaryAction={tab !== "quiz" && <Button onClick={() => select("quiz")}>开始练习</Button>}
      segments={<div role="tablist" aria-label="练习分区" className="flex flex-wrap gap-2">{([["review", "错题"], ["quiz", "自测"], ["retest", "复测"]] as const).map(([value, label]) => <Button key={value} variant="secondary" role="tab" aria-selected={tab === value} aria-controls="practice-content" onClick={() => select(value)}>{label}</Button>)}</div>}
      overflowActions={<><Button variant="ghost" onClick={() => select("today")}>今日任务</Button><Button variant="ghost" onClick={() => select("good-questions")}>好题库</Button><Button variant="ghost" onClick={() => select("cram")}>考试救急</Button></>} />
    <div id="practice-content" role="tabpanel" className="min-w-0">
      {tab === "quiz" ? <QuizPage embedded /> : tab === "retest" ? <><RetentionCard /><DailyPlanPanel /></> : tab === "today" ? <><RetentionCard /><DailyPlanPanel /><LearningSuggestionCard /><TodayPage embedded /></> : tab === "good-questions" ? <GoodQuestionsPage embedded /> : tab === "cram" ? <CramPage embedded /> : <ReviewPage embedded />}
    </div>
  </>;
}
