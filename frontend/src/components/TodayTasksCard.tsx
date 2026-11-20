import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Trophy, ArrowRight } from "lucide-react";
import { api } from "../api/client";
import type { DailyPlan, TodaySummary } from "../api/types";
import { Button } from "./Button";
import { Skeleton } from "./Skeleton";
import { touchToday, readTodayXp, DAILY_XP_GOAL } from "../utils/streak";
import { useCartoonTheme } from "../hooks/useCartoonTheme";
import { useThemeCopy } from "../hooks/useTheme";
import { r7PlanEnabled } from "../utils/r7";
import { planPendingCount } from "../utils/dailyPlan";
import { FlameStreak, RocketIllustration, StarBurst } from "./illustrations";

/** 今日任务的闯关式卡片：连续天数 + 今日 XP 进度环 + 剩余任务 + 鼓励语。 */
export function TodayTasksCard() {
  if (r7PlanEnabled) return <R7TodayTasksCard />;
  return <LegacyTodayTasksCard />;
}

/* ------------------------------ R7：读取共享 normal plan 摘要 ------------------------------ */

function R7TodayTasksCard() {
  const cartoon = useCartoonTheme();
  const copy = useThemeCopy();
  const [plan, setPlan] = useState<DailyPlan | null>(null);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  const [progress, setProgress] = useState({ streak: 1, weekDays: 1 });
  const [xp, setXp] = useState(0);
  useEffect(() => {
    setProgress(touchToday());
    setXp(readTodayXp());
    let active = true;
    setError("");
    void api.learningPlan({ mode: "normal" }).then((data) => { if (active) setPlan(data); })
      .catch((cause: unknown) => { if (active) setError(cause instanceof Error ? cause.message : "请稍后重试"); });
    return () => { active = false; };
  }, [revision]);

  const pct = Math.min(100, Math.round((xp / DAILY_XP_GOAL) * 100));
  const pending = plan ? planPendingCount(plan) : 0;
  const completedMinutes = plan?.completed_minutes ?? 0;
  const remainingMinutes = plan?.remaining_minutes ?? null;
  const encouragement = plan
    ? pending === 0
      ? (completedMinutes > 0 ? copy.done : "今天没有到期任务，按自己的节奏学一点。")
      : `还剩 ${pending} 项任务 · 今日剩余 ${remainingMinutes ?? "—"} 分钟，冲一冲今天的 XP 目标！`
    : "加载今日任务中…";

  return (
    <section aria-labelledby="today-tasks-title" className="b-card mb-6 overflow-hidden">
      <div className="today-tasks-row flex flex-col gap-6 p-6 md:flex-row md:items-center md:gap-8">
        <div className="flex items-center gap-3">
          <span className="shrink-0" aria-hidden="true">
            <FlameStreak size={52} />
          </span>
          <div>
            <h2 id="today-tasks-title" className="text-lg font-semibold text-text">今日任务</h2>
            <p className="num mt-1 text-[13px] text-muted">连续学习 {progress.streak} 天 · 本周 {progress.weekDays} 天</p>
          </div>
        </div>

        <div className="flex items-center gap-4">
          <div className="relative h-20 w-20 shrink-0" role="img" aria-label={`今日 XP ${xp} / ${DAILY_XP_GOAL}`}>
            <svg viewBox="0 0 40 40" width="80" height="80" className="-rotate-90">
              <circle cx="20" cy="20" r="16" fill="none" stroke="var(--ring-track)" strokeWidth="4.5" />
              <circle
                cx="20" cy="20" r="16" fill="none" stroke="var(--accent)" strokeWidth="4.5" strokeLinecap="round"
                pathLength="100" strokeDasharray={`${pct} 100`} className="animate-ring-fill"
              />
            </svg>
            <span className="absolute inset-0 flex flex-col items-center justify-center">
              <span className="num text-[15px] font-semibold leading-none text-text">{xp}</span>
              <span className="mt-1 text-[13px] leading-none text-muted">/{DAILY_XP_GOAL} XP</span>
            </span>
          </div>
          <div className="min-w-0">
            <p className="flex flex-wrap items-center gap-2 text-sm text-muted">
              今日 XP 进度
              {cartoon && (
                <span className="cartoon-medal cartoon-pop inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[13px] font-bold leading-none">
                  <StarBurst size={13} color="var(--xp-ink)" outlined={false} />
                  +{xp} XP
                </span>
              )}
            </p>
            <p className="mt-1 break-words text-[15px] font-medium text-text">{encouragement}</p>
          </div>
        </div>

        <div className="flex items-center gap-4 md:ml-auto">
          <div className="min-w-0">
            <p className="flex items-center gap-1.5 text-sm text-muted"><Trophy size={16} aria-hidden="true" />剩余任务</p>
            <p className="num mt-1 text-[26px] font-semibold leading-none text-text">{plan ? pending : "—"}</p>
            {plan && typeof plan.completed_minutes === "number" && (
              <p className="num mt-1 text-[13px] text-muted">已完成 {completedMinutes} 分钟</p>
            )}
          </div>
          {plan && pending > 0 && (
            <Link to="/practice?tab=today" className="button-primary inline-flex min-h-11 items-center gap-1.5 rounded-control px-5 py-2 text-sm font-medium">
              开始闯关 <ArrowRight size={16} aria-hidden="true" />
            </Link>
          )}
          <span className="hidden shrink-0 xl:block" aria-hidden="true">
            <RocketIllustration size={92} className={cartoon ? "cartoon-float" : undefined} />
          </span>
        </div>
      </div>

      {error ? (
        <div role="alert" className="flex flex-wrap items-center gap-3 border-t border-line px-6 py-4">
          <p className="text-sm text-negative">今日任务加载失败，{error}</p>
          <Button variant="secondary" onClick={() => setRevision((value) => value + 1)}>重试</Button>
        </div>
      ) : !plan ? (
        <div role="status" aria-label="正在加载今日任务" className="border-t border-line px-6 py-4">
          <Skeleton rows={1} />
        </div>
      ) : null}
    </section>
  );
}

/* ------------------------------ 旧实现（开关关闭时完全沿用） ------------------------------ */

function LegacyTodayTasksCard() {
  const cartoon = useCartoonTheme();
  const copy = useThemeCopy();
  const [data, setData] = useState<TodaySummary | null>(null);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  const [progress, setProgress] = useState({ streak: 1, weekDays: 1 });
  const [xp, setXp] = useState(0);
  useEffect(() => {
    setProgress(touchToday());
    setXp(readTodayXp());
    let active = true;
    setError("");
    void api.today().then((summary) => { if (active) setData(summary); })
      .catch((cause: unknown) => { if (active) setError(cause instanceof Error ? cause.message : "请稍后重试"); });
    return () => { active = false; };
  }, [revision]);

  const pct = Math.min(100, Math.round((xp / DAILY_XP_GOAL) * 100));
  const remaining = data ? data.total : 0;
  const encouragement = data
    ? data.total === 0
      ? (data.completed ? copy.done : "今天没有到期任务，按自己的节奏学一点。")
      : `还剩 ${data.total} 项小任务，冲一冲今天的 XP 目标！`
    : "加载今日任务中…";

  return (
    <section aria-labelledby="today-tasks-title" className="b-card mb-6 overflow-hidden">
      <div className="today-tasks-row flex flex-col gap-6 p-6 md:flex-row md:items-center md:gap-8">
        <div className="flex items-center gap-3">
          <span className="shrink-0" aria-hidden="true">
            <FlameStreak size={52} />
          </span>
          <div>
            <h2 id="today-tasks-title" className="text-lg font-semibold text-text">今日任务</h2>
            <p className="num mt-1 text-[13px] text-muted">连续学习 {progress.streak} 天 · 本周 {progress.weekDays} 天</p>
          </div>
        </div>

        <div className="flex items-center gap-4">
          <div className="relative h-20 w-20 shrink-0" role="img" aria-label={`今日 XP ${xp} / ${DAILY_XP_GOAL}`}>
            <svg viewBox="0 0 40 40" width="80" height="80" className="-rotate-90">
              <circle cx="20" cy="20" r="16" fill="none" stroke="var(--ring-track)" strokeWidth="4.5" />
              <circle
                cx="20" cy="20" r="16" fill="none" stroke="var(--accent)" strokeWidth="4.5" strokeLinecap="round"
                pathLength="100" strokeDasharray={`${pct} 100`} className="animate-ring-fill"
              />
            </svg>
            <span className="absolute inset-0 flex flex-col items-center justify-center">
              <span className="num text-[15px] font-semibold leading-none text-text">{xp}</span>
              <span className="mt-1 text-[13px] leading-none text-muted">/{DAILY_XP_GOAL} XP</span>
            </span>
          </div>
          <div className="min-w-0">
            <p className="flex flex-wrap items-center gap-2 text-sm text-muted">
              今日 XP 进度
              {cartoon && (
                <span className="cartoon-medal cartoon-pop inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[13px] font-bold leading-none">
                  <StarBurst size={13} color="var(--xp-ink)" outlined={false} />
                  +{xp} XP
                </span>
              )}
            </p>
            <p className="mt-1 break-words text-[15px] font-medium text-text">{encouragement}</p>
          </div>
        </div>

        <div className="flex items-center gap-4 md:ml-auto">
          <div className="min-w-0">
            <p className="flex items-center gap-1.5 text-sm text-muted"><Trophy size={16} aria-hidden="true" />剩余任务</p>
            <p className="num mt-1 text-[26px] font-semibold leading-none text-text">{remaining}</p>
          </div>
          {data && data.total > 0 && (
            <Link to="/today" className="button-primary inline-flex min-h-11 items-center gap-1.5 rounded-control px-5 py-2 text-sm font-medium">
              开始闯关 <ArrowRight size={16} aria-hidden="true" />
            </Link>
          )}
          <span className="hidden shrink-0 xl:block" aria-hidden="true">
            <RocketIllustration size={92} className={cartoon ? "cartoon-float" : undefined} />
          </span>
        </div>
      </div>

      {error ? (
        <div role="alert" className="flex flex-wrap items-center gap-3 border-t border-line px-6 py-4">
          <p className="text-sm text-negative">今日任务加载失败，{error}</p>
          <Button variant="secondary" onClick={() => setRevision((value) => value + 1)}>重试</Button>
        </div>
      ) : !data ? (
        <div role="status" aria-label="正在加载今日任务" className="border-t border-line px-6 py-4">
          <Skeleton rows={1} />
        </div>
      ) : null}
    </section>
  );
}
