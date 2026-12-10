import { useState } from "react";
import { Link } from "react-router-dom";
import { ChevronDown, ChevronRight } from "lucide-react";
import type { QuickReviewItem as Item } from "../../../api/client";
import { Button } from "../../Button";
import { MathText } from "../../MathText";

interface LoopFocusListProps {
  items: Item[];
  busy: boolean;
  startingId: string | null;
  onStart: (item: Item) => void;
}

export function LoopFocusList({ items, busy, startingId, onStart }: LoopFocusListProps) {
  const [othersExpanded, setOthersExpanded] = useState(false);
  const [hero, ...rest] = items;
  if (!hero) return null;

  return (
    <div className="mt-2.5 space-y-2">
      {/* L1 主角续做卡：今天优先处理的一步 */}
      <div className="flex min-w-0 flex-wrap items-center justify-between gap-x-3 gap-y-2 rounded-row border border-line bg-surface/55 px-3 py-2.5">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-1.5 text-[12px] text-muted">
            <span className="rounded-control bg-active px-1.5 py-0.5 font-medium text-text">优先复习</span>
            <span>{hero.reason}</span>
            {hero.knowledge_point_name && hero.knowledge_point_name !== hero.title && (
              <span className="truncate">· {hero.knowledge_point_name}</span>
            )}
            {(hero.independent_count ?? 0) > 0 && (
              <span className="tabular-nums">· 已独立做对 {hero.independent_count} 次</span>
            )}
          </div>
          <p className="mt-1 line-clamp-2 break-words text-sm font-medium text-text" title={hero.title}>
            <MathText content={hero.title} />
          </p>
        </div>

        {hero.available ? (
          <Button
            variant="primary"
            className="mn-press !h-9 shrink-0 !px-3.5 text-[13px]"
            busy={startingId === hero.id}
            disabled={busy}
            onClick={() => onStart(hero)}
          >
            1 分钟快测
          </Button>
        ) : (
          <Link to="/memories" className="mn-press shrink-0 text-[13px] font-medium text-accent underline underline-offset-2">
            暂无题目，查看薄弱点
          </Link>
        )}
      </div>

      {rest.length > 0 && (
        <div>
          <button
            type="button"
            aria-expanded={othersExpanded}
            onClick={() => setOthersExpanded((v) => !v)}
            className="inline-flex min-h-7 items-center gap-1 text-[13px] text-muted hover:text-text sm:hidden"
          >
            {othersExpanded ? <ChevronDown size={13} aria-hidden="true" /> : <ChevronRight size={13} aria-hidden="true" />}
            <span>另外 {rest.length} 项待复习</span>
          </button>

          <ul className={`divide-y divide-rule ${othersExpanded ? "mt-1.5 block" : "hidden sm:block"}`}>
            {rest.map((item) => (
              <li key={item.id} className="flex min-w-0 flex-wrap items-center justify-between gap-x-3 gap-y-1 py-1.5 last:pb-0 text-sm">
                <div className="min-w-0 flex-1">
                  <p className="truncate font-medium text-text" title={item.title}><MathText content={item.title} /></p>
                  <p className="truncate text-[13px] text-muted">
                    <span>{item.reason}</span>
                    {item.knowledge_point_name && item.knowledge_point_name !== item.title && (
                      <span> · {item.knowledge_point_name}</span>
                    )}
                    {(item.independent_count ?? 0) > 0 && (
                      <span className="tabular-nums"> · 已独立做对 {item.independent_count} 次</span>
                    )}
                  </p>
                </div>
                {item.available ? (
                  <Button
                    variant="secondary"
                    className="mn-press !h-8 shrink-0 !px-3 text-[13px]"
                    busy={startingId === item.id}
                    disabled={busy}
                    onClick={() => onStart(item)}
                  >
                    1 分钟快测
                  </Button>
                ) : (
                  <Link to="/memories" className="mn-press shrink-0 text-[13px] font-medium text-accent underline underline-offset-2">
                    暂无题目，查看薄弱点
                  </Link>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
