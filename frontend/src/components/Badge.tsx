import type { ReactNode } from "react";
import clsx from "clsx";
export function Badge({ children, danger = false, tone = "neutral" }: { children: ReactNode; danger?: boolean; tone?: "neutral" | "positive" | "negative" | "warning" }) {
  const status = danger ? "negative" : tone;
  return (
    <span
      className={clsx("num inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-control px-2 py-1 text-xs", {
        "bg-surface text-muted": status === "neutral",
        "badge-positive": status === "positive",
        "badge-negative": status === "negative",
        "badge-warning": status === "warning",
      })}
    >
      {children}
    </span>
  );
}
