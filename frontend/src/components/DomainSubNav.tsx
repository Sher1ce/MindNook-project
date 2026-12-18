import { ArrowLeft } from "lucide-react";
import { Link, useLocation } from "react-router-dom";

export interface DomainNavItem {
  to: string;
  label: string;
  match?: (pathname: string) => boolean;
}

export const MATERIALS_NAV: readonly DomainNavItem[] = [
  { to: "/library", label: "资料库", match: (p) => p === "/library" || p.startsWith("/library/") },
  { to: "/courses", label: "课程", match: (p) => p === "/courses" || p.startsWith("/courses/") },
  { to: "/notes/archive", label: "笔记档案", match: (p) => p.startsWith("/notes") },
  { to: "/papers", label: "论文研读", match: (p) => p.startsWith("/papers") },
  { to: "/ocr", label: "图片识别", match: (p) => p === "/ocr" },
];

export const PRACTICE_NAV: readonly DomainNavItem[] = [
  { to: "/practice", label: "练习与错题", match: (p) => p === "/practice" },
  { to: "/cards", label: "复习卡片", match: (p) => p === "/cards" },
  { to: "/memories", label: "学习记忆", match: (p) => p === "/memories" || p === "/wisdom" },
  { to: "/knowledge/heatmap", label: "知识热图", match: (p) => p.startsWith("/knowledge") },
  { to: "/english", label: "英语学习", match: (p) => p === "/english" || p === "/words" },
];

export function DomainSubNav({
  label,
  items,
  backTo = "/",
  backLabel = "返回今天学什么",
}: {
  label: string;
  items: readonly DomainNavItem[];
  backTo?: string | null;
  backLabel?: string;
}) {
  const { pathname } = useLocation();
  return (
    <div className="mb-5 flex flex-wrap items-center gap-x-3 gap-y-2">
      {backTo && (
        <Link
          to={backTo}
          className="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-control px-2 text-[13px] font-medium text-muted transition-colors hover:bg-surface hover:text-text"
        >
          <ArrowLeft size={14} aria-hidden="true" />
          <span>{backLabel}</span>
        </Link>
      )}
      <nav aria-label={label} className="min-w-0 max-w-full">
        <div className="segmented-track max-w-full overflow-x-auto scrollbar-none">
          {items.map((item) => {
            const active = item.match ? item.match(pathname) : pathname === item.to;
            return (
              <Link
                key={item.to}
                to={item.to}
                aria-current={active ? "page" : undefined}
                className={`inline-flex h-8 shrink-0 items-center rounded-[7px] px-3 text-[13px] transition-colors ${
                  active
                    ? "bg-canvas font-semibold text-accent shadow-card"
                    : "font-medium text-muted hover:text-text"
                }`}
              >
                {item.label}
              </Link>
            );
          })}
        </div>
      </nav>
    </div>
  );
}
