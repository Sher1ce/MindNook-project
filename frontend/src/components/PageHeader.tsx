// Domain: shared. Consistent page identity and action hierarchy.
import { Children, Fragment, isValidElement, useEffect, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { Link } from "react-router-dom";
import { ArrowLeft } from "lucide-react";
import { ActionMenu } from "./ActionMenu";

export type PageHeaderProps = {
  title: string; description?: string; level?: "h1" | "h2";
  /** Legacy actions are treated as secondary actions. */
  actions?: ReactNode; primaryAction?: ReactNode; secondaryActions?: ReactNode;
  overflowActions?: ReactNode; segments?: ReactNode; breadcrumbs?: ReactNode; backTo?: string;
};

// Callers often use fragments around conditional buttons. Count the controls,
// rather than the fragment, so extra actions remain reachable in the menu.
function controls(children: ReactNode, slot: string): ReactNode[] {
  return Children.toArray(children).flatMap<ReactNode>((child, index) =>
    isValidElement<{ children?: ReactNode }>(child) && child.type === Fragment
      ? controls(child.props.children, `${slot}.${index}`)
      : [<Fragment key={`${slot}.${index}`}>{child}</Fragment>],
  );
}

export function PageHeader({ title, description, actions, level = "h1", primaryAction, secondaryActions, overflowActions, segments, breadcrumbs, backTo }: PageHeaderProps) {
  const Heading = level;
  const [mobile, setMobile] = useState(() => typeof window !== "undefined" && window.matchMedia("(max-width: 767px)").matches);
  useEffect(() => {
    const query = window.matchMedia("(max-width: 767px)");
    const sync = () => setMobile(query.matches);
    sync();
    query.addEventListener("change", sync);
    return () => query.removeEventListener("change", sync);
  }, []);
  const primaryControls = controls(primaryAction, "primary");
  const secondaryControls = controls(<>{secondaryActions}{actions}</>, "secondary");
  const visibleSecondary = mobile ? [] : secondaryControls.slice(0, 2);
  const menuControls = [
    ...primaryControls.slice(1),
    ...secondaryControls.slice(mobile ? 0 : 2),
    ...controls(overflowActions, "overflow"),
  ];
  const primary = primaryControls.length > 0 && (
    <div className={mobile ? "page-primary-mobile" : "page-primary"} data-page-primary>
      {primaryControls[0]}
    </div>
  );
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
      {(primary || visibleSecondary.length > 0 || menuControls.length > 0) && (
        <div className="page-heading-actions flex min-w-0 max-w-full flex-wrap items-center gap-2">
          {visibleSecondary}{!mobile && primary}
          {menuControls.length > 0 && <ActionMenu label={`${title}的更多操作`}>{menuControls}</ActionMenu>}
        </div>
      )}
      {mobile && primary && createPortal(primary, document.body)}
    </header>
  );
}
