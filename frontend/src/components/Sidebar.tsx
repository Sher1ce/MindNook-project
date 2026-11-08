import { useEffect, useRef, useState, type ReactNode } from "react";
import { NavLink, useLocation } from "react-router-dom";
import { Library, GraduationCap, BookOpenCheck, BookOpen, BookMarked, Siren, MessagesSquare, ClipboardList, ScanText, RotateCcw, Layers, Settings, Menu, X, Target } from "lucide-react";
import type { Health } from "../api/types";

const groups = [
  { label: "学习装备", links: [
    ["/", "资料库", Library], ["/subjects", "学科", GraduationCap],
    ["/courses", "课程", BookOpen], ["/knowledge", "知识点", BookOpenCheck],
    ["/english", "英语学习", BookMarked], ["/today", "今日任务", Target],
    ["/review", "错题本", RotateCcw],
  ] },
  { label: "训练场", links: [
    ["/chat", "对话", MessagesSquare], ["/quiz", "自测", ClipboardList],
    ["/ocr", "识图", ScanText], ["/cram", "考试救急", Siren], ["/cards", "卡片", Layers],
  ] },
] as const;

type NavigationProps = { health: Health | null; checked: boolean };

function Navigation({ health, checked, mobile = false, onNavigate, closeButton }: NavigationProps & { mobile?: boolean; onNavigate?: () => void; closeButton?: ReactNode }) {
  const { pathname } = useLocation();
  const version = health?.version ?? "Beta 1.10";
  const status = !checked ? "检测中…" : health?.status === "ok" ? "后端服务正常" : "后端不可用";
  const linkClass = `nav-link flex ${mobile ? "h-11" : "h-8"} items-center gap-2.5 rounded-row border-2 border-transparent px-3 text-sm transition-[background-color,border-color,color] duration-150 `;
  const labelClass = mobile ? "" : "hidden lg:inline";

  return (
    <div className={mobile ? "flex h-full min-h-0 flex-col bg-ground" : "flex h-full flex-col"}>
      <div className={`flex shrink-0 items-center ${mobile ? "justify-between px-4" : "justify-center lg:justify-start"}`}>
      <NavLink to="/" onClick={onNavigate} aria-label="AI-learner 资料库" className={`flex min-h-24 shrink-0 items-center gap-3 ${mobile ? "px-3" : "px-2 lg:px-5"}`}>
        <svg viewBox="0 0 32 36" width="28" height="32" fill="none" stroke="var(--accent)" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" className="shrink-0">
          <path d="M16 30V9C12 5 7 4 3 5v22c5-1 9 0 13 3Z" />
          <path d="M16 9c4-4 9-5 13-4v22c-5-1-9 0-13 3" />
        </svg>
        <div className={mobile ? "min-w-0" : "hidden min-w-0 lg:block"}>
          <p className="text-base font-medium text-text">AI-learner</p>
          <p className="mt-0.5 text-[13px] text-muted">每天学会一点点</p>
        </div>
      </NavLink>
      {closeButton}
      </div>
      <nav aria-label="主导航" className="min-h-0 flex-1 space-y-6 overflow-y-auto overscroll-contain px-2 py-3 lg:px-4">
        {groups.map((group) => (
          <div key={group.label}>
            <p className={`mb-2 px-3 text-[13px] text-muted ${mobile ? "" : "hidden lg:block"}`}>{group.label}</p>
            <div className="space-y-0.5">
              {group.links.map(([to, label, Icon]) => (
                <NavLink key={to} to={to === "/" && pathname === "/library" ? "/library" : to} end={to === "/"} title={label} aria-label={label}
                  className={linkClass} onClick={onNavigate}>
                  <Icon size={16} className="shrink-0" aria-hidden="true" />
                  <span className={labelClass}>{label}</span>
                </NavLink>
              ))}
            </div>
          </div>
        ))}
      </nav>
      <div className="shrink-0 px-2 pb-4 pt-2 lg:px-4">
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
    if (location.pathname === "/library") return "资料库";
    if (location.pathname === "/papers/compare") return "论文对比";
    if (location.pathname === "/papers") return "论文分析";
    const links = groups.flatMap((group) => [...group.links]);
    const match = links.find(([path]) => (path === "/"
      ? location.pathname === "/"
      : location.pathname === path || location.pathname.startsWith(`${path}/`)));
    return match?.[1] ?? "AI-learner";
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
    <header className="sticky top-0 z-20 flex h-12 items-center gap-2 border-b border-line bg-ground px-2 md:hidden">
      <button ref={trigger} type="button" aria-label="打开菜单" aria-haspopup="dialog" aria-expanded={open} aria-controls="mobile-navigation" onClick={() => setOpen(true)} className="flex h-11 w-11 shrink-0 items-center justify-center rounded-row text-text">
        <Menu size={20} aria-hidden="true" />
      </button>
      <span className="min-w-0 truncate text-[14px] font-medium">{title}</span>
    </header>
    {open && <dialog ref={dialog} id="mobile-navigation" aria-label="应用导航" className="mobile-navigation m-0 h-dvh max-h-none w-full max-w-none border-0 bg-transparent p-0 text-text backdrop:bg-black/30" onCancel={event => { event.preventDefault(); setOpen(false); }} onClick={event => { if (event.target === event.currentTarget) setOpen(false); }}>
      <div className="h-full w-[calc(100%_-_24px)] animate-panel-in bg-ground pb-[env(safe-area-inset-bottom)]" >
        <Navigation {...props} mobile onNavigate={() => setOpen(false)} closeButton={<button ref={close} type="button" aria-label="关闭菜单" onClick={() => setOpen(false)} className="flex h-11 w-11 shrink-0 items-center justify-center rounded-row text-muted"><X size={20} aria-hidden="true" /></button>} />
      </div>
    </dialog>}
  </>;
}
