import type { HTMLAttributes } from "react";
import clsx from "clsx";
export function Card({ className, interactive = false, ...props }: HTMLAttributes<HTMLDivElement> & { interactive?: boolean }) {
  return <div {...props} className={clsx("rounded-panel border border-line bg-ground p-5", interactive && "card-interactive transition-[border-color] duration-150", className)} />;
}
