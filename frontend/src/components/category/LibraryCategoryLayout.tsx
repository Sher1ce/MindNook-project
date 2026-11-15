import { useEffect, useState, type ReactNode } from "react";
import { FolderTree, PanelLeftOpen } from "lucide-react";
import type { CategoryNode, CategorizedSubject } from "../../api/categories";
import { findCategory } from "../../utils/categories";
import { Button } from "../Button";
import { CategoryTreePanel } from "./CategoryTreePanel";

const COLLAPSE_KEY = "ai-learner.library-tree-collapsed.v1";

function useMinWidth(query: string): boolean {
  const [matches, setMatches] = useState(() => typeof window !== "undefined" && window.matchMedia(query).matches);
  useEffect(() => {
    const media = window.matchMedia(query);
    const sync = () => setMatches(media.matches);
    sync();
    media.addEventListener("change", sync);
    return () => media.removeEventListener("change", sync);
  }, [query]);
  return matches;
}

/** 资料库的主区布局：桌面左侧分类树（可折叠），<1280 收进右侧/底部抽屉。 */
export function LibraryCategoryLayout({
  categories, loading, error, selectedId, subjects, onSelect, onRetry, onChanged, progress, children,
}: {
  categories: CategoryNode[];
  loading: boolean;
  error: string;
  selectedId: string | null;
  subjects: CategorizedSubject[];
  onSelect: (id: string | null) => void;
  onRetry: () => void;
  onChanged: () => void | Promise<void>;
  /** 分类节点 → 掌握度百分比；缺省或缺该节点时不显示徽章。 */
  progress?: Record<string, number>;
  children: ReactNode;
}) {
  const isDesktop = useMinWidth("(min-width: 1280px)");
  const [collapsed, setCollapsed] = useState(() => {
    try { return localStorage.getItem(COLLAPSE_KEY) === "1"; } catch { return false; }
  });
  const [drawer, setDrawer] = useState(false);

  function setTreeCollapsed(next: boolean) {
    setCollapsed(next);
    try { localStorage.setItem(COLLAPSE_KEY, next ? "1" : "0"); } catch { /* 存储不可用时仅本次生效 */ }
  }

  useEffect(() => { if (isDesktop) setDrawer(false); }, [isDesktop]);

  useEffect(() => {
    if (!drawer) return;
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const onKey = (event: KeyboardEvent) => { if (event.key === "Escape") setDrawer(false); };
    document.addEventListener("keydown", onKey);
    return () => {
      document.body.style.overflow = overflow;
      document.removeEventListener("keydown", onKey);
    };
  }, [drawer]);

  const active = findCategory(categories, selectedId);
  const activeName = active?.name ?? "全部资料";
  const panelProps = {
    categories, loading, error, selectedId, subjects, onSelect, onRetry, onChanged, progress,
  };

  return (
    <>
      <div className="library-layout" data-tree={collapsed ? "collapsed" : "expanded"}>
        {isDesktop && (collapsed ? (
          <aside aria-label="分类导航（已收起）" className="min-w-0">
            <div className="sticky top-4 flex h-40 flex-col items-center gap-2 rounded-panel border border-line bg-ground py-3">
              <button type="button" aria-label="展开分类树" title="展开分类树" onClick={() => setTreeCollapsed(false)}
                className="flex h-9 w-9 items-center justify-center rounded-control text-muted hover:bg-surface hover:text-text">
                <PanelLeftOpen size={18} aria-hidden="true" />
              </button>
              <span className="select-none text-[13px] text-muted [writing-mode:vertical-rl]">分类</span>
            </div>
          </aside>
        ) : (
          <aside aria-label="分类导航" className="min-w-0">
            <div className="sticky top-4 flex max-h-[calc(100dvh-2rem)] flex-col rounded-panel border border-line bg-ground p-3">
              <CategoryTreePanel {...panelProps} onCollapse={() => setTreeCollapsed(true)} />
            </div>
          </aside>
        ))}
        <div className="library-main min-w-0">
          {!isDesktop && (
            <button type="button" aria-haspopup="dialog" onClick={() => setDrawer(true)}
              className="mb-4 flex min-h-11 w-full min-w-0 items-center gap-2 rounded-panel border border-line bg-canvas px-4 py-2 text-left hover:bg-surface">
              <FolderTree size={18} className="shrink-0 text-muted" aria-hidden="true" />
              <span className="min-w-0 flex-1 truncate text-sm">分类：{activeName}</span>
              <span className="shrink-0 text-[13px] text-muted">筛选</span>
            </button>
          )}
          {active && (
            <div className="mb-4 flex flex-wrap items-center gap-3 rounded-panel border border-line bg-canvas px-4 py-3">
              <FolderTree size={20} className="shrink-0 text-muted" aria-hidden="true" />
              <div className="min-w-0 flex-1">
                <p className="break-words text-sm font-medium">{active.name}</p>
                <p className="num text-[13px] text-muted">
                  {[
                    active.note,
                    `${active.subject_count ?? 0} 个学科`,
                    `${active.document_count ?? 0} 份资料`,
                    `${active.course_count ?? 0} 门课程`,
                  ].filter(Boolean).join(" · ")}
                </p>
              </div>
              <Button variant="secondary" onClick={() => onSelect(null)}>返回全部</Button>
            </div>
          )}
          {children}
        </div>
      </div>
      {drawer && !isDesktop && (
        <div className="fixed inset-0 z-40 flex items-end justify-center md:items-stretch md:justify-end" role="presentation">
          <div className="absolute inset-0 bg-black/30" onClick={() => setDrawer(false)} aria-hidden="true" />
          <div
            role="dialog"
            aria-modal="true"
            aria-label="分类导航"
            className="relative z-10 flex max-h-[82dvh] w-full flex-col rounded-t-panel border-t border-line bg-ground p-4 shadow-float animate-panel-in md:ml-auto md:h-full md:max-h-none md:w-[340px] md:rounded-l-panel md:rounded-t-none md:border-l md:border-t-0"
          >
            <CategoryTreePanel {...panelProps} focusClose onClose={() => setDrawer(false)} />
          </div>
        </div>
      )}
    </>
  );
}
