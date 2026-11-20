import { Link } from "react-router-dom";
import type { KnowledgePoint } from "../../api/types";
import { EmptyState } from "../EmptyState";
import { MasteryBadge } from "../MasteryStatusBadge";

const STAGES = [
  { key: "没接触过", hint: "尚未有作答记录，适合先看讲义或做基础题" },
  { key: "见过", hint: "已接触但掌握尚浅，建议做引导练习" },
  { key: "能跟做", hint: "需要提示或对照例题才能做对，重点独立巩固" },
  { key: "能独立做", hint: "已有独立作答证据，跨日复测后可升至熟练稳定" },
  { key: "熟练稳定", hint: "跨日独立正确，可尝试讲明白或挑战综合题" },
  { key: "能讲明白", hint: "已掌握且能清晰复述方法与边界" },
] as const;

function normalizeStage(raw?: string): string {
  if (!raw || raw === "未接触") return "没接触过";
  if (raw === "初步理解") return "见过";
  if (raw === "能做对") return "能独立做";
  if (raw === "熟练") return "熟练稳定";
  return STAGES.some((s) => s.key === raw) ? raw : "没接触过";
}

/** 知识地图视图 3：按六档掌握度分栏浏览并一键进入详情/练习。 */
export function KnowledgeStageView({ points }: { points: KnowledgePoint[] }) {
  if (!points.length) {
    return <EmptyState title="暂无知识点" description="导入资料并生成知识点后，这里会按六档掌握度分组。" />;
  }

  return (
    <div className="space-y-3">
      {STAGES.map(({ key, hint }) => {
        const items = points.filter((p) => normalizeStage(p.understanding_status) === key);
        const defaultOpen = key === "见过" || key === "能跟做";
        return (
          <details key={key} open={defaultOpen && items.length > 0} className="rounded-panel border border-line bg-ground p-3 sm:p-4">
            <summary className="flex min-w-0 cursor-pointer list-none flex-wrap items-center justify-between gap-2 select-none">
              <div className="flex min-w-0 items-center gap-2">
                <MasteryBadge status={key} size="sm" />
                <span className="num text-sm font-medium text-text">{items.length} 个知识点</span>
              </div>
              <span className="min-w-0 text-[13px] text-muted">{hint}</span>
            </summary>
            {items.length ? (
              <ul className="mt-3 grid min-w-0 gap-2 md:grid-cols-2">
                {items.map((point) => (
                  <li key={point.id} className="flex min-w-0 items-center justify-between gap-2 rounded-row border border-line bg-surface px-3 py-2">
                    <div className="min-w-0 flex-1">
                      <Link to={`/knowledge?kp=${encodeURIComponent(point.id)}`} className="block truncate text-sm font-medium text-text hover:text-accent hover:underline">
                        {point.name}
                      </Link>
                      {point.subject_name && <p className="truncate text-[13px] text-muted">{point.subject_name}</p>}
                    </div>
                    <Link
                      to={`/knowledge?kp=${encodeURIComponent(point.id)}`}
                      className="inline-flex min-h-9 shrink-0 items-center rounded-control border border-line px-2.5 text-[13px] text-accent hover:border-control"
                    >
                      查看
                    </Link>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="mt-2 text-[13px] text-muted">这一档目前为空。</p>
            )}
          </details>
        );
      })}
    </div>
  );
}
