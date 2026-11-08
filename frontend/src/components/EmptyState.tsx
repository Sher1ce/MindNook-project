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
    <div className="rounded-panel border border-line bg-surface px-5 py-12 text-center">
      {icon ? (
        <div className="mb-3 flex justify-center" aria-hidden="true">{icon}</div>
      ) : (
        <div className="mb-3 flex justify-center" aria-hidden="true">
          <BookStackIllustration size={56} className={cartoon ? "cartoon-float" : undefined} />
        </div>
      )}
      <h3 className="text-sm font-medium text-text">{title}</h3>
      {text && <p className="my-2 text-[13px] text-muted">{text}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}
