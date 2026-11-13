// Domain: shared. Accessible overflow actions for pages and rows.
import { useId, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { ChevronDown, MoreHorizontal } from "lucide-react";

const enabledItems = 'button:not(:disabled), a[href]:not([aria-disabled="true"])';

export function ActionMenu({ label = "更多操作", triggerLabel, children }: { label?: string; triggerLabel?: string; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const [position, setPosition] = useState({ top: 0, left: 0, maxHeight: 320 });
  const trigger = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const focusLast = useRef(false);
  const id = useId();
  useLayoutEffect(() => {
    if (!open || !trigger.current || !menu.current) return;
    const rect = trigger.current.getBoundingClientRect();
    const panel = menu.current;
    const below = window.innerHeight - rect.bottom - 20;
    const above = rect.top - 20;
    const naturalHeight = Math.min(panel.scrollHeight, 360);
    const placeAbove = naturalHeight > below && above > below;
    const maxHeight = Math.max(44, Math.min(360, placeAbove ? above : below));
    const height = Math.min(naturalHeight, maxHeight);
    setPosition({
      top: Math.max(12, placeAbove ? rect.top - height - 8 : rect.bottom + 8),
      left: Math.max(12, Math.min(rect.right - panel.offsetWidth, window.innerWidth - panel.offsetWidth - 12)),
      maxHeight,
    });
    panel.querySelectorAll("button, a").forEach(item => item.setAttribute("role", "menuitem"));
    const items = panel.querySelectorAll<HTMLElement>(enabledItems);
    items[focusLast.current ? items.length - 1 : 0]?.focus({ preventScroll: true });
    const outside = (event: PointerEvent) => {
      if (event.target instanceof Node && !panel.contains(event.target) && !trigger.current?.contains(event.target)) setOpen(false);
    };
    const close = () => setOpen(false);
    const onScroll = (event: Event) => {
      if (!(event.target instanceof Node) || !panel.contains(event.target)) close();
    };
    document.addEventListener("pointerdown", outside);
    window.addEventListener("resize", close);
    window.addEventListener("scroll", onScroll, true);
    return () => {
      document.removeEventListener("pointerdown", outside);
      window.removeEventListener("resize", close);
      window.removeEventListener("scroll", onScroll, true);
    };
  }, [open]);
  function closeWithFocus() { setOpen(false); trigger.current?.focus({ preventScroll: true }); }
  return <>
    <button ref={trigger} type="button" className={`action-menu-trigger${triggerLabel ? " action-menu-trigger-labeled" : ""}`} aria-label={label} title={label} aria-expanded={open} aria-haspopup="menu" aria-controls={open ? id : undefined}
      onClick={() => { focusLast.current = false; setOpen(value => !value); }}
      onKeyDown={event => {
        if (event.key === "ArrowDown" || event.key === "ArrowUp") {
          event.preventDefault(); focusLast.current = event.key === "ArrowUp"; setOpen(true);
        }
      }}>
      {triggerLabel ? <>{triggerLabel}<ChevronDown size={16} aria-hidden="true" /></> : <MoreHorizontal size={20} aria-hidden="true" />}
    </button>
    {open && createPortal(<div ref={menu} id={id} role="menu" aria-label={label} className="action-menu-panel" style={position}
      onBlur={event => { if (event.relatedTarget && !event.currentTarget.contains(event.relatedTarget)) setOpen(false); }}
      onClick={event => {
        const control = event.target instanceof Element ? event.target.closest("button, a") : null;
        if (control && !control.matches(':disabled, [aria-disabled="true"]')) closeWithFocus();
      }}
      onKeyDown={event => {
        if (event.key === "Escape") { event.preventDefault(); event.stopPropagation(); closeWithFocus(); }
        if (event.key === "Tab") { closeWithFocus(); }
        if (["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) {
          event.preventDefault();
          const items = Array.from(menu.current!.querySelectorAll<HTMLElement>(enabledItems));
          const current = items.indexOf(document.activeElement as HTMLElement);
          const index = event.key === "Home" ? 0 : event.key === "End" ? items.length - 1 : (current + (event.key === "ArrowDown" ? 1 : -1) + items.length) % items.length;
          items[index]?.focus();
        }
      }}>{children}</div>, document.body)}
  </>;
}
