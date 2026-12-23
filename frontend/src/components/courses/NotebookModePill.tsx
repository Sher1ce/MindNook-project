import { ArrowLeftRight, BookOpen, FolderKanban } from "lucide-react";
import type { NotebookMode } from "../../api/types";

interface NotebookModePillProps {
  mode: NotebookMode;
  saving?: boolean;
  onToggle: (nextMode: NotebookMode) => void;
}

/**
 * 笔记本模式轻胶囊（系统学习 / 资料梳理），点击一键切换。
 */
export function NotebookModePill({ mode, saving = false, onToggle }: NotebookModePillProps) {
  const isStudy = mode === "study";
  const nextMode: NotebookMode = isStudy ? "project" : "study";
  const label = isStudy ? "系统学习" : "资料梳理";
  const nextLabel = isStudy ? "资料梳理" : "系统学习";
  const Icon = isStudy ? BookOpen : FolderKanban;

  return (
    <button
      type="button"
      disabled={saving}
      onClick={() => onToggle(nextMode)}
      title={`当前为「${label}」模式，点击切换为「${nextLabel}」`}
      aria-label={`当前为${label}模式，点击切换为${nextLabel}`}
      className={`inline-flex h-6 items-center gap-1.5 rounded-full px-2.5 text-[11px] font-medium transition-colors disabled:opacity-60 ${
        isStudy
          ? "bg-accent-soft text-accent hover:bg-accent/15"
          : "bg-jade-soft text-jade hover:bg-jade/15"
      }`}
    >
      <Icon size={12} aria-hidden="true" />
      <span>{label}</span>
      <ArrowLeftRight size={10} className="opacity-70" aria-hidden="true" />
    </button>
  );
}
