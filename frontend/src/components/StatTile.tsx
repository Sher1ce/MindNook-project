import type { HTMLAttributes } from "react";
import clsx from "clsx";

export function StatTile({ label, value, caption, className, ...props }: Omit<HTMLAttributes<HTMLDivElement>, "children"> & { label: string; value?: number | null; caption?: string }) {
  return (
    <div {...props} className={clsx("min-w-0 rounded-row bg-surface p-4", className)}>
      <p className="text-[13px] text-muted">{label}</p>
      <p className="num mt-2 text-[32px] font-normal leading-tight text-text">{typeof value === "number" && Number.isFinite(value) ? value.toLocaleString("zh-CN") : "—"}</p>
      {caption && <p className="mt-2 text-[13px] text-muted">{caption}</p>}
    </div>
  );
}
