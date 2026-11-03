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
        "inline-flex items-center justify-center gap-2 rounded-lg px-3 py-2 text-sm font-medium transition-[transform,background-color,border-color,color] duration-150 ease-out active:scale-[0.98] motion-reduce:transition-none motion-reduce:active:scale-100 disabled:cursor-not-allowed disabled:opacity-50 disabled:active:scale-100",
        {
          "bg-indigo-600 text-white hover:bg-indigo-500": variant === "primary",
          "border border-slate-200 bg-white text-slate-800 hover:bg-slate-50": variant === "secondary",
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
