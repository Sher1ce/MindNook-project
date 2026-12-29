import { useState } from "react";
import { Check, Strikethrough } from "lucide-react";
import type { KnowledgePointReportStatus, ReportKnowledgePoint } from "../../api/types";

interface KnowledgeStatusListProps {
  points: ReportKnowledgePoint[];
  dismissingId: string | null;
  onDismissWeakness: (kp: ReportKnowledgePoint) => Promise<void>;
}

const STATUS_META: Record<KnowledgePointReportStatus, { label: string; tag: string; badgeClass: string }> = {
  active: {
    label: "活跃薄弱",
    tag: "active",
    badgeClass: "bg-cinnabar-soft text-cinnabar",
  },
  disputed: {
    label: "待验证冲突",
    tag: "disputed",
    badgeClass: "bg-amber-soft text-amber",
  },
  resolved: {
    label: "已掌握 / 已归档",
    tag: "resolved",
    badgeClass: "bg-jade-soft text-jade",
  },
};

/**
 * 知识点状态总览：展示 active / disputed / resolved 标签，并支持一键「划掉过时薄弱项」。
 */
export function KnowledgeStatusList({
  points,
  dismissingId,
  onDismissWeakness,
}: KnowledgeStatusListProps) {
  const [filter, setFilter] = useState<"all" | KnowledgePointReportStatus>("all");

  const filtered = filter === "all" ? points : points.filter((p) => p.status === filter);

  return (
    <section aria-label="知识点状态总览" className="rounded-panel border border-line bg-ground p-4">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-rule pb-3">
        <div>
          <h2 className="font-sans text-[15px] font-semibold text-text">知识点状态总览</h2>
          <p className="mt-0.5 text-[12px] text-muted">
            已脱离当前阶段或确认不再需要重点关注的薄弱项，可一键划掉（不篡改历史错题记录）
          </p>
        </div>

        <div role="tablist" aria-label="按状态筛选知识点" className="segmented-track">
          {(["all", "active", "disputed", "resolved"] as const).map((key) => (
            <button
              key={key}
              type="button"
              role="tab"
              aria-selected={filter === key}
              onClick={() => setFilter(key)}
              className="segmented-tab mn-press inline-flex h-7 items-center px-2.5 text-[11px] font-medium"
            >
              {key === "all" ? `全部 (${points.length})` : STATUS_META[key].label}
            </button>
          ))}
        </div>
      </div>

      {filtered.length === 0 ? (
        <div className="mt-3 rounded-row border border-dashed border-control bg-right-pane px-4 py-5 text-center text-[12px] text-muted">
          当前筛选条件下暂无知识点记录。
        </div>
      ) : (
        <div className="mn-stagger mt-3 divide-y divide-rule">
          {filtered.map((kp) => {
            const meta = STATUS_META[kp.status];
            const isDismissing = dismissingId === kp.id;
            return (
              <div
                key={kp.id}
                className="flex flex-wrap items-center justify-between gap-3 py-2.5 first:pt-1 last:pb-0"
              >
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span
                      className={`text-[13px] font-medium ${
                        kp.status === "resolved" ? "text-muted line-through" : "text-text"
                      }`}
                    >
                      {kp.name}
                    </span>
                    <span className={`rounded-full px-2 py-0.5 font-mono text-[10px] font-medium ${meta.badgeClass}`}>
                      {meta.tag} · {meta.label}
                    </span>
                    {kp.due_retest && kp.status !== "resolved" && (
                      <span className="rounded-full bg-cinnabar-soft px-2 py-0.5 text-[10px] font-medium text-cinnabar">
                        到期复测
                      </span>
                    )}
                  </div>
                  <div className="mt-1 flex flex-wrap items-center gap-2 text-[11px] text-muted">
                    {kp.subject_name && <span>{kp.subject_name}</span>}
                    <span>掌握度：{kp.mastery_label}</span>
                    <span className="num">证据 {kp.evidence_count} 条</span>
                    {kp.note && <span className="truncate">· {kp.note}</span>}
                  </div>
                </div>

                <div className="shrink-0">
                  {kp.status !== "resolved" ? (
                    <button
                      type="button"
                      disabled={isDismissing}
                      onClick={() => void onDismissWeakness(kp)}
                      className="mn-press inline-flex h-7 items-center gap-1 rounded-control border border-line bg-ground px-2.5 text-[11px] font-medium text-muted transition-colors hover:border-cinnabar/40 hover:text-cinnabar disabled:opacity-50"
                    >
                      <Strikethrough size={12} aria-hidden="true" />
                      {isDismissing ? "处理中…" : "划掉过时薄弱项"}
                    </button>
                  ) : (
                    <span className="inline-flex items-center gap-1 text-[11px] text-jade">
                      <Check size={12} aria-hidden="true" />
                      已归档
                    </span>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}
