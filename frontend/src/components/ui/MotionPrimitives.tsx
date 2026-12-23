import {
  useEffect,
  useRef,
  useState,
  type CSSProperties,
  type HTMLAttributes,
  type ReactNode,
} from "react";
import clsx from "clsx";

/**
 * 响应 prefers-reduced-motion 的零依赖 Hook。
 */
export function usePrefersReducedMotion(): boolean {
  const [reduced, setReduced] = useState<boolean>(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
      return false;
    }
    return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  });

  useEffect(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") return;
    const media = window.matchMedia("(prefers-reduced-motion: reduce)");
    const update = () => setReduced(media.matches);
    update();
    media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, []);

  return reduced;
}

export interface AnimatedCollapseProps {
  open: boolean;
  children: ReactNode;
  className?: string;
  innerClassName?: string;
  /** 关闭动画完成后卸载子节点（适合重型抽屉/证据列表），默认 false 保留双向平滑折叠。 */
  unmountOnExit?: boolean;
}

/**
 * 基于 CSS `grid-template-rows: 0fr -> 1fr` + `opacity` 的平滑折叠容器，不直接动画化 height。
 */
export function AnimatedCollapse({
  open,
  children,
  className,
  innerClassName,
  unmountOnExit = false,
}: AnimatedCollapseProps) {
  const reducedMotion = usePrefersReducedMotion();
  const [mounted, setMounted] = useState(open);

  useEffect(() => {
    if (open) {
      setMounted(true);
    } else if (unmountOnExit && reducedMotion) {
      setMounted(false);
    }
  }, [open, unmountOnExit, reducedMotion]);

  if (unmountOnExit && !mounted && !open) {
    return null;
  }

  return (
    <div
      data-open={open ? "true" : "false"}
      aria-hidden={!open}
      onTransitionEnd={(event) => {
        if (unmountOnExit && !open && event.target === event.currentTarget && event.propertyName === "grid-template-rows") {
          setMounted(false);
        }
      }}
      className={clsx("mn-collapse", !open && "pointer-events-none", className)}
    >
      <div className={clsx("mn-collapse-inner", innerClassName)}>
        {children}
      </div>
    </div>
  );
}

export interface StaggerGroupProps extends HTMLAttributes<HTMLElement> {
  children: ReactNode;
  as?: "div" | "ul" | "ol" | "section";
  /** 相邻项错峰间隔（毫秒），默认 32ms。 */
  stepMs?: number;
  /** 错峰最大封顶延迟（毫秒），默认 220ms。 */
  maxDelayMs?: number;
}

/**
 * 零依赖错峰进场容器：借助 CSS `.mn-stagger` 实现子项递增 32ms、封顶 220ms 的轻盈浮现。
 */
export function StaggerGroup({
  children,
  as = "div",
  stepMs = 32,
  maxDelayMs = 220,
  className,
  style,
  ...rest
}: StaggerGroupProps) {
  const Component = as;
  const mergedStyle = {
    ...style,
    "--mn-stagger-step": `${stepMs}ms`,
    "--mn-stagger-max": `${maxDelayMs}ms`,
  } as CSSProperties;

  return (
    <Component className={clsx("mn-stagger", className)} style={mergedStyle} {...rest}>
      {children}
    </Component>
  );
}

export interface CountUpNumberProps {
  value: number;
  durationMs?: number;
  decimals?: number;
  prefix?: string;
  suffix?: string;
  className?: string;
  format?: (value: number) => string;
}

/**
 * 零依赖数字滚动（requestAnimationFrame + tabular-nums），reduced-motion 下直出终值。
 */
export function CountUpNumber({
  value,
  durationMs = 460,
  decimals = 0,
  prefix = "",
  suffix = "",
  className,
  format,
}: CountUpNumberProps) {
  const reducedMotion = usePrefersReducedMotion();
  const safeTarget = Number.isFinite(value) ? value : 0;
  const [display, setDisplay] = useState<number>(() => (reducedMotion || durationMs <= 0 ? safeTarget : 0));
  const previousRef = useRef<number>(reducedMotion || durationMs <= 0 ? safeTarget : 0);

  useEffect(() => {
    if (reducedMotion || durationMs <= 0 || typeof window === "undefined") {
      previousRef.current = safeTarget;
      setDisplay(safeTarget);
      return;
    }

    const from = previousRef.current;
    if (from === safeTarget) {
      setDisplay(safeTarget);
      return;
    }

    let rafId = 0;
    const startTime = performance.now();

    const tick = (now: number) => {
      const elapsed = now - startTime;
      const progress = Math.min(1, elapsed / durationMs);
      // ease-out cubic: quick response, gentle settle
      const eased = 1 - Math.pow(1 - progress, 3);
      const current = from + (safeTarget - from) * eased;
      setDisplay(progress >= 1 ? safeTarget : current);
      if (progress < 1) {
        rafId = window.requestAnimationFrame(tick);
      } else {
        previousRef.current = safeTarget;
      }
    };

    rafId = window.requestAnimationFrame(tick);
    return () => {
      window.cancelAnimationFrame(rafId);
      previousRef.current = safeTarget;
    };
  }, [safeTarget, durationMs, reducedMotion]);

  const rounded = decimals > 0
    ? Number(display.toFixed(decimals))
    : Math.round(display);
  const text = format
    ? format(rounded)
    : decimals > 0
      ? rounded.toFixed(decimals)
      : String(rounded);

  return (
    <span className={clsx("tabular-nums", className)}>
      {prefix}
      {text}
      {suffix}
    </span>
  );
}
