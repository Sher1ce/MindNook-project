// Domain: 教 (learning).
import { Link } from "react-router-dom";
import { ChevronRight } from "lucide-react";

export function Breadcrumb({ subjectId, subjectName }: { subjectId: string; subjectName: string }) {
  return (
    <nav aria-label="面包屑" className="mb-4 flex flex-wrap items-center gap-1.5 text-[13px] text-muted">
      <Link
        to={`/subjects/${encodeURIComponent(subjectId)}`}
        className="inline-flex min-h-11 max-w-full items-center break-words hover:text-text"
      >
        {subjectName || "学科"}
      </Link>
      <ChevronRight size={13} aria-hidden="true" className="shrink-0" />
      <span className="text-text">学习</span>
    </nav>
  );
}
