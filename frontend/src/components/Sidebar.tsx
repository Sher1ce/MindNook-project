import { NavLink, useLocation } from "react-router-dom";
import { Library, GraduationCap, BookOpenCheck, BookMarked, Siren, MessagesSquare, ClipboardList, ScanText, RotateCcw, Layers, Settings } from "lucide-react";
import type { Health } from "../api/types";
const links = [
  ["/", "资料库", Library],
  ["/subjects", "学科", GraduationCap],
  ["/knowledge", "知识点", BookOpenCheck],
  ["/english", "英语学习", BookMarked],
  ["/chat", "对话", MessagesSquare],
  ["/quiz", "自测", ClipboardList],
  ["/ocr", "识图", ScanText],
  ["/review", "错题本", RotateCcw],
  ["/cram", "考试救急", Siren],
  ["/cards", "卡片", Layers],
  ["/settings", "设置", Settings],
] as const;
export function Sidebar({ health, checked }: { health: Health | null; checked: boolean }) {
  const { pathname } = useLocation();
  return (
    <aside className="fixed inset-y-0 left-0 flex w-16 flex-col border-r border-slate-200/70 bg-white lg:w-56">
      <div className="border-b border-slate-200/70 px-3 py-5 lg:px-5">
        <div className="flex items-center gap-2 whitespace-nowrap text-lg font-bold">
          <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-indigo-600 text-white"><BookOpenCheck size={22} aria-hidden="true" /></span>
          <span className="hidden lg:inline">AI-learner</span>
        </div>
        <p className="num mt-1 hidden text-xs text-slate-500 lg:block">{health?.version ?? "Beta 1.5"}</p>
      </div>
      <nav className="min-h-0 flex-1 space-y-2 overflow-y-auto px-2 py-5 lg:px-3">
        {links.map(([to, label, Icon]) => (
          <NavLink
            key={to}
            to={to}
            end={to === "/"}
            title={label}
            className={({ isActive }) =>
 `flex items-center gap-2.5 rounded-lg px-3 py-2.5 text-sm transition-colors duration-150 ease-out ${isActive || (to === "/" && pathname === "/library") ? "bg-indigo-50 font-medium text-indigo-700" : "text-slate-500 hover:bg-slate-50"}`
 }
          >
            <Icon size={20} className="shrink-0" />
            <span className="hidden lg:inline">{label}</span>
          </NavLink>
        ))}
      </nav>
      <div
        className="flex items-center gap-2 border-t border-slate-200/70 p-5 text-xs text-slate-500"
        title={health?.status === "ok" ? "后端正常" : checked ? "后端不可用" : "检测中"}
      >
        <span
          className={`h-2 w-2 shrink-0 rounded-full ${!checked ? "bg-slate-400" : health?.status === "ok" ? "bg-emerald-500" : "bg-red-500"}`}
        />
        <span className="hidden lg:inline">{!checked ? "检测中…" : health?.status === "ok" ? "后端服务正常" : "后端不可用"}</span>
      </div>
    </aside>
  );
}
