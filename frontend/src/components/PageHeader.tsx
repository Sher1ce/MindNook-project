// Domain: shared ? consistent page identity and action hierarchy.
import { useEffect, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { Link } from "react-router-dom";
import { ArrowLeft } from "lucide-react";
import { ActionMenu } from "./ActionMenu";

export type PageHeaderProps = {
  title: string; description?: string; level?: "h1" | "h2";
  actions?: ReactNode; primaryAction?: ReactNode; secondaryActions?: ReactNode;
  overflowActions?: ReactNode; segments?: ReactNode; breadcrumbs?: ReactNode; backTo?: string;
};

export function PageHeader({ title, description, actions, level = "h1", primaryAction, secondaryActions, overflowActions, segments, breadcrumbs, backTo }: PageHeaderProps) {
  const Heading = level;
  const [mobile, setMobile] = useState(() => typeof window !== "undefined" && window.matchMedia("(max-width: 767px)").matches);
  useEffect(() => {
    if (typeof window === "undefined") return;
    const query = window.matchMedia("(max-width: 767px)");
    const sync = () => setMobile(query.matches);
    query.addEventListener("change", sync);
    return () => query.removeEventListener("change", sync);
  }, []);
  const primary = primaryAction && <div className={mobile ? "page-primary-mobile" : "page-primary"} data-page-primary>{primaryAction}</div>;
  return (
    <header className="page-heading s4-page-header min-w-0">
      <div className="page-heading-identity min-w-0">
        {backTo && <Link to={backTo} aria-label="返回上一页" className="page-back"><ArrowLeft size={18} aria-hidden="true" /></Link>}
        <div className="min-w-0">
          {breadcrumbs && <nav aria-label="面包屑" className="mb-1 text-[13px] text-muted">{breadcrumbs}</nav>}
          <Heading className="max-w-[36ch] break-words text-2xl font-normal text-text">{title}</Heading>
          {description && <p className="mt-1 text-[13px] text-muted">{description}</p>}
        </div>
      </div>
      {segments && <div className="page-heading-segments min-w-0">{segments}</div>}
      {(actions || primaryAction || secondaryActions || overflowActions) && <div className="page-heading-actions flex min-w-0 max-w-full flex-wrap items-center gap-2">
        {secondaryActions}{!mobile && primary}{actions}
        {overflowActions && <ActionMenu label={`${title}的更多操作`}>{overflowActions}</ActionMenu>}
      </div>}
      {mobile && primary && createPortal(primary, document.body)}
    </header>
  );
}
