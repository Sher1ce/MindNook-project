import type { ButtonHTMLAttributes } from "react";
import clsx from "clsx";
import { Spinner } from "./Spinner";
export function Button({
  children,
  className,
  busy,
  variant = "primary",
  disabled,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { busy?: boolean; variant?: "primary" | "secondary" | "danger" | "ghost" }) {
  return (
    <button
      type="button"
      {...props}
      disabled={disabled || busy}
      aria-busy={busy || undefined}
      className={clsx(
        "inline-flex h-9 items-center justify-center gap-2 rounded-control px-4 text-sm font-medium transition-[transform,background-color,border-color,color] duration-150 ease-out active:scale-[0.98] disabled:cursor-not-allowed disabled:opacity-50 disabled:active:scale-100",
        {
          "button-primary": variant === "primary",
          "button-secondary": variant === "secondary",
          "button-danger": variant === "danger",
          "button-ghost": variant === "ghost",
        },
        className,
      )}
    >
      {busy && <Spinner />}
      {children}
    </button>
  );
}
