import { ChevronRight } from "lucide-react";
import type { Stats, WordbookStats } from "../../api/types";
import { QuoteStrip } from "../QuoteStrip";
import { WeekGoalCard } from "../WeekGoalCard";

/** 纯排版四栏指标条 + 极简周目标折叠行，去掉彩色糖果图标框。 */
export function HomeOverview({ stats, statsChecked, knowledgeCount, wordbookStats }: {
  stats: Stats | null; statsChecked: boolean; knowledgeCount: number | null; wordbookStats: WordbookStats | null;
}) {
  const kpValue = typeof stats?.knowledge_points === "number" && Number.isFinite(stats.knowledge_points)
    ? stats.knowledge_points
    : knowledgeCount;
  const tiles = [
    { label: "学习资料", value: stats?.documents, unit: "份" },
    { label: "知识点", value: kpValue, unit: "个" },
    { label: "今日待复习", value: stats?.review_due, unit: "题" },
    { label: "生词本", value: wordbookStats?.total, unit: "词" },
  ];

  return (
    <section aria-label="学习统计" aria-busy={!statsChecked} className="mb-7 space-y-2.5">
      <div className="grid grid-cols-2 divide-y divide-line rounded-panel border border-line bg-ground md:grid-cols-4 md:divide-x md:divide-y-0">
        {tiles.map(({ label, value, unit }) => (
          <div key={label} className="px-5 py-3.5">
            <p className="text-xs text-muted">{label}</p>
            <p className="num mt-1 text-xl font-medium tracking-tight text-text">
              {typeof value === "number" ? value : "—"}
              <span className="ml-1 text-xs font-normal text-muted">{unit}</span>
            </p>
          </div>
        ))}
      </div>
      <details className="group rounded-row border border-line bg-ground/70">
        <summary className="flex min-h-10 cursor-pointer list-none items-center gap-2 px-4 py-1.5 text-xs text-muted hover:text-text">
          <ChevronRight size={14} aria-hidden="true" className="shrink-0 transition-transform duration-150 group-open:rotate-90" />
          <span className="truncate">本周目标与每日名言</span>
        </summary>
        <div className="space-y-3 border-t border-line p-4">
          <QuoteStrip />
          <WeekGoalCard />
        </div>
      </details>
    </section>
  );
}
