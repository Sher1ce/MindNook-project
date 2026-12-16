import type { ReactNode } from "react";
import clsx from "clsx";
export function Badge({
  children,
  danger = false,
  tone = "neutral",
  className,
}: {
  children: ReactNode;
  danger?: boolean;
  tone?: "neutral" | "accent" | "positive" | "negative" | "warning";
  className?: string;
}) {
  const status = danger ? "negative" : tone;
  return (
    <span
      className={clsx(
        "num inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-control px-2 py-0.5 text-xs font-medium",
        {
          "bg-surface text-muted": status === "neutral",
          "badge-accent": status === "accent",
          "badge-positive": status === "positive",
          "badge-negative": status === "negative",
          "badge-warning": status === "warning",
        },
        className,
      )}
    >
      {children}
    </span>
  );
}
