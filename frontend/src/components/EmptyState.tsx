import type { ReactNode } from "react";
import { useThemeCopy } from "../hooks/useTheme";
import { useCartoonTheme } from "../hooks/useCartoonTheme";
import { BookStackIllustration } from "./illustrations";

/** 错误类空态不套用皮肤的「空书架」文案，避免把故障说成还没开始。 */
const isProblem = (title: string) => /失败|无法|错误|异常/.test(title);

export function EmptyState({
  title = "这里还没有内容",
  description,
  action,
  icon,
}: {
  title?: string;
  description?: string;
  action?: ReactNode;
  icon?: ReactNode;
}) {
  const copy = useThemeCopy();
  const cartoon = useCartoonTheme();
  const text = description ?? (isProblem(title) ? undefined : copy.empty);
  return (
    <div
      className={
        cartoon
          ? "rounded-panel border border-line bg-surface px-5 py-12 text-center"
          : "border-y border-dashed border-line/70 px-5 py-11 text-center"
      }
    >
      {icon ? (
        <div className="mb-3 flex justify-center text-muted" aria-hidden="true">{icon}</div>
      ) : cartoon ? (
        <div className="mb-3 flex justify-center" aria-hidden="true">
          <BookStackIllustration size={56} className="cartoon-float" />
        </div>
      ) : (
        <div className="mx-auto mb-3 h-0.5 w-6 rounded-full bg-control" aria-hidden="true" />
      )}
      <h3 className="text-sm font-medium text-text">{title}</h3>
      {text && <p className="mx-auto my-1.5 max-w-md text-[13px] leading-relaxed text-muted">{text}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}
