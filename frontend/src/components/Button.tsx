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
}: ButtonHTMLAttributes<HTMLButtonElement> & { busy?: boolean; variant?: "primary" | "secondary" | "danger" }) {
  return (
    <button
      type="button"
      {...props}
      disabled={disabled || busy}
      className={clsx(
        "inline-flex items-center justify-center gap-2 rounded-lg px-3 py-2 text-sm font-medium transition disabled:cursor-not-allowed disabled:opacity-50",
        {
          "bg-indigo-600 text-white hover:bg-indigo-700": variant === "primary",
          "border border-slate-200 bg-white text-slate-700 hover:bg-slate-50": variant === "secondary",
          "bg-red-50 text-red-700 hover:bg-red-100": variant === "danger",
        },
        className,
      )}
    >
      {busy && <Spinner />}
      {children}
    </button>
  );
}
