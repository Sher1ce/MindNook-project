import { ChevronRight } from "lucide-react";
import type { ReactNode } from "react";
import clsx from "clsx";
import type { MasterySubjectRow } from "../../api/types";
import { stackBuckets, stackWidths } from "../../utils/masteryView";

/** 四段堆叠条的颜色：全部由皮肤 token 派生（未接触=浅底，熟练=accent）。 */
const SEGMENT_COLORS: Record<string, string> = {
  untouched: "var(--active)",
  basic: "color-mix(in srgb, var(--accent) 28%, var(--ground))",
  mastered: "color-mix(in srgb, var(--accent) 58%, var(--ground))",
  skilled: "var(--accent)",
};

/**
 * 学科级堆叠条（替代满屏 0 的点阵）：一行一个学科，四段比例 + 数字，点击展开该学科。
 * 数字用 tabular-nums 右对齐；0 总数时给「还没有知识点」而不是 NaN。
 */
export function MasteryStackedRows({
  rows, expanded, onToggle, emptyHint, expandedContent, rowAction,
}: {
  rows: MasterySubjectRow[];
  expanded: string[];
  onToggle: (key: string) => void;
  emptyHint?: (row: MasterySubjectRow) => string;
  /** 展开后渲染的内容（点阵）；不传则只有折叠箭头。 */
  expandedContent?: (row: MasterySubjectRow) => ReactNode;
  rowAction?: (row: MasterySubjectRow) => ReactNode;
}) {
  return (
    <ul className="min-w-0 space-y-1">
      {rows.map((row) => {
        const key = row.subject_id ?? "none";
        const open = expanded.includes(key);
        const buckets = stackBuckets(row);
        const widths = stackWidths(buckets, row.total);
        return (
          <li key={key} className="min-w-0 rounded-row border border-line bg-ground">
            <div className="flex flex-wrap items-center">
            <button
              type="button"
              aria-expanded={open}
              aria-label={`${open ? "收起" : "展开"}「${row.subject_name}」的掌握分布`}
              onClick={() => onToggle(key)}
              className="flex min-h-[52px] min-w-0 flex-1 basis-48 items-center gap-2 px-3 py-2 text-left hover:bg-surface"
            >
              <ChevronRight size={14} aria-hidden="true"
                className={clsx("shrink-0 text-muted transition-transform duration-150", open && "rotate-90")} />
              <span className="min-w-0 flex-1">
                <span className="flex min-w-0 flex-wrap items-baseline gap-x-2">
                  <span className="min-w-0 truncate text-sm font-medium text-text" title={row.subject_name}>{row.subject_name}</span>
                  <span className="num text-[13px] text-muted">{row.total} 个</span>
                  <span className="num text-[13px] text-muted">已掌握 {row.mastered}</span>
                  {row.changed_recently > 0 && <span className="num text-[13px] text-accent">近 14 天变化 {row.changed_recently}</span>}
                </span>
                <span className="mt-1.5 flex h-2.5 w-full overflow-hidden rounded-control bg-surface" aria-hidden="true">
                  {row.total > 0
                    ? buckets.map((bucket, index) => (
                      <span key={bucket.key} style={{ width: `${widths[index]}%`, background: SEGMENT_COLORS[bucket.key] }} />
                    ))
                    : <span className="w-full" style={{ background: SEGMENT_COLORS.untouched }} />}
                </span>
                <span className="num mt-1 flex min-w-0 flex-wrap gap-x-3 text-[13px] text-muted">
                  {buckets.map((bucket) => (
                    <span key={bucket.key}>
                      {bucket.label} {bucket.count}
                      {row.total > 0 ? `（${bucket.ratio}%）` : ""}
                    </span>
                  ))}
                </span>
                {row.total === 0 && emptyHint && <span className="mt-1 block text-[13px] text-muted">{emptyHint(row)}</span>}
              </span>
            </button>
            {rowAction?.(row)}
            </div>
            {open && expandedContent && (
              <div className="min-w-0 border-t border-line px-3 pb-3 pt-2">{expandedContent(row)}</div>
            )}
          </li>
        );
      })}
    </ul>
  );
}
