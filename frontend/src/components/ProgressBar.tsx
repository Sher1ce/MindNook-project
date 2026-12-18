import clsx from "clsx";

/** 访问性友好的进度条：统一走矿物四色 token（松烟黛青/竹石青/秋香琥珀/朱砂印泥），不用阴影。 */
export function ProgressBar({
  value,
  label = "进度",
  tone = "accent",
  size = "md",
  className,
}: {
  value: number;
  label?: string;
  tone?: "accent" | "jade" | "amber" | "cinnabar" | "positive" | "muted";
  size?: "sm" | "md";
  className?: string;
}) {
  const percent = Math.min(100, Math.max(0, Math.round(Number.isFinite(value) ? value : 0)));
  const fillClass =
    tone === "jade" || tone === "positive"
      ? "bg-jade"
      : tone === "amber"
        ? "bg-amber"
        : tone === "cinnabar"
          ? "bg-cinnabar"
          : tone === "muted"
            ? "bg-control"
            : "bg-accent";
  return (
    <div
      role="progressbar"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={percent}
      className={clsx("overflow-hidden rounded-full bg-segment-track", size === "sm" ? "h-1" : "h-1.5", className)}
    >
      <div
        aria-hidden="true"
        className={clsx("h-full rounded-full transition-[width] duration-300 ease-out", fillClass)}
        style={{ width: `${percent}%` }}
      />
    </div>
  );
}
