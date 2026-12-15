import { ArrowDown, BarChart3, Layers } from "lucide-react";
import type { MemoryLayer, MemoryMetric } from "../../api/types";

function parseJsonArray<T>(source: string): T[] | null {
  try {
    const parsed: unknown = JSON.parse(source.trim());
    if (Array.isArray(parsed)) return parsed as T[];
    if (parsed && typeof parsed === "object" && "items" in parsed && Array.isArray((parsed as { items: unknown }).items)) {
      return (parsed as { items: T[] }).items;
    }
    return null;
  } catch {
    return null;
  }
}

function barToneClass(pct: number, index: number): string {
  if (pct >= 75) return "bg-accent";
  if (pct >= 45) return index % 2 === 0 ? "bg-positive" : "bg-accent/80";
  return "bg-warning";
}

export function ReportBarsCard({
  items,
  title = "学习维度评估",
  subtitle,
  disclaimer,
}: {
  items: MemoryMetric[];
  title?: string;
  subtitle?: string;
  disclaimer?: string;
}) {
  if (!items.length) return null;
  return (
    <div className="my-3 overflow-hidden rounded-panel border border-line bg-ground shadow-card">
      <div className="flex items-center justify-between gap-2 border-b border-line bg-surface/55 px-4 py-2.5">
        <div className="flex min-w-0 items-center gap-2">
          <BarChart3 size={15} className="shrink-0 text-accent" aria-hidden="true" />
          <span className="truncate text-xs font-semibold text-text">{title}</span>
        </div>
        {subtitle && <span className="shrink-0 text-[11px] text-muted">{subtitle}</span>}
      </div>
      <div className="space-y-3 px-4 py-3.5">
        {items.map((item, idx) => {
          const max = item.max_score > 0 ? item.max_score : 100;
          const pct = Math.max(0, Math.min(100, Math.round((item.score / max) * 100)));
          return (
            <div key={`${item.label}-${idx}`} className="space-y-1">
              <div className="flex items-baseline justify-between gap-2 text-xs">
                <span className="font-medium text-text">{item.label}</span>
                <span className="shrink-0 font-mono text-[11px] text-muted">
                  {item.score}/{max}
                </span>
              </div>
              <div className="h-2 w-full overflow-hidden rounded-full bg-surface">
                <div
                  className={`h-full rounded-full transition-all duration-500 ${barToneClass(pct, idx)}`}
                  style={{ width: `${Math.max(pct, 3)}%` }}
                />
              </div>
              {item.note && <p className="text-[11px] leading-4 text-muted">{item.note}</p>}
            </div>
          );
        })}
      </div>
      {disclaimer && (
        <div className="border-t border-line bg-surface/30 px-4 py-2 text-[11px] leading-4 text-muted">
          {disclaimer}
        </div>
      )}
    </div>
  );
}

export function ReportPyramidCard({
  items,
  title = "价值与能力层级",
}: {
  items: MemoryLayer[];
  title?: string;
}) {
  if (!items.length) return null;
  const sorted = [...items].sort((a, b) => a.level - b.level);
  return (
    <div className="my-3 overflow-hidden rounded-panel border border-line bg-ground shadow-card">
      <div className="flex items-center gap-2 border-b border-line bg-surface/55 px-4 py-2.5">
        <Layers size={15} className="shrink-0 text-accent" aria-hidden="true" />
        <span className="text-xs font-semibold text-text">{title}</span>
      </div>
      <div className="flex flex-col items-center gap-1.5 px-4 py-3.5">
        {sorted.map((layer, idx) => {
          const isTop = idx === 0;
          return (
            <div key={`${layer.level}-${layer.title}`} className="flex w-full flex-col items-center">
              <div
                className={`w-full rounded-card border px-3.5 py-2.5 text-center transition-colors ${
                  isTop
                    ? "border-accent/40 bg-accent/10"
                    : "border-line bg-surface/45"
                }`}
              >
                <div className="flex items-center justify-center gap-1.5">
                  <span className="rounded-pill bg-ground px-1.5 py-0.5 font-mono text-[10px] font-semibold text-accent">
                    L{layer.level}
                  </span>
                  <span className="text-xs font-semibold text-text">{layer.title}</span>
                </div>
                {layer.subtitle && (
                  <p className="mt-1 text-[11px] leading-4 text-muted">{layer.subtitle}</p>
                )}
              </div>
              {idx < sorted.length - 1 && (
                <ArrowDown size={13} className="my-1 text-muted/70" aria-hidden="true" />
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}

export function ReportVisualFence({
  language,
  source,
}: {
  language: "report-bars" | "report-pyramid";
  source: string;
}) {
  if (language === "report-bars") {
    const items = parseJsonArray<MemoryMetric>(source);
    if (items && items.every((x) => x && typeof x.label === "string" && typeof x.score === "number")) {
      return <ReportBarsCard items={items} />;
    }
  } else {
    const items = parseJsonArray<MemoryLayer>(source);
    if (items && items.every((x) => x && typeof x.title === "string")) {
      return <ReportPyramidCard items={items} />;
    }
  }
  return (
    <pre className="overflow-x-auto rounded-card border border-line bg-surface/50 p-3 text-xs">
      <code>{source}</code>
    </pre>
  );
}
