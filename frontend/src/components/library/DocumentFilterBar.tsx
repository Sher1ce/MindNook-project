import { useState } from "react";
import { ChevronDown, ChevronRight, Filter, RotateCcw } from "lucide-react";
import type { AnomalyKind, DocumentFilters, DocumentSort, StatusFilter } from "../../utils/documentGroups";
import { anomalyMeta, sortMeta, statusMeta } from "../../utils/documentGroups";

export function DocumentFilterBar({
  filters, onChange, sort, onSort, types, counts, total, shown, onReset,
}: {
  filters: DocumentFilters;
  onChange: (next: DocumentFilters) => void;
  sort: DocumentSort;
  onSort: (sort: DocumentSort) => void;
  types: string[];
  counts: Record<AnomalyKind, number>;
  total: number;
  shown: number;
  onReset: () => void;
}) {
  const [showHealth, setShowHealth] = useState(false);
  const dirty = Boolean(filters.status || filters.type || filters.anomalies.length);
  const healthOpen = showHealth || filters.anomalies.length > 0;
  const totalAnomalies = Object.values(counts).reduce((sum, n) => sum + n, 0);
  const toggleAnomaly = (kind: AnomalyKind) => {
    const next = filters.anomalies.includes(kind)
      ? filters.anomalies.filter((item) => item !== kind)
      : [...filters.anomalies, kind];
    onChange({ ...filters, anomalies: next });
  };

  return (
    <section aria-label="资料筛选" className="mb-4 rounded-panel border border-line bg-ground px-4 py-3">
      <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-2">
        <span className="inline-flex shrink-0 items-center gap-1.5 text-[13px] font-medium text-text">
          <Filter size={14} aria-hidden="true" />筛选
        </span>

        <div className="flex min-w-0 flex-wrap items-center gap-1" role="group" aria-label="按状态筛选">
          {statusMeta.map((item) => (
            <button
              key={item.key || "all"}
              type="button"
              aria-pressed={filters.status === item.key}
              onClick={() => onChange({ ...filters, status: item.key as StatusFilter })}
              className={`inline-flex min-h-9 items-center rounded-control border px-3 text-[13px] ${filters.status === item.key ? "border-accent bg-active text-text" : "border-line bg-ground text-muted hover:border-control"}`}
            >
              {item.label}
            </button>
          ))}
        </div>

        <label className="inline-flex shrink-0 items-center gap-1.5 text-[13px] text-muted">
          <span className="sr-only">按类型筛选</span>
          <select
            aria-label="按类型筛选"
            className="!min-h-9 !py-1 text-[13px]"
            value={filters.type}
            onChange={(event) => onChange({ ...filters, type: event.target.value })}
          >
            <option value="">全部类型</option>
            {types.map((type) => <option key={type} value={type}>{type}</option>)}
          </select>
        </label>

        <label className="inline-flex shrink-0 items-center gap-1.5 text-[13px] text-muted">
          <span className="sr-only">排序</span>
          <select
            aria-label="排序"
            className="!min-h-9 !py-1 text-[13px]"
            value={sort}
            onChange={(event) => onSort(event.target.value as DocumentSort)}
          >
            {sortMeta.map((item) => <option key={item.key} value={item.key}>按{item.label}</option>)}
          </select>
        </label>

        <span className="num shrink-0 text-[13px] text-muted">
          {shown === total ? `${total} 份` : `${shown} / ${total} 份`}
        </span>
        <button
          type="button"
          aria-expanded={healthOpen}
          onClick={() => setShowHealth((v) => !v)}
          className={`num ml-auto inline-flex min-h-9 shrink-0 items-center gap-1 rounded-control border px-2.5 text-[13px] ${healthOpen ? "border-accent bg-active text-text" : "border-line bg-ground text-muted hover:border-control"}`}
        >
          {healthOpen ? <ChevronDown size={13} aria-hidden="true" /> : <ChevronRight size={13} aria-hidden="true" />}
          质量体检{totalAnomalies > 0 ? ` (${totalAnomalies})` : ""}
        </button>
        {dirty && (
          <button
            type="button"
            onClick={onReset}
            className="inline-flex min-h-9 shrink-0 items-center gap-1 rounded-control px-2 text-[13px] text-accent hover:bg-surface"
          >
            <RotateCcw size={13} aria-hidden="true" />清空筛选
          </button>
        )}
      </div>

      {healthOpen && (
        <div className="mt-2 flex min-w-0 flex-wrap items-center gap-1.5 border-t border-line pt-2">
          <span className="shrink-0 text-[13px] text-muted">异常</span>
          {anomalyMeta.map((item) => {
            const active = filters.anomalies.includes(item.key);
            const count = counts[item.key] ?? 0;
            return (
              <button
                key={item.key}
                type="button"
                title={item.hint}
                aria-pressed={active}
                disabled={count === 0 && !active}
                onClick={() => toggleAnomaly(item.key)}
                className={`num inline-flex min-h-9 items-center gap-1 rounded-control border px-2.5 text-[13px] ${active ? "border-warning bg-surface text-warning" : "border-line bg-ground text-muted hover:border-control"} disabled:cursor-not-allowed disabled:opacity-50`}
              >
                {item.label}
                <span aria-hidden="true">{count}</span>
              </button>
            );
          })}
        </div>
      )}
    </section>
  );
}
