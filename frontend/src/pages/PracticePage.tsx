import { useSearchParams } from "react-router-dom";
import { useEffect, useState } from "react";
import { BookmarkCheck, CalendarCheck, RotateCcw, Zap } from "lucide-react";
import { PageHeader } from "../components/PageHeader";
import { PracticeEntryCards } from "../components/practice/PracticeEntryCards";
import { Skeleton } from "../components/Skeleton";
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
function RetentionCard({ onReview }: { onReview?: () => void }) {
  const [summary, setSummary] = useState<RetentionSummary | null>(null);
  const [loadFailed, setLoadFailed] = useState(false);
  const [open, setOpen] = useState(false);
  const [revision, setRevision] = useState(0);
  // R7：复测作答与计划共享状态，作答成功 / 关闭弹窗后统一失效计划缓存。
  const planCtx = useOptionalDailyPlan();
  const invalidatePlan = planCtx?.invalidate;

  useEffect(() => {
    const controller = new AbortController();
    setLoadFailed(false);
    void api.retentionSummary(undefined, controller.signal).then((data) => {
      if (!controller.signal.aborted) setSummary(data);
    }).catch(() => {
      if (!controller.signal.aborted) {
        setSummary(null);
        setLoadFailed(true);
      }
    });
    return () => controller.abort();
  }, [revision, invalidatePlan]);

  if (!summary || summary.due_today <= 0) {
    if (!onReview) return null;
    if (loadFailed) return (
      <div role="alert" className="flex flex-wrap items-center gap-3 py-4 text-sm text-negative">
        复测概览加载失败。<Button variant="secondary" onClick={() => setRevision((value) => value + 1)}>重试</Button>
      </div>
    );
    if (!summary) return <div role="status" aria-label="正在加载复测概览"><Skeleton rows={2} /></div>;
    return (
      <section aria-label="今日复测" className="py-6">
        <h2 className="text-base font-semibold text-text">今天没有到期的复测</h2>
        <p className="mb-3 mt-1 text-sm text-muted">到期的复测会出现在这里。现在可以先复习错题。</p>
        <Button variant="secondary" onClick={onReview}>去复习错题</Button>
      </section>
    );
  }
  const rate = summary.passed_rate_7d === null ? "近 7 天暂无判定" : `近 7 天通过率 ${summary.passed_rate_7d}%`;
  return (
    <section aria-label="今日复测" className="mb-4 border-b border-line">
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="flex w-full flex-wrap items-center justify-between gap-x-4 gap-y-2 px-2 py-3 text-left transition-colors hover:bg-surface"
      >
        <span className="flex min-w-0 items-center gap-3">
          <RotateCcw size={18} aria-hidden="true" className="shrink-0 text-accent" />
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
          <ol className="mt-4 divide-y divide-line border-y border-line">
            {items.map((item, index) => {
              const result = results[item.event_id];
              return (
                <li key={item.event_id} className="py-4">
                  <p className="break-words text-sm font-medium text-text">
                    <span className="num mr-2 text-muted">{index + 1}.</span>
                    <span className="whitespace-pre-wrap">{item.question}</span>
                  </p>
                  <p className="mt-1 text-xs text-muted">到期时间 {formatDue(item.due_at)}</p>
                  {result ? (
                    <div role="status" className="mt-3 rounded-row bg-surface p-3 text-sm">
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
            <p role="status" className="mt-4 text-sm text-positive">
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

const EXTRA_PRACTICE_TABS = [
  { value: "today", label: "今日任务", Icon: CalendarCheck },
  { value: "good-questions", label: "好题库", Icon: BookmarkCheck },
  { value: "cram", label: "考试救急", Icon: Zap },
] as const;

function PracticeNavigation({ tab, onSelect }: { tab: string; onSelect: (value: string) => void }) {
  return (
    <>
      <PageHeader
        title="练习"
        primaryAction={tab !== "quiz" && <Button onClick={() => onSelect("quiz")}>开始考试自测</Button>}
      />
      <div className="mb-4 flex flex-wrap items-center gap-y-1 border-b border-line">
        <div
          className="[&>[role=tablist]]:mb-0 [&>[role=tablist]]:gap-0 sm:[&>[role=tablist]]:flex
            [&_.entry-card]:flex-row [&_.entry-card]:items-center [&_.entry-card]:rounded-none [&_.entry-card]:!border-x-0 [&_.entry-card]:!border-t-0 [&_.entry-card]:!border-b-2 [&_.entry-card]:!border-transparent [&_.entry-card]:bg-transparent [&_.entry-card]:px-3 [&_.entry-card]:py-2
            [&_.entry-card:hover]:translate-y-0 [&_.entry-card:hover]:bg-surface [&_.entry-card[aria-selected=true]]:!border-accent [&_.entry-card[aria-selected=true]]:bg-active [&_.entry-card[aria-selected=true]]:shadow-none
            [&_.entry-card>span:first-child]:justify-start [&_.entry-card>span:first-child>span:first-child]:text-sm
            [&_.entry-card_span[aria-label]]:rounded-control [&_.entry-card_span[aria-label]]:bg-surface [&_.entry-card_span[aria-label]]:text-muted [&_.entry-card>span+span]:hidden"
        >
          <PracticeEntryCards tab={tab} onSelect={onSelect} />
        </div>
        <span aria-hidden="true" className="mx-1.5 hidden h-4 w-px bg-line sm:inline-block" />
        <div role="tablist" aria-label="扩展练习分区" className="flex flex-wrap items-center">
          {EXTRA_PRACTICE_TABS.map(({ value, label, Icon }) => {
            const active = tab === value;
            return (
              <button
                key={value}
                type="button"
                role="tab"
                aria-selected={active}
                aria-controls="practice-content"
                onClick={() => onSelect(value)}
                className={`inline-flex items-center gap-1.5 border-b-2 px-3 py-2 text-sm transition-colors ${
                  active
                    ? "border-accent bg-active font-medium text-text"
                    : "border-transparent text-muted hover:bg-surface hover:text-text"
                }`}
              >
                <Icon size={15} aria-hidden="true" className={active ? "text-accent" : "text-muted"} />
                <span>{label}</span>
              </button>
            );
          })}
        </div>
      </div>
    </>
  );
}

function R7PracticePage() {
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") ?? "review";
  const select = (value: string) => { const next = new URLSearchParams(params); next.set("tab", value); setParams(next); };
  return <DailyPlanProvider>
    <PlanModeSync tab={tab} />
    <PracticeNavigation tab={tab} onSelect={select} />
    <div id="practice-content" role="tabpanel" className="min-w-0">
      {tab === "quiz" ? <QuizPage embedded />
        : tab === "retest" ? <RetentionCard onReview={() => select("review")} />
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
    <PracticeNavigation tab={tab} onSelect={select} />
    <div id="practice-content" role="tabpanel" className="min-w-0">
      {tab === "quiz" ? <QuizPage embedded /> : tab === "retest" ? <><RetentionCard onReview={() => select("review")} /><DailyPlanPanel /></> : tab === "today" ? <><RetentionCard /><DailyPlanPanel /><LearningSuggestionCard /><TodayPage embedded /></> : tab === "good-questions" ? <GoodQuestionsPage embedded /> : tab === "cram" ? <CramPage embedded /> : <ReviewPage embedded />}
    </div>
  </>;
}
