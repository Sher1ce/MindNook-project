import { useState } from "react";
import { Link } from "react-router-dom";
import { ChevronDown, ChevronRight } from "lucide-react";
import type { KnowledgePoint } from "../../api/types";
import { bucketPoints, UNTOUCHED_PAGE, untouchedPage } from "../../utils/masteryView";

const STAGE_COLORS: Record<string, string> = {
  见过: "color-mix(in srgb, var(--accent) 20%, var(--ground))",
  能跟做: "color-mix(in srgb, var(--accent) 40%, var(--ground))",
  能独立做: "color-mix(in srgb, var(--accent) 62%, var(--ground))",
  熟练稳定: "var(--accent)",
  能讲明白: "var(--accent)",
};

function pointUrl(point: KnowledgePoint): string {
  return `/knowledge?kp=${encodeURIComponent(point.id)}`;
}

/**
 * 点阵：只画「近期有变化」的知识点；没接触过折叠成一行，展开后最多渲染 60 个并标注。
 * 旧版把所有 0 档知识点铺成一片方格，这里不再重复那种无区分度可视化。
 */
export function MasteryDots({ points }: { points: KnowledgePoint[] }) {
  const [showUntouched, setShowUntouched] = useState(false);
  const [showOthers, setShowOthers] = useState(false);
  const [shown, setShown] = useState(UNTOUCHED_PAGE);
  const { changed, untouched, others } = bucketPoints(points);

  if (!changed.length && !others.length && !untouched.length) {
    return <p className="text-[13px] text-muted">这门学科还没有知识点。</p>;
  }

  const page = untouchedPage(untouched, shown);

  return (
    <div className="min-w-0 space-y-2 text-[13px]">
      {changed.length > 0 ? (
        <>
          <p className="text-muted">
            近 14 天有变化 <span className="num text-text">{changed.length}</span> 个
          </p>
          {/* §24：点阵只画「近 14 天有变化」的点；其他已学只作摘要/独立折叠区，绝不混进这个列表 */}
          <ul className="flex flex-wrap gap-1.5" aria-label="近期有变化的知识点">
            {changed.map((point) => (
              <li key={point.id}>
                <Link
                  to={pointUrl(point)}
                  title={`${point.name} · ${point.understanding_status ?? "没接触过"}${point.wrong_count ? ` · 错题 ${point.wrong_count} 次` : ""}`}
                  className="inline-flex min-h-9 max-w-[16rem] items-center gap-1.5 truncate rounded-control border border-line px-2 text-[13px] hover:border-control"
                >
                  <span aria-hidden="true" className="h-2 w-2 shrink-0 rounded-full"
                    style={{ background: STAGE_COLORS[point.understanding_status ?? "见过"] ?? "var(--active)" }} />
                  <span className="truncate">{point.name}</span>
                </Link>
              </li>
            ))}
          </ul>
        </>
      ) : (
        <p className="text-muted">近 14 天还没有作答变化：先从下面的弱项或「下一步学这 5 个」开始。</p>
      )}

      {others.length > 0 && (
        <div className="min-w-0 border-t border-line pt-2">
          <button
            type="button"
            aria-expanded={showOthers}
            onClick={() => setShowOthers((value) => !value)}
            className="inline-flex min-h-9 items-center gap-1 text-[13px] text-muted hover:text-text"
          >
            {showOthers ? <ChevronDown size={14} aria-hidden="true" /> : <ChevronRight size={14} aria-hidden="true" />}
            其他已学 {others.length} 个（近 14 天无作答变化）
          </button>
          {showOthers && (
            <ul className="mt-1 flex flex-wrap gap-1.5" aria-label="其他已学（近 14 天无变化）的知识点">
              {others.map((point) => (
                <li key={point.id}>
                  <Link to={pointUrl(point)} title={point.name}
                    className="inline-flex min-h-9 max-w-[16rem] items-center gap-1.5 truncate rounded-control bg-surface px-2 text-[13px] text-muted hover:text-text">
                    <span aria-hidden="true" className="h-2 w-2 shrink-0 rounded-full bg-line" />
                    <span className="truncate">{point.name}</span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      {untouched.length > 0 && (
        <div className="min-w-0 border-t border-line pt-2">
          <button
            type="button"
            aria-expanded={showUntouched}
            onClick={() => setShowUntouched((value) => !value)}
            className="inline-flex min-h-9 items-center gap-1 text-[13px] text-accent hover:underline"
          >
            {showUntouched ? <ChevronDown size={14} aria-hidden="true" /> : <ChevronRight size={14} aria-hidden="true" />}
            {untouched.length} 个未接触
          </button>
          {showUntouched && (
            <>
              <ul className="mt-1 flex flex-wrap gap-1.5" aria-label="未接触的知识点">
                {page.page.map((point) => (
                  <li key={point.id}>
                    <Link to={pointUrl(point)} title={point.name}
                      className="inline-flex min-h-9 max-w-[16rem] items-center truncate rounded-control bg-surface px-2 text-[13px] text-muted hover:text-text">
                      <span className="truncate">{point.name}</span>
                    </Link>
                  </li>
                ))}
              </ul>
              {page.remaining > 0 && (
                <div className="mt-1 flex flex-wrap items-center gap-2">
                  <span className="num text-[13px] text-muted">仅展示前 {page.shownCount} 个（还有 {page.remaining} 个）</span>
                  <button type="button" onClick={() => setShown((value) => value + UNTOUCHED_PAGE)}
                    className="inline-flex min-h-9 items-center rounded-control border border-line px-3 text-[13px] text-accent hover:border-control">
                    再看 {Math.min(UNTOUCHED_PAGE, page.remaining)} 个
                  </button>
                </div>
              )}
            </>
          )}
        </div>
      )}
    </div>
  );
}
