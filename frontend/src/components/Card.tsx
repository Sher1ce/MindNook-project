import type { HTMLAttributes } from "react";
import clsx from "clsx";

export function Card({
  className,
  interactive = false,
  variant = "focus",
  ...props
}: HTMLAttributes<HTMLDivElement> & { interactive?: boolean; variant?: "focus" | "subtle" | "plain" }) {
  return (
    <div
      {...props}
      className={clsx(
        "rounded-panel border p-5",
        variant === "subtle"
          ? "border-line bg-right-pane"
          : variant === "plain"
            ? "border-rule bg-canvas"
            : "border-source-border bg-ground",
        interactive && "card-interactive transition-[border-color,background-color] duration-150",
        className,
      )}
    />
  );
}
