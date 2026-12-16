import { ArrowUpRight, Compass, X } from "lucide-react";
import { useNavigate } from "react-router-dom";
import type { WorkspaceAction } from "../../api/types";

const REASON_TEXT: Record<string, string> = {
  structured_reading: "系统讲义",
  visual_overview: "全局视图",
  dedicated_practice: "专项练习",
  document_workbench: "资料工作台",
};

/** 会话上方工作台可选建议条：仅作为视觉便利入口，支持一键跳转或关闭。 */
export function SessionActionBar({
  items,
  onDismiss,
}: {
  items: WorkspaceAction[];
  onDismiss: () => void;
}) {
  const navigate = useNavigate();
  const navItems = items.filter((item): item is WorkspaceAction & { route: string } =>
    item.kind !== "prompt" && item.kind !== "confirm_course_spec" && Boolean(item.route));
  if (!navItems.length) return null;

  return (
    <div
      role="region"
      aria-label="工作台建议入口"
      className="border-b border-line/70 bg-surface/85 px-3 py-2 backdrop-blur-sm animate-fade-in sm:px-6"
    >
      <div className="mx-auto flex w-full max-w-[70ch] flex-wrap items-center justify-between gap-2">
        <div className="flex min-w-0 flex-wrap items-center gap-2">
          <span className="inline-flex items-center gap-1 text-xs font-medium text-muted">
            <Compass size={13} className="text-accent" aria-hidden="true" />
            <span>建议工作台</span>
          </span>
          {navItems.slice(0, 3).map((item) => (
            <button
              key={`${item.route}:${item.label}`}
              type="button"
              onClick={() => navigate(item.route)}
              title={REASON_TEXT[item.reason_code ?? ""] || "打开对应工作台"}
              className="inline-flex max-w-full items-center gap-1.5 rounded-full border border-accent/30 bg-ground px-3 py-1 text-xs font-medium text-text shadow-2xs transition-colors hover:border-accent hover:bg-accent/10 hover:text-accent"
            >
              <span className="truncate">{item.label}</span>
              <ArrowUpRight size={12} className="shrink-0 text-accent" aria-hidden="true" />
            </button>
          ))}
        </div>
        <button
          type="button"
          aria-label="收起建议"
          onClick={onDismiss}
          className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-muted transition-colors hover:bg-ground hover:text-text"
        >
          <X size={13} />
        </button>
      </div>
    </div>
  );
}
