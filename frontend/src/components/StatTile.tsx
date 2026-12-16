import type { HTMLAttributes } from "react";
import clsx from "clsx";

export function StatTile({
  label,
  value,
  caption,
  accent = false,
  className,
  ...props
}: Omit<HTMLAttributes<HTMLDivElement>, "children"> & {
  label: string;
  value?: number | null;
  caption?: string;
  accent?: boolean;
}) {
  return (
    <div {...props} className={clsx("min-w-0 rounded-panel border border-rule bg-right-pane px-4 py-3.5", className)}>
      <p className="text-[12px] text-muted">{label}</p>
      <p
        className={clsx(
          "num mt-1.5 text-[28px] font-medium leading-tight tabular-nums",
          accent ? "text-accent" : "text-text",
        )}
      >
        {typeof value === "number" && Number.isFinite(value) ? value.toLocaleString("zh-CN") : "—"}
      </p>
      {caption && <p className="mt-1.5 text-[12px] text-muted">{caption}</p>}
    </div>
  );
}
