import type { ReactNode } from "react";
import { BookOpen } from "lucide-react";
export function EmptyState({
  title = "这里还没有内容",
  description,
  action,
}: {
  title?: string;
  description?: string;
  action?: ReactNode;
}) {
  return (
    <div className="rounded-card bg-slate-100/60 py-12 text-center">
      <BookOpen className="mx-auto mb-3 text-slate-400" size={32} />
      <h3 className="num font-medium">{title}</h3>
      {description && <p className="num my-2 text-sm text-slate-500">{description}</p>}
      <div className="mt-4">{action}</div>
    </div>
  );
}
