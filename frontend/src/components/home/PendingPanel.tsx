import { Link } from "react-router-dom";
import { AlertTriangle, RotateCcw, Tag } from "lucide-react";
import type { ReactNode } from "react";

type PendingRow = { key: string; icon: ReactNode; label: string; detail: string; href: string; action: string };

/**
 * 首页「待处理」：到期复习 / 异常资料。
 * 全部按数据显隐——一项都没有时整块不渲染，不留一个永远 0 条的入口。
 */
export function PendingPanel({ reviewDue, pendingConfirm, failedDocuments }: {
  /** 今天到期的复习条数（/api/stats 的 review_due）。 */
  reviewDue: number;
  /** 等待确认归类的资料份数。 */
  pendingConfirm: number;
  /** 解析失败的资料份数。 */
  failedDocuments: number;
}) {
  const candidates = [
    {
      key: "review", icon: <RotateCcw size={16} aria-hidden="true" />, count: reviewDue,
      label: "到期复习", detail: `${reviewDue} 项`,
      href: "/practice?tab=review", action: "去复习",
    },
    {
      key: "confirm", icon: <Tag size={16} aria-hidden="true" />, count: pendingConfirm,
      label: "待确认归类", detail: `${pendingConfirm} 份`,
      href: "/library", action: "去确认",
    },
    {
      key: "failed", icon: <AlertTriangle size={16} aria-hidden="true" />, count: failedDocuments,
      label: "解析失败", detail: `${failedDocuments} 份`,
      href: "/library", action: "去查看",
    },
  ];
  const rows: PendingRow[] = candidates.filter((entry) => entry.count > 0);

  if (!rows.length) return null;

  return (
    <section aria-labelledby="pending-title" className="mb-6">
      <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="pending-title" className="text-lg font-semibold text-text">待处理</h2>
        <span className="num text-[13px] text-muted">{rows.length} 类</span>
      </div>
      <ul className="divide-y divide-line overflow-hidden rounded-panel border border-line bg-ground">
        {rows.map((row) => (
          <li key={row.key} className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-2 px-4 py-3">
            <span className="shrink-0 text-muted" aria-hidden="true">{row.icon}</span>
            <div className="min-w-0 flex-1">
              <p className="break-words text-sm font-medium text-text">{row.label}</p>
              <p className="num mt-1 text-[13px] text-muted">{row.detail}</p>
            </div>
            <Link
              to={row.href}
              aria-label={`${row.label} ${row.detail}，${row.action}`}
              className="inline-flex min-h-11 shrink-0 items-center rounded-control border border-line bg-ground px-4 text-[13px] font-medium text-accent hover:border-control"
            >
              {row.action}
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}
