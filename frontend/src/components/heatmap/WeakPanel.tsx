import { Link } from "react-router-dom";
import type { KnowledgePoint, MasterySubjectRow, MasteryWeakGroup } from "../../api/types";
import { MasteryBadge } from "../MasteryStatusBadge";
import { EmptyState } from "../EmptyState";
import { nextPicks } from "../../utils/masteryView";

function relativeDay(value: string | null): string {
  if (!value) return "—";
  const parsed = Date.parse(value);
  if (!Number.isFinite(parsed)) return "—";
  const days = Math.floor((Date.now() - parsed) / 86_400_000);
  if (days <= 0) return "今天";
  if (days === 1) return "昨天";
  if (days < 30) return `${days} 天前`;
  return new Date(parsed).toLocaleDateString("zh-CN");
}

/** 「下一步学这 5 个」：近期有变化优先，其次没接触过的；带一键进入。 */
export function NextStepStrip({ points }: { points: KnowledgePoint[] }) {
  const picks = nextPicks(points);
  if (!picks.length) {
    return (
      <p className="text-[13px] text-muted">还没有可推荐的知识点。先导入资料并生成知识点，这里会给出下一步。</p>
    );
  }
  return (
    <ol className="min-w-0 space-y-1.5">
      {picks.map((pick, index) => (
        <li key={pick.point.id} className="flex min-w-0 items-center gap-2 rounded-row bg-surface px-3 py-2">
          <span className="num w-4 shrink-0 text-[13px] text-muted">{index + 1}</span>
          <span className="min-w-0 flex-1">
            <span className="block break-words text-sm text-text">{pick.point.name}</span>
            <span className="block text-[13px] text-muted">
              {pick.point.subject_name ?? "未分学科"}
              <span aria-hidden="true"> · </span>
              {pick.reason === "recent"
                ? `近 14 天有作答（${relativeDay(pick.point.last_activity_at)}）`
                : "还没接触过"}
            </span>
          </span>
          <div className="flex shrink-0 items-center gap-1.5">
            <Link
              to={`/?prompt=${encodeURIComponent(`请帮我学习「${pick.point.name}」`)}`}
              className="inline-flex min-h-9 items-center rounded-control px-2 text-[13px] text-muted hover:bg-ground hover:text-accent"
            >
              问 AI 学这个
            </Link>
            <Link
              to={`/knowledge?kp=${encodeURIComponent(pick.point.id)}`}
              className="inline-flex min-h-9 items-center rounded-control border border-line px-3 text-[13px] font-medium text-accent hover:border-control"
            >
              开始
            </Link>
          </div>
        </li>
      ))}
    </ol>
  );
}

/**
 * 弱项区：每学科最多 3 条真薄弱（后端已按错题×时间排序），带「去练」「重讲」。
 * 「没接触过」不算薄弱：该学科没有真薄弱时给空态 + 待学数引导。
 */
export function WeakPanel({ groups, pendingLearn, subjectFilter }: { groups: MasteryWeakGroup[]; pendingLearn: number; subjectFilter: string }) {
  const visible = subjectFilter ? groups.filter((group) => (group.subject_id ?? "none") === subjectFilter) : groups;
  if (!visible.length) {
    return (
      <EmptyState
        title="暂无薄弱项"
        description={pendingLearn > 0 ? `没有「学过但做错」的知识点；还有 ${pendingLearn} 个没接触，先从这里开始。` : "真薄弱项为空，说明已学的内容都还稳。"}
        action={<Link to="/practice?tab=review" className="inline-flex min-h-11 items-center text-accent underline underline-offset-4">去复习错题</Link>}
      />
    );
  }
  return (
    <div className="min-w-0 space-y-3">
      {visible.map((group) => (
        <section key={group.subject_id ?? "none"} aria-label={`${group.subject_name}的薄弱项`} className="min-w-0 rounded-row border border-line bg-ground p-3">
          <header className="mb-2 flex min-w-0 flex-wrap items-baseline justify-between gap-2">
            <div className="flex min-w-0 flex-wrap items-center gap-2">
              <h3 className="min-w-0 break-words text-sm font-medium text-text">{group.subject_name}</h3>
              {group.top_error_tags?.[0] && (
                <span className="rounded-row border border-line px-2 py-0.5 text-[13px] text-muted">
                  高频：{group.top_error_tags[0].label} ×{group.top_error_tags[0].count}
                </span>
              )}
            </div>
            <span className="num text-[13px] text-muted">共 {group.total_weak} 个薄弱 · 只列前 {Math.min(3, group.items.length)} 个</span>
          </header>
          {(group.top_error_tags?.length ?? 0) > 1 && (
            <details className="mb-2 text-[13px] text-muted">
              <summary className="cursor-pointer select-none hover:text-text">展开全部高频错因</summary>
              <div className="mt-1.5 flex min-w-0 flex-wrap gap-1.5">
                {group.top_error_tags!.map((tag) => (
                  <span key={tag.tag} className="rounded-row border border-line bg-surface px-2 py-0.5 text-[13px] text-muted">
                    {tag.label} ×{tag.count}
                  </span>
                ))}
              </div>
            </details>
          )}
          <ul className="min-w-0 space-y-1.5">
            {group.items.slice(0, 3).map((item) => (
              <li key={item.point_id} className="min-w-0 rounded-row bg-surface px-3 py-2">
                <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
                  <span className="min-w-0 flex-1 break-words text-[13px] font-medium text-text">{item.name}</span>
                  <MasteryBadge status={item.stage} size="sm" />
                  {item.error_tags?.[0] && (
                    <span className="rounded-row border border-line px-2 py-0.5 text-[13px] text-muted">
                      {item.error_tags[0].label}
                    </span>
                  )}
                  <span className="num text-[13px] text-warning">错题 {item.wrong_count}</span>
                </div>
                <p className="mt-1 break-words text-[13px] leading-6 text-muted">
                  {item.error_cause_summary?.trim() || "还没有错因摘要"}
                  {item.course ? <span> · 来源 {item.course}</span> : null}
                  <span className="num"> · 最近 {relativeDay(item.last_at)}</span>
                </p>
                <div className="mt-1.5 flex flex-wrap gap-2">
                  <Link to="/practice?tab=review" className="inline-flex min-h-9 items-center rounded-control border border-line px-3 text-[13px] text-accent hover:border-control">去练</Link>
                  <Link to={`/knowledge?kp=${encodeURIComponent(item.point_id)}`} className="inline-flex min-h-9 items-center rounded-control px-2 text-[13px] text-accent hover:bg-surface">重讲</Link>
                </div>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}

/** 全站总计块：知识点/已掌握/近期变化/待学（数字全部来自后端，不再前端算 NaN）。 */
export function MasteryTotals({ summary, weakPending }: {
  summary: { total: number; mastered: number; changed_recently: number; pending_learn: number };
  weakPending: number;
}) {
  const items = [
    { label: "知识点", value: summary.total },
    { label: "已掌握", value: summary.mastered },
    { label: "近 14 天变化", value: summary.changed_recently },
    { label: "待学", value: Math.max(summary.pending_learn, weakPending) },
  ];
  return (
    <dl className="grid min-w-0 grid-cols-2 gap-3 sm:grid-cols-4">
      {items.map((item) => (
        <div key={item.label} className="min-w-0">
          <dt className="text-[13px] text-muted">{item.label}</dt>
          <dd className="num mt-0.5 text-lg text-text">{Number.isFinite(item.value) ? item.value : 0}</dd>
        </div>
      ))}
    </dl>
  );
}

export function subjectRowsForFilter(rows: MasterySubjectRow[], filter: string): MasterySubjectRow[] {
  return filter ? rows.filter((row) => (row.subject_id ?? "none") === filter) : rows;
}
