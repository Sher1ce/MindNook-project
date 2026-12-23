import clsx from "clsx";

export function Skeleton({
  rows = 3,
  rowClassName = "h-20",
  variant = "blocks",
  className,
  label = "加载中",
}: {
  rows?: number;
  rowClassName?: string;
  variant?: "blocks" | "rows";
  className?: string;
  label?: string;
}) {
  if (variant === "rows") {
    return (
      <div role="status" aria-label={label} className={clsx("divide-y divide-line overflow-hidden rounded-panel border border-line bg-ground", className)}>
        <span className="sr-only">{label}</span>
        {Array.from({ length: rows }, (_, index) => (
          <div key={index} aria-hidden="true" className="mn-skeleton-shimmer flex items-center gap-3 px-4 py-3">
            <div className="h-4 w-4 shrink-0 rounded bg-surface" />
            <div className="min-w-0 flex-1 space-y-2">
              <div className="h-3.5 w-3/5 rounded bg-surface" />
              <div className="h-2.5 w-1/4 rounded bg-surface" />
            </div>
            <div className="h-5 w-12 shrink-0 rounded-control bg-surface" />
          </div>
        ))}
      </div>
    );
  }
  return (
    <div role="status" aria-label={label} className={clsx("space-y-3", className)}>
      <span className="sr-only">{label}</span>
      {Array.from({ length: rows }, (_, index) => (
        <div key={index} aria-hidden="true" className={clsx("mn-skeleton-shimmer rounded-lg bg-surface", rowClassName)} />
      ))}
    </div>
  );
}
