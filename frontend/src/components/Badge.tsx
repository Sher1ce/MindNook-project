import type { ReactNode } from "react";
import clsx from "clsx";
export type BadgeTone =
  | "neutral"
  | "accent"
  | "jade"
  | "amber"
  | "cinnabar"
  | "positive"
  | "negative"
  | "warning";

export function Badge({
  children,
  danger = false,
  tone = "neutral",
  className,
}: {
  children: ReactNode;
  danger?: boolean;
  tone?: BadgeTone;
  className?: string;
}) {
  const status: BadgeTone = danger ? "cinnabar" : tone;
  return (
    <span
      className={clsx(
        "num inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-control px-2 py-0.5 text-xs font-medium",
        {
          "bg-surface text-muted": status === "neutral",
          "badge-accent": status === "accent",
          "badge-jade": status === "jade" || status === "positive",
          "badge-amber": status === "amber" || status === "warning",
          "badge-cinnabar": status === "cinnabar" || status === "negative",
        },
        className,
      )}
    >
      {children}
    </span>
  );
}
