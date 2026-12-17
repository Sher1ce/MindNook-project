import { useCallback, useEffect, useRef, useState } from "react";
import { Archive, ArchiveRestore, Pencil, Pin, PinOff, Trash2 } from "lucide-react";
import type { ChatSession } from "../../api/types";

function readIds(key: string): string[] {
  try {
    const raw = JSON.parse(localStorage.getItem(key) ?? "[]");
    return Array.isArray(raw) ? raw.filter((v): v is string => typeof v === "string") : [];
  } catch {
    return [];
  }
}

export function useSessionPrefs(userKey: string) {
  const archiveKey = `ai_learner_archived_sessions_v1:${userKey}`;
  const pinKey = `ai_learner_pinned_sessions_v1:${userKey}`;
  const [archivedIds, setArchivedIds] = useState<string[]>(() => readIds(archiveKey));
  const [pinnedIds, setPinnedIds] = useState<string[]>(() => readIds(pinKey));

  const toggleArchive = useCallback((id: string) => {
    setArchivedIds((prev) => {
      const next = prev.includes(id) ? prev.filter((item) => item !== id) : [id, ...prev];
      try { localStorage.setItem(archiveKey, JSON.stringify(next)); } catch { /* ignore */ }
      return next;
    });
  }, [archiveKey]);

  const setArchivedBatch = useCallback((ids: string[], archived: boolean) => {
    if (!ids.length) return;
    setArchivedIds((prev) => {
      const idSet = new Set(ids);
      const next = archived
        ? [...ids.filter((id) => !prev.includes(id)), ...prev]
        : prev.filter((item) => !idSet.has(item));
      try { localStorage.setItem(archiveKey, JSON.stringify(next)); } catch { /* ignore */ }
      return next;
    });
  }, [archiveKey]);

  const togglePin = useCallback((id: string) => {
    setPinnedIds((prev) => {
      const next = prev.includes(id) ? prev.filter((item) => item !== id) : [id, ...prev];
      try { localStorage.setItem(pinKey, JSON.stringify(next)); } catch { /* ignore */ }
      return next;
    });
  }, [pinKey]);

  return {
    archivedSet: new Set(archivedIds),
    pinnedSet: new Set(pinnedIds),
    toggleArchive,
    setArchivedBatch,
    togglePin,
  };
}

export type SessionMenuState = {
  session: ChatSession;
  x: number;
  y: number;
};

export function SessionContextMenu({
  menu,
  pinned,
  archived,
  onClose,
  onPin,
  onRename,
  onArchive,
  onDelete,
}: {
  menu: SessionMenuState;
  pinned: boolean;
  archived: boolean;
  onClose: () => void;
  onPin: () => void;
  onRename: () => void;
  onArchive: () => void;
  onDelete: () => void;
}) {
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const onPointerDown = (event: PointerEvent) => {
      if (event.target instanceof Node && !ref.current?.contains(event.target)) onClose();
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") { event.preventDefault(); onClose(); return; }
      const k = event.key.toLowerCase();
      if (k === "p") { event.preventDefault(); onPin(); onClose(); }
      else if (k === "r") { event.preventDefault(); onRename(); onClose(); }
      else if (k === "a") { event.preventDefault(); onArchive(); onClose(); }
      else if (event.key === "Delete" || event.key === "Backspace") { event.preventDefault(); onDelete(); onClose(); }
    };
    document.addEventListener("pointerdown", onPointerDown, true);
    document.addEventListener("keydown", onKeyDown, true);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown, true);
      document.removeEventListener("keydown", onKeyDown, true);
    };
  }, [onArchive, onClose, onDelete, onPin, onRename]);

  const left = Math.min(menu.x, Math.max(8, window.innerWidth - 200));
  const top = Math.min(menu.y, Math.max(8, window.innerHeight - 180));
  const itemClass = "flex w-full items-center justify-between gap-4 rounded-control px-2.5 py-1.5 text-[13px] text-text hover:bg-surface";

  return (
    <div
      ref={ref}
      role="menu"
      aria-label={`会话 ${menu.session.title} 操作菜单`}
      style={{ left, top }}
      className="fixed z-50 w-48 rounded-panel border border-line bg-ground p-1 shadow-float"
    >
      <button type="button" role="menuitem" className={itemClass} onClick={() => { onPin(); onClose(); }}>
        <span className="flex items-center gap-2">
          {pinned ? <PinOff size={13} aria-hidden="true" /> : <Pin size={13} aria-hidden="true" />}
          <span>{pinned ? "取消置顶" : "置顶"}</span>
        </span>
        <kbd className="text-[11px] text-muted">P</kbd>
      </button>
      <button type="button" role="menuitem" className={itemClass} onClick={() => { onRename(); onClose(); }}>
        <span className="flex items-center gap-2">
          <Pencil size={13} aria-hidden="true" />
          <span>重命名</span>
        </span>
        <kbd className="text-[11px] text-muted">R</kbd>
      </button>
      <button type="button" role="menuitem" className={itemClass} onClick={() => { onArchive(); onClose(); }}>
        <span className="flex items-center gap-2">
          {archived ? <ArchiveRestore size={13} aria-hidden="true" /> : <Archive size={13} aria-hidden="true" />}
          <span>{archived ? "移出归档" : "归档"}</span>
        </span>
        <kbd className="text-[11px] text-muted">A</kbd>
      </button>
      <div className="my-1 border-t border-line" role="separator" />
      <button
        type="button"
        role="menuitem"
        className="flex w-full items-center justify-between gap-4 rounded-control px-2.5 py-1.5 text-[13px] text-negative hover:bg-surface"
        onClick={() => { onDelete(); onClose(); }}
      >
        <span className="flex items-center gap-2">
          <Trash2 size={13} aria-hidden="true" />
          <span>删除</span>
        </span>
        <kbd className="text-[11px] text-negative/80">Del</kbd>
      </button>
    </div>
  );
}
