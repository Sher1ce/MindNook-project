import clsx from "clsx";
import { useEffect, useState } from "react";
import { useCartoonTheme } from "../hooks/useCartoonTheme";
import { readWeekActivity, WEEK_GOAL, type WeekActivity } from "../utils/streak";
import { StarBurst } from "./illustrations";

/** 卡通皮肤的「本周目标」小卡：7 天打卡圆点 + 达标星。无打卡数据时显示占位。 */
export function WeekGoalCard() {
  const cartoon = useCartoonTheme();
  const [week, setWeek] = useState<WeekActivity>(() => readWeekActivity());
  // TodayTasksCard 在 effect 里写入今天的打卡记录；挂载后补读一次，保证首个圆点立即点亮。
  useEffect(() => {
    const timer = window.setTimeout(() => setWeek(readWeekActivity()), 0);
    return () => window.clearTimeout(timer);
  }, []);
  if (!cartoon) return null;
  const remaining = Math.max(0, WEEK_GOAL - week.checked);
  return (
    <section aria-labelledby="week-goal-title" className="b-card mb-6 px-6 py-5">
      <div className="flex flex-wrap items-center gap-x-8 gap-y-5">
        <div className="min-w-0">
          <h2 id="week-goal-title" className="text-base font-semibold text-text">本周目标</h2>
          <p className="num mt-1 text-[13px] text-muted">已打卡 {week.checked} / 7 天 · 目标 {WEEK_GOAL} 天</p>
        </div>

        <ol className="flex items-start gap-1.5 sm:gap-2" aria-label="本周打卡">
          {week.days.map((day) => (
            <li key={day.iso} className="flex flex-col items-center gap-1">
              <span
                className={clsx(
                  "num flex h-8 w-8 items-center justify-center rounded-full text-[13px] font-semibold",
                  day.active ? "bg-accent text-accent-ink" : "bg-surface text-muted",
                  day.isToday && "border-2 border-accent",
                )}
                aria-label={`周${day.label}${day.active ? "已打卡" : "未打卡"}${day.isToday ? "，今天" : ""}`}
              >
                {day.label}
              </span>
              {day.isToday ? <span className="text-[13px] font-medium text-accent">今天</span> : <span className="h-4" aria-hidden="true" />}
            </li>
          ))}
        </ol>

        <div className="ml-auto flex items-center gap-2.5">
          <StarBurst
            size={38}
            className={week.reached ? "cartoon-twinkle" : "opacity-40"}
            color={week.reached ? "var(--star)" : "var(--control-border)"}
            outlined={week.reached}
          />
          <p className="text-[13px] font-medium text-text">
            {week.reached ? "本周达标，太棒了！" : week.hasData ? `再打卡 ${remaining} 天达标` : "从今天开始打卡吧"}
          </p>
        </div>
      </div>
    </section>
  );
}
