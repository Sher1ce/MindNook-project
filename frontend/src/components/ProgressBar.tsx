import clsx from "clsx";

/** 访问性友好的进度条：统一走 accent / positive token，不用阴影。 */
export function ProgressBar({
  value,
  label = "进度",
  tone = "accent",
  size = "md",
  className,
}: {
  value: number;
  label?: string;
  tone?: "accent" | "positive" | "muted";
  size?: "sm" | "md";
  className?: string;
}) {
  const percent = Math.min(100, Math.max(0, Math.round(Number.isFinite(value) ? value : 0)));
  return (
    <div
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={percent}
      className={clsx("overflow-hidden rounded-control bg-surface", size === "sm" ? "h-1" : "h-1.5", className)}
    >
      <div
        aria-hidden="true"
        className={clsx(
          "h-full rounded-control transition-[width] duration-300 ease-out",
          tone === "positive" ? "bg-positive" : tone === "muted" ? "bg-control" : "bg-accent",
        )}
        style={{ width: `${percent}%` }}
      />
    </div>
  );
}
