import type { ReactNode } from "react";
export function Badge({ children, danger = false }: { children: ReactNode; danger?: boolean }) {
  return (
    <span
      className={`num inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs ${danger ? "bg-red-50 text-red-700" : "bg-slate-100 text-slate-600"}`}
    >
      {children}
    </span>
  );
}
