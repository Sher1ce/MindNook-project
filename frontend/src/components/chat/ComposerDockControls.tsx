import { useEffect, useId, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { ChevronDown } from "lucide-react";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { uiSpring } from "./motion";

export const attachmentPill =
  "editorial-press inline-flex h-7 shrink-0 items-center gap-1 whitespace-nowrap rounded-[6px] px-2 text-[12px] font-medium transition-colors disabled:opacity-50";

export function DockPopover({ label, icon, active = false, disabled, children }: {
  label: string;
  icon?: ReactNode;
  active?: boolean;
  disabled: boolean;
  children: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const reduceMotion = useReducedMotion();
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const panelId = useId();

  useLayoutEffect(() => {
    const anchor = root.current;
    const popover = panel.current;
    const composer = anchor?.closest(".agent-composer");
    if (!open || !anchor || !popover || !composer) return;

    const align = () => {
      const right = Math.min(composer.getBoundingClientRect().right, document.documentElement.clientWidth);
      const left = anchor.getBoundingClientRect().left;
      const width = popover.getBoundingClientRect().width;
      popover.style.setProperty("--agent-dock-offset", `${Math.min(0, right - left - width)}px`);
    };

    align();
    const resize = new ResizeObserver(align);
    resize.observe(composer);
    resize.observe(anchor);
    return () => resize.disconnect();
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const clickOutside = (event: PointerEvent) => {
      if (event.target instanceof Node && !root.current?.contains(event.target)) setOpen(false);
    };
    document.addEventListener("pointerdown", clickOutside);
    return () => document.removeEventListener("pointerdown", clickOutside);
  }, [open]);

  return (
    <div
      ref={root}
      className="relative shrink-0"
      onKeyDown={(event) => {
        if (!open) return;
        if (event.key === "Tab") {
          requestAnimationFrame(() => {
            if (!root.current?.contains(document.activeElement)) setOpen(false);
          });
        } else if (event.key === "Escape") {
          event.stopPropagation();
          setOpen(false);
          trigger.current?.focus();
        }
      }}
    >
      <button
        type="button"
        ref={trigger}
        aria-expanded={open}
        aria-controls={open ? panelId : undefined}
        disabled={disabled}
        title={label}
        className={`${attachmentPill} max-w-full aria-expanded:bg-[var(--sidebar-active)] ${
          active
            ? "agent-context-active bg-[var(--sidebar-active)] text-[var(--sidebar-active-text)]"
            : "text-muted hover:bg-surface hover:text-text"
        }`}
        onClick={() => setOpen((value) => !value)}
      >
        {icon}
        <span className="truncate">{label}</span>
        <ChevronDown size={11} aria-hidden="true" className="shrink-0 opacity-70" />
      </button>
      <AnimatePresence>
        {open && (
          <motion.div
            ref={panel}
            id={panelId}
            className="agent-dock-popover rounded-panel border border-line bg-ground p-3 text-text shadow-float"
            initial={{ opacity: 0, y: reduceMotion ? 0 : 4 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: reduceMotion ? 0 : 4, pointerEvents: "none" }}
            transition={uiSpring}
          >
            {children}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

export function DockChoices<T extends string>({ title, value, choices, onChange, segmented = false }: {
  title: string;
  value: T;
  choices: readonly { value: T; label: string }[];
  onChange: (value: T) => void;
  segmented?: boolean;
}) {
  const name = useId();
  return (
    <fieldset className="min-w-0">
      <legend className="mb-1.5 text-[12px] font-medium text-muted">{title}</legend>
      <div className={segmented ? "flex gap-1 rounded-control bg-surface p-1" : "flex flex-wrap gap-1"}>
        {choices.map((option) => (
          <label key={option.value} className={segmented ? "min-w-0 flex-1 cursor-pointer" : "cursor-pointer"}>
            <input
              type="radio"
              name={name}
              value={option.value}
              checked={value === option.value}
              onChange={() => onChange(option.value)}
              className="peer sr-only"
            />
            <span
              className={
                segmented
                  ? "flex min-h-7 items-center justify-center whitespace-nowrap rounded-control border border-transparent px-2 text-[12px] font-medium text-muted transition-colors hover:text-text peer-checked:border-line peer-checked:bg-ground peer-checked:text-text peer-checked:shadow-sm peer-focus-visible:outline peer-focus-visible:outline-accent"
                  : "flex min-h-8 items-center rounded-control px-2 text-[13px] hover:bg-surface peer-checked:bg-[var(--sidebar-active)] peer-checked:text-[var(--sidebar-active-text)] peer-focus-visible:outline peer-focus-visible:outline-accent"
              }
            >
              {option.label}
            </span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}
