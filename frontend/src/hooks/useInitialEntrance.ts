import { useRef, type CSSProperties, type HTMLAttributes } from "react";

// Capture the first loaded batch only; filtering and refreshes never replay it.
export function useInitialEntrance(ids: string[], ready: boolean) {
  const initial = useRef<string[] | null>(null);
  const finished = useRef(new Set<string>());
  if (ready && initial.current === null) initial.current = ids.slice(0, 6);

  return (id: string): HTMLAttributes<HTMLDivElement> => {
    const index = initial.current?.indexOf(id) ?? -1;
    if (index < 0 || finished.current.has(id)) return {};
    return {
      className: "stagger-enter",
      style: { "--enter-delay": `${index * 60}ms` } as CSSProperties,
      onAnimationEnd: event => {
        if (event.target === event.currentTarget) finished.current.add(id);
      },
    };
  };
}
