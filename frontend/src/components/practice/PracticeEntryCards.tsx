import { useEffect, useState } from "react";
import { AlertCircle, ClipboardCheck, RotateCcw, type LucideIcon } from "lucide-react";
import { api } from "../../api/client";

type Entry = { value: "review" | "quiz" | "retest"; label: string; hint: string; icon: LucideIcon; count: number | null; idle: string };

/**
 * 练习页三入口卡：错题 / 自测 / 复测。选中态高亮并切换下方练习区（沿用 tab 查询参数）。
 * 待办数量来自已有接口（/review/stats、/retention/summary），拿不到时只是不显示徽标。
 */
export function PracticeEntryCards({ tab, onSelect }: { tab: string; onSelect: (value: string) => void }) {
  const [review, setReview] = useState<number | null>(null);
  const [retest, setRetest] = useState<number | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    void api.reviewStats().then((s) => { if (!controller.signal.aborted) setReview(s.due_today); }).catch(() => {});
    void api.retentionSummary(undefined, controller.signal).then((s) => { if (!controller.signal.aborted) setRetest(s.due_today); }).catch(() => {});
    return () => controller.abort();
  }, []);
  const entries: Entry[] = [
    { value: "review", label: "错题", hint: "把做错的题订正、再做一遍", icon: AlertCircle, count: review, idle: "暂无待复习" },
    { value: "quiz", label: "考试自测", hint: "围绕知识点出几道题，检查掌握", icon: ClipboardCheck, count: null, idle: "随时开始" },
    { value: "retest", label: "复测", hint: "隔几天回访，确认还记得", icon: RotateCcw, count: retest, idle: "暂无到期" },
  ];
  return (
    <div role="tablist" aria-label="练习分区" className="mb-6 grid grid-cols-3 gap-2 sm:gap-4">
      {entries.map(({ value, label, hint, icon: Icon, count, idle }) => (
        <button
          key={value} type="button" role="tab" aria-selected={tab === value} aria-controls="practice-content"
          onClick={() => onSelect(value)}
          className="entry-card b-card card-interactive flex min-w-0 flex-col items-start gap-1 p-3 text-left sm:gap-2 sm:p-5"
        >
          <span className="flex w-full min-w-0 items-center justify-between gap-2">
            <span className="flex min-w-0 items-center gap-2 text-[15px] font-semibold text-text sm:text-lg">
              <Icon size={18} aria-hidden="true" className="hidden shrink-0 text-accent sm:block" /><span className="truncate">{label}</span>
            </span>
            {count !== null && count > 0 && (
              <span aria-label={`${count} 项待办`} className="num inline-flex min-w-6 shrink-0 items-center justify-center rounded-full bg-accent px-1.5 text-[13px] font-semibold leading-6 text-accent-ink">{count}</span>
            )}
          </span>
          <span className="hidden text-[13px] leading-5 text-muted sm:block">{hint}</span>
          <span className="text-[13px] text-muted">{count !== null && count > 0 ? `${count} 项待办` : idle}</span>
        </button>
      ))}
    </div>
  );
}
