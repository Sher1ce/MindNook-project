import type { ReactNode } from "react";
import { BookOpen } from "lucide-react";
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
  return (
    <div className="rounded-panel border border-line bg-surface px-5 py-12 text-center">
      {icon ? (
        <div className="mb-3 flex justify-center" aria-hidden="true">{icon}</div>
      ) : (
        <BookOpen className="mx-auto mb-3 text-muted" size={24} aria-hidden="true" />
      )}
      <h3 className="text-sm font-medium text-text">{title}</h3>
      {description && <p className="my-2 text-[13px] text-muted">{description}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}
