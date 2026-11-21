import { useEffect, useRef, useState, type ReactNode } from "react";
import { Link, NavLink, useLocation } from "react-router-dom";
import { Archive, Brain, Flame, FolderOpen, Home, GraduationCap, BookMarked, MessagesSquare, ClipboardList, Wrench, FileText, Layers, Package, ChevronDown, Settings, Menu, X, Search } from "lucide-react";
import type { Health } from "../api/types";

// 主导航与工具分组；卡片、考试救急、好题库等仍可通过 /practice 的 Tab 或原路径访问。
const groups = [
  { label: "导航", links: [
    ["/", "首页", Home], ["/library", "资料库", FolderOpen], ["/subjects", "学习", GraduationCap],
    ["/practice", "练习", ClipboardList],
    ["/knowledge/heatmap", "掌握热力图", Flame], ["/memories", "记忆库", Brain], ["/english", "英语", BookMarked],
    ["/chat", "对话", MessagesSquare],
  ] },
  { label: "工具", links: [
    ["/tools", "识图", Wrench],
  ] },
] as const;

const researchLinks = [
  ["/papers", "论文分析", FileText],
  ["/papers/compare", "多篇对比", Layers],
  ["/papers?packs=1", "知识包", Package],
] as const;

/** 不在侧栏、但仍可直接访问的页面标题（移动端顶栏用）。 */
const pageTitles: Record<string, string> = {
  "/cards": "学习卡片", "/knowledge": "知识点", "/courses": "课程", "/ocr": "识图",
  "/today": "今日任务", "/quiz": "自测", "/review": "错题本", "/good-questions": "好题库", "/cram": "考试救急",
};

type NavigationProps = { health: Health | null; checked: boolean; onSearch: () => void };

function Navigation({ health, checked, onSearch, mobile = false, onNavigate, closeButton }: NavigationProps & { mobile?: boolean; onNavigate?: () => void; closeButton?: ReactNode }) {
  const { pathname, search } = useLocation();
  const [researchOpen, setResearchOpen] = useState(true);
  const researchId = mobile ? "mobile-research-navigation" : "research-navigation";
  const packs = pathname === "/papers" && new URLSearchParams(search).get("packs") === "1";
  const version = health?.version ?? "Beta 1.22";
  const status = !checked ? "检测中…" : health?.status === "ok" ? "后端服务正常" : "后端不可用";
  const linkClass = `nav-link flex ${mobile ? "h-11" : "h-8"} items-center gap-2.5 rounded-row border-2 border-transparent px-3 text-sm transition-[background-color,border-color,color] duration-150 `;
  const labelClass = mobile ? "" : "hidden lg:inline";

  return (
    <div className={mobile ? "flex h-full min-h-0 flex-col bg-ground" : "flex h-full flex-col"}>
      <div className={`flex shrink-0 items-center ${mobile ? "justify-between px-4" : "justify-center lg:justify-start"}`}>
      <NavLink to="/" onClick={onNavigate} aria-label="AI-learner 首页" className={`flex min-h-24 shrink-0 items-center gap-3 ${mobile ? "px-3" : "px-2 lg:px-5"}`}>
        <img src="/icon.svg" alt="" aria-hidden="true" width={30} height={30} className="shrink-0 rounded-[9px]" />
        <div className={mobile ? "min-w-0" : "hidden min-w-0 lg:block"}>
          <p className="text-base font-medium text-text">AI-learner</p>
          <p className="mt-0.5 text-[13px] text-muted">每天学会一点点</p>
        </div>
      </NavLink>
      {closeButton}
      </div>
      <nav aria-label="主导航" className="min-h-0 flex-1 space-y-6 overflow-y-auto overscroll-contain px-2 py-3 lg:px-4">
        <button type="button" aria-label="全局搜索" title="全局搜索 Ctrl+Shift+K" className={`${linkClass} w-full text-muted hover:bg-surface focus-visible:ring-2 focus-visible:ring-accent`}
          onClick={() => { onNavigate?.(); onSearch(); }}>
          <Search size={16} className="shrink-0" aria-hidden="true" />
          <span className={labelClass}>全局搜索</span>
          <kbd className={mobile ? "hidden" : "ml-auto hidden text-xs lg:inline"}>⌃⇧K</kbd>
        </button>
        {groups.map((group) => (
          <div key={group.label}>
            <p className={`mb-2 px-3 text-[13px] text-muted ${mobile ? "" : "hidden lg:block"}`}>{group.label}</p>
            <div className="space-y-0.5">
              {group.links.map(([to, label, Icon]) => (
                <NavLink key={to} to={to} end={to === "/"} title={label} aria-label={label}
                  className={linkClass} onClick={onNavigate}>
                  <Icon size={16} className="shrink-0" aria-hidden="true" />
                  <span className={labelClass}>{label}</span>
                </NavLink>
              ))}
              {group.label === "工具" && <>
                <button type="button" title="论文研究" aria-label="论文研究" aria-expanded={researchOpen} aria-controls={researchId}
                  onClick={() => setResearchOpen(value => !value)} className={`${linkClass} w-full text-left`}>
                  <FileText size={16} className="shrink-0" aria-hidden="true" />
                  <span className={labelClass}>论文研究</span>
                  <ChevronDown size={14} aria-hidden="true" className={`${mobile ? "" : "hidden lg:block"} ml-auto shrink-0 ${researchOpen ? "" : "-rotate-90"}`} />
                </button>
                {researchOpen && <div id={researchId} className={mobile ? "research-navigation space-y-0.5" : "space-y-0.5 lg:pl-3"}>
                  {researchLinks.map(([to, label, Icon]) => {
                    const selected = to === "/papers?packs=1" ? packs : to === "/papers" ? pathname === to && !packs : pathname === to;
                    return <Link key={to} to={to} title={label} aria-label={label} aria-current={selected ? "page" : undefined}
                      className={`${linkClass}${selected ? " active" : ""}`} onClick={onNavigate}>
                      <Icon size={16} className="shrink-0" aria-hidden="true" /><span className={labelClass}>{label}</span>
                    </Link>;
                  })}
                </div>}
              </>}
            </div>
          </div>
        ))}
      </nav>
      <div className="shrink-0 px-2 pb-4 pt-2 lg:px-4">
        <NavLink to="/notes/archive" title="学习档案" aria-label="学习档案" className={linkClass} onClick={onNavigate}>
          <Archive size={16} className="shrink-0" aria-hidden="true" /><span className={labelClass}>学习档案</span>
        </NavLink>
        <NavLink to="/settings" title="设置" aria-label="设置" className={linkClass} onClick={onNavigate}>
          <Settings size={16} className="shrink-0" aria-hidden="true" />
          <span className={labelClass}>设置</span>
        </NavLink>
        <div className="mt-4 flex items-center gap-2 px-3 text-[13px] text-muted" title={status} role="status">
          <span aria-hidden="true" className={`h-1.5 w-1.5 shrink-0 rounded-full ${!checked ? "bg-muted" : health?.status === "ok" ? "bg-positive" : "bg-negative"}`} />
          <span className={mobile ? "" : "sr-only lg:not-sr-only"}>{status}</span>
        </div>
        <p className={`num mt-1 pl-[26px] text-[13px] text-muted ${mobile ? "" : "hidden lg:block"}`}>{version}</p>
      </div>
    </div>
  );
}

export function Sidebar(props: NavigationProps) {
  const location = useLocation();
  const [open, setOpen] = useState(false);
  const trigger = useRef<HTMLButtonElement>(null);
  const dialog = useRef<HTMLDialogElement>(null);
  const close = useRef<HTMLButtonElement>(null);
  const title = (() => {
    if (location.pathname === "/settings") return "设置";
    if (location.pathname === "/library") return "首页";
    if (location.pathname === "/papers" && new URLSearchParams(location.search).get("packs") === "1") return "知识包";
    if (location.pathname === "/papers/compare") return "论文对比";
    if (location.pathname === "/papers") return "论文分析";
    if (location.pathname.startsWith("/learning/")) return "学习";
    const links = groups.flatMap((group) => [...group.links]);
    const match = links.find(([path]) => (path === "/"
      ? location.pathname === "/"
      : location.pathname === path || location.pathname.startsWith(`${path}/`)));
    return match?.[1] ?? pageTitles[location.pathname] ?? "AI-learner";
  })();

  useEffect(() => { setOpen(false); }, [location.key]);
  useEffect(() => {
    if (!open) return;
    const panel = dialog.current;
    const overflow = document.body.style.overflow;
    const desktop = window.matchMedia("(min-width: 768px)");
    const onResize = () => { if (desktop.matches) setOpen(false); };
    document.body.style.overflow = "hidden";
    panel?.showModal();
    close.current?.focus();
    desktop.addEventListener("change", onResize);
    return () => {
      desktop.removeEventListener("change", onResize);
      panel?.close();
      document.body.style.overflow = overflow;
      trigger.current?.focus({ preventScroll: true });
    };
  }, [open]);

  return <>
    <aside aria-label="应用侧栏" className="fixed inset-y-0 left-0 z-20 hidden w-16 flex-col border-r border-line bg-ground md:flex lg:w-60">
      <Navigation {...props} />
    </aside>
    <header className="app-mobile-header sticky top-0 z-20 flex h-12 items-center gap-2 border-b border-line bg-ground px-2 md:hidden">
      <button ref={trigger} type="button" aria-label="打开菜单" aria-haspopup="dialog" aria-expanded={open} aria-controls="mobile-navigation" onClick={() => setOpen(true)} className="flex h-11 w-11 shrink-0 items-center justify-center rounded-row text-text">
        <Menu size={20} aria-hidden="true" />
      </button>
      <span title={title} className="min-w-0 truncate text-[14px] font-medium">{title}</span>
      <button type="button" aria-label="全局搜索" onClick={props.onSearch} className="ml-auto flex h-11 w-11 shrink-0 items-center justify-center rounded-row text-text focus-visible:ring-2 focus-visible:ring-accent">
        <Search size={20} aria-hidden="true" />
      </button>
    </header>
    {open && <dialog ref={dialog} id="mobile-navigation" aria-label="应用导航" aria-modal="true" className="mobile-navigation m-0 h-dvh max-h-none w-full max-w-none border-0 bg-transparent p-0 text-text backdrop:bg-black/30" onCancel={event => { event.preventDefault(); setOpen(false); }} onClick={event => { if (event.target === event.currentTarget) setOpen(false); }}>
      <div className="h-full w-[calc(100%_-_24px)] animate-panel-in bg-ground pb-[env(safe-area-inset-bottom)]" >
        <Navigation {...props} mobile onNavigate={() => setOpen(false)} closeButton={<button ref={close} type="button" aria-label="关闭菜单" onClick={() => setOpen(false)} className="flex h-11 w-11 shrink-0 items-center justify-center rounded-row text-muted"><X size={20} aria-hidden="true" /></button>} />
      </div>
    </dialog>}
  </>;
}
