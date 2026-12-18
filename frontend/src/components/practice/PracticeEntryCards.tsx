import { useEffect, useState } from "react";
import { BookmarkCheck, CalendarCheck, ClipboardCheck, Zap } from "lucide-react";
import { api } from "../../api/client";

export function PracticeEntryCards({ tab, onSelect }: { tab: string; onSelect: (value: string) => void }) {
  const [review, setReview] = useState<number | null>(null);
  const [retest, setRetest] = useState<number | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    void api.reviewStats().then((s) => { if (!controller.signal.aborted) setReview(s.due_today); }).catch(() => {});
    void api.retentionSummary(undefined, controller.signal).then((s) => { if (!controller.signal.aborted) setRetest(s.due_today); }).catch(() => {});
    return () => controller.abort();
  }, [tab]);

  const entries = [
    { value: "quiz", active: tab === "quiz", label: "考试自测", hint: "按范围和题型出卷", Icon: ClipboardCheck },
    { value: "cram", active: tab === "cram", label: "考前救急", hint: "优先复习考前重点", Icon: Zap },
    { value: "review", active: tab === "review" || tab === "good-questions", label: "错题与好题", hint: "订正错题，回看好题", Icon: BookmarkCheck, count: review },
    { value: "retest", active: tab === "retest" || tab === "today", label: "复习计划", hint: "查看到期复测和今日任务", Icon: CalendarCheck, count: retest },
  ];

  return (
    <nav aria-label="巩固自测分区" className="mb-4 grid grid-cols-2 gap-2 xl:grid-cols-4">
      {entries.map(({ value, active, label, hint, Icon, count }) => (
        <button
          key={value}
          type="button"
          aria-current={active ? "true" : undefined}
          onClick={() => onSelect(value)}
          className={`flex min-w-0 flex-col items-start gap-1 rounded-panel border p-3.5 text-left transition-colors ${
            active
              ? "border-accent bg-accent-soft/65"
              : "border-line bg-ground hover:border-composer-border hover:bg-surface/60"
          }`}
        >
          <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <Icon size={16} aria-hidden="true" className={active ? "text-accent" : "text-muted"} />
            <span className={`text-sm font-semibold ${active ? "text-accent" : "text-text"}`}>{label}</span>
            {count != null && count > 0 && (
              <span
                className={`num tabular-nums rounded-control px-1.5 py-0.5 text-[11px] font-semibold leading-none ${
                  value === "review"
                    ? "bg-cinnabar-soft text-cinnabar"
                    : "bg-amber-soft text-amber"
                }`}
              >
                {count}<span className="sr-only"> 项待办</span>
              </span>
            )}
          </span>
          <span className="text-[12px] text-muted">{hint}</span>
        </button>
      ))}
    </nav>
  );
}
