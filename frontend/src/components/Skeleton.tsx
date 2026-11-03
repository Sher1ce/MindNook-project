import clsx from "clsx";

export function Skeleton({
  rows = 3,
  rowClassName = "h-20",
  className,
  label = "加载中",
}: {
  rows?: number;
  rowClassName?: string;
  className?: string;
  label?: string;
}) {
  return (
    <div role="status" aria-label={label} className={clsx("space-y-3", className)}>
      <span className="sr-only">{label}</span>
      {Array.from({ length: rows }, (_, index) => (
        <div key={index} aria-hidden="true" className={clsx("animate-pulse rounded-lg bg-slate-200/60 motion-reduce:animate-none", rowClassName)} />
      ))}
    </div>
  );
}
