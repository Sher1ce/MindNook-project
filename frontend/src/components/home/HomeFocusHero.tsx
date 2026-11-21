import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowRight } from "lucide-react";
import { api } from "../../api/client";
import type { Course, DailyPlan } from "../../api/types";
import { planPendingCount } from "../../utils/dailyPlan";
import { DAILY_XP_GOAL, readTodayXp, touchToday } from "../../utils/streak";
import { courseHeroItem, planHeroItem } from "./ContinueLearningStrip";
import { Skeleton } from "../Skeleton";

/**
 * 首页聚焦区：极简编辑排版，去花哨徽标与嵌套卡片。
 * 左侧：清晰主标题 + 单一主 CTA；右侧：克制的基线进度与待办摘要。
 */
export function HomeFocusHero({ courses }: { courses: Course[] }) {
  const [plan, setPlan] = useState<DailyPlan | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const [revision, setRevision] = useState(0);
  const [progress, setProgress] = useState({ streak: 1, weekDays: 1 });
  const [xp, setXp] = useState(0);

  useEffect(() => {
    setProgress(touchToday());
    setXp(readTodayXp());
    let live = true;
    setLoading(true);
    setError(false);
    void api.learningPlan({ mode: "normal" })
      .then((data) => { if (live) setPlan(data); })
      .catch(() => { if (live) { setPlan(null); setError(true); } })
      .finally(() => { if (live) setLoading(false); });
    return () => { live = false; };
  }, [revision]);

  const pending = plan ? planPendingCount(plan) : 0;
  const pct = Math.min(100, Math.round((xp / DAILY_XP_GOAL) * 100));
  const course = courseHeroItem(courses);
  const task = planHeroItem(plan);
  const hero = course
    ? { eyebrow: "继续学习", title: course.title, meta: course.meta, href: course.href, label: course.action === "继续" ? "继续学习" : "查看课程" }
    : task
      ? { eyebrow: "今日任务", title: task.title, meta: task.meta, href: task.href, label: "开始闯关" }
      : { eyebrow: "开始第一讲", title: "选一门课，从第一讲开始", meta: "还没有进行中的课程。", href: "/courses", label: "去看课程" };
  const showTaskLink = Boolean(course && pending > 0);

  return (
    <section aria-labelledby="home-focus-title" className="mb-5">
      <div className="b-card rounded-panel bg-ground px-6 py-6 md:px-8 md:py-7">
        {loading && !course ? (
          <div role="status" aria-label="正在加载今日任务"><Skeleton rows={2} /></div>
        ) : (
          <div className="flex flex-col justify-between gap-6 md:flex-row md:items-end">
            <div className="min-w-0 max-w-xl">
              <p className="text-xs font-medium tracking-wide text-muted">{hero.eyebrow}</p>
              <h2 id="home-focus-title" title={hero.title} className="mt-2 line-clamp-2 break-words text-2xl font-normal leading-snug text-text md:text-[32px]">
                {hero.title}
              </h2>
              {hero.meta && <p className="mt-2 text-sm text-muted">{hero.meta}</p>}
              <div className="mt-5 flex flex-wrap items-center gap-x-5 gap-y-2">
                <Link to={hero.href} className="button-primary inline-flex min-h-10 items-center gap-2 rounded-control px-5 text-sm font-medium">
                  {hero.label}<ArrowRight size={15} aria-hidden="true" />
                </Link>
                {showTaskLink && (
                  <Link to="/practice?tab=today" className="inline-flex min-h-10 items-center text-sm text-muted underline-offset-4 hover:text-text hover:underline">
                    今日还有 {pending} 项任务
                  </Link>
                )}
              </div>
              {error && (
                <p role="alert" className="mt-3 text-[13px] text-negative">
                  今日任务加载失败，<button type="button" className="underline" onClick={() => setRevision((n) => n + 1)}>重试</button>
                </p>
              )}
            </div>

            <div aria-label="今日学习状态" className="w-full shrink-0 border-t border-line pt-4 md:w-64 md:border-l md:border-t-0 md:pl-6 md:pt-0">
              <div className="flex items-baseline justify-between text-xs text-muted">
                <span>今日经验</span>
                <span className="num text-sm font-medium text-text">{xp} / {DAILY_XP_GOAL} XP</span>
              </div>
              <div aria-hidden="true" className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-surface">
                <div
                  className="h-full w-full origin-left rounded-full bg-accent transition-transform duration-200"
                  style={{ transform: `scaleX(${pct / 100})`, transitionTimingFunction: "var(--ease-out)" }}
                />
              </div>
              <div className="num mt-3 flex items-center justify-between text-xs text-muted">
                <span>连续 {progress.streak} 天 · 本周 {progress.weekDays} 天</span>
                <span>待办 {plan ? pending : "—"}</span>
              </div>
            </div>
          </div>
        )}
      </div>
    </section>
  );
}
