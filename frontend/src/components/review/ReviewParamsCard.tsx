import type { ReviewSubject } from "../../api/types";
import { Button } from "../Button";
import { ProgressBar } from "../ProgressBar";

/**
 * 错题本左上角「练习参数」卡片：
 * 学科筛选、每日配额、上一题/下一题循环切换、进度条与批量操作。
 */
export function ReviewParamsCard({
  subjects,
  selectedSubjectId,
  onSubjectChange,
  quota,
  onQuotaChange,
  currentIndex,
  itemCount,
  onPrev,
  onNext,
  reviewed,
  mastered,
  progress,
  batchRemaining,
  busy,
  loading,
  hideControls = false,
  onBatchFive,
  onDefer,
}: {
  subjects: ReviewSubject[];
  selectedSubjectId?: string;
  onSubjectChange: (subjectId: string) => void;
  quota: number;
  onQuotaChange: (quota: number) => void;
  currentIndex: number;
  itemCount: number;
  onPrev: () => void;
  onNext: () => void;
  reviewed: number;
  mastered: number;
  progress: number;
  batchRemaining: number | null;
  busy: boolean;
  loading: boolean;
  hideControls?: boolean;
  onBatchFive: () => void;
  onDefer: () => void;
}) {
  const totalDue = subjects.reduce((sum, entry) => sum + entry.due_today, 0);
  const selectableSubjects = subjects.filter((subject) => subject.id !== null);

  return (
    <section aria-label="练习参数" className="rounded-panel border border-line bg-ground p-4 space-y-3">
      <h2 className="text-sm font-semibold text-text">练习参数</h2>

      {!hideControls && (
        <label className="block space-y-1 text-xs text-muted">
          <span>学科选择</span>
          <select
            aria-label="学科选择"
            className="w-full"
            value={selectedSubjectId ?? ""}
            disabled={loading || busy}
            onChange={(event) => onSubjectChange(event.target.value)}
          >
            <option value="">全部学科 ({totalDue})</option>
            {selectableSubjects.map((subject) => (
              <option key={subject.id} value={subject.id!}>
                {subject.name} ({subject.due_today})
              </option>
            ))}
          </select>
        </label>
      )}

      <label className="block space-y-1 text-xs text-muted">
        <span>每日配额</span>
        <select
          aria-label="每日配额"
          className="w-full"
          value={quota}
          disabled={loading || busy}
          onChange={(event) => onQuotaChange(Number(event.target.value))}
        >
          {[5, 10, 20].map((value) => (
            <option key={value} value={value}>{value} 题</option>
          ))}
        </select>
      </label>

      <div className="grid grid-cols-2 gap-2">
        <Button
          variant="secondary"
          className="!px-2.5 text-xs"
          disabled={busy || itemCount <= 1}
          onClick={onPrev}
        >
          上一题
        </Button>
        <Button
          variant="secondary"
          className="!px-2.5 text-xs"
          disabled={busy || itemCount <= 1}
          onClick={onNext}
        >
          下一题
        </Button>
      </div>

      <div className="space-y-1.5 pt-1">
        <ProgressBar value={progress} tone={progress >= 100 ? "jade" : "accent"} label="今日复习进度" />
        <p className="num text-xs tabular-nums text-text">
          第 {currentIndex + 1} 题 / 待复习 {itemCount} 题
        </p>
        <p className="num text-xs tabular-nums text-muted">
          今日已完成 {reviewed} 题 · 已掌握 {mastered} 题
        </p>
        {batchRemaining !== null && (
          <p className="num text-xs tabular-nums text-accent">
            本轮目标还剩 {Math.min(batchRemaining, itemCount)} 题
          </p>
        )}
      </div>

      {!hideControls && (
        <div className="flex flex-wrap gap-2 border-t border-rule pt-3">
          <Button
            variant="secondary"
            className="flex-1 whitespace-nowrap !px-2.5 text-xs"
            disabled={busy || !itemCount}
            onClick={onBatchFive}
          >
            先做 5 题
          </Button>
          <Button
            variant="secondary"
            className="flex-1 whitespace-nowrap !px-2.5 text-xs"
            disabled={busy}
            onClick={onDefer}
          >
            剩余顺延明天
          </Button>
        </div>
      )}
    </section>
  );
}
