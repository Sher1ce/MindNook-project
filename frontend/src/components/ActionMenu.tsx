// Domain: shared ? accessible overflow actions for pages and rows.
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { MoreHorizontal } from "lucide-react";

export function ActionMenu({ label = "更多操作", children }: { label?: string; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const [position, setPosition] = useState({ top: 0, left: 0, maxHeight: 320 });
  const trigger = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const id = useId();
  useEffect(() => {
    if (!open) return;
    const rect = trigger.current!.getBoundingClientRect();
    const maxHeight = Math.min(360, window.innerHeight - 24);
    const top = rect.bottom + 8 + maxHeight > window.innerHeight ? Math.max(12, rect.top - maxHeight - 8) : rect.bottom + 8;
    setPosition({ top, left: Math.max(12, Math.min(rect.right - 232, window.innerWidth - 244)), maxHeight });
    menu.current?.querySelectorAll("button, a").forEach(item => item.setAttribute("role", "menuitem"));
    menu.current?.querySelector<HTMLElement>('button:not(:disabled), a[href], [tabindex="0"]')?.focus();
    const outside = (event: PointerEvent) => {
      if (event.target instanceof Node && !menu.current?.contains(event.target) && !trigger.current?.contains(event.target)) setOpen(false);
    };
    const close = () => setOpen(false);
    document.addEventListener("pointerdown", outside);
    window.addEventListener("resize", close);
    return () => { document.removeEventListener("pointerdown", outside); window.removeEventListener("resize", close); };
  }, [open]);
  function closeWithFocus() { setOpen(false); trigger.current?.focus(); }
  return <>
    <button ref={trigger} type="button" className="action-menu-trigger" aria-label={label} title={label} aria-expanded={open} aria-haspopup="menu" aria-controls={open ? id : undefined} onClick={() => setOpen(value => !value)}><MoreHorizontal size={20} aria-hidden="true" /></button>
    {open && createPortal(<div ref={menu} id={id} role="menu" aria-label={label} className="action-menu-panel" style={position}
      onBlur={event => { if (!event.currentTarget.contains(event.relatedTarget)) setOpen(false); }}
      onClick={event => { if (event.target instanceof Element && event.target.closest("button, a")) closeWithFocus(); }}
      onKeyDown={event => {
        if (event.key === "Escape") { event.preventDefault(); closeWithFocus(); }
        if (["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) {
          event.preventDefault();
          const items = Array.from(menu.current!.querySelectorAll<HTMLElement>('button:not(:disabled), a[href], [tabindex="0"]'));
          const current = items.indexOf(document.activeElement as HTMLElement);
          const index = event.key === "Home" ? 0 : event.key === "End" ? items.length - 1 : (current + (event.key === "ArrowDown" ? 1 : -1) + items.length) % items.length;
          items[index]?.focus();
        }
      }}>{children}</div>, document.body)}
  </>;
}
