import { Link } from "react-router-dom";
import { ArrowUpRight, BookOpen } from "lucide-react";

export function courseLaunchPath(value: unknown): string | undefined {
  if (typeof value !== "string") return undefined;
  return /^\/courses\/[a-z0-9_-]+\/?$/i.test(value) ? value.replace(/\/$/, "") : undefined;
}

export function CourseLaunchCard({ to, title }: { to: string; title?: string }) {
  const style = "my-1 inline-flex min-h-10 max-w-full items-center gap-2 rounded-control border border-line bg-surface px-3 py-2 text-[13px] font-medium text-accent no-underline transition-colors motion-reduce:transition-none hover:border-accent hover:bg-active focus-visible:outline focus-visible:outline-accent";
  return (
    <Link to={to} className={style}>
      <BookOpen size={15} className="shrink-0" aria-hidden="true" />
      <span className="min-w-0 break-words">前往课程学习{title ? " · " + title : ""}</span>
      <ArrowUpRight size={14} className="shrink-0" aria-hidden="true" />
    </Link>
  );
}
