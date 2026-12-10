import { useEffect, useMemo, useState, type RefObject } from "react";
import type { ChatMessage } from "../../api/types";

const MAX_MARKS = 30;

export function ChatMessageMinimap({ messages, pendingUser, scrollRef }: {
  messages: readonly ChatMessage[];
  pendingUser?: ChatMessage;
  scrollRef: RefObject<HTMLDivElement>;
}) {
  const [active, setActive] = useState<string>();
  const marks = useMemo(() => {
    const users = messages.filter((message) => message.role === "user");
    if (pendingUser) users.push(pendingUser);
    if (users.length < 3) return [];
    const count = Math.min(users.length, MAX_MARKS);
    return Array.from({ length: count }, (_, index) => {
      const turn = Math.round(index * (users.length - 1) / (count - 1));
      const { id, content } = users[turn];
      const firstLine = content.trim().split(/\r?\n/, 1)[0] || "图片问题";
      const summary = firstLine.length > 120 ? `${firstLine.slice(0, 120)}…` : firstLine;
      return { id: `chat-message-${id}`, turn: turn + 1, summary };
    });
  }, [messages, pendingUser]);

  useEffect(() => {
    const root = scrollRef.current;
    if (!root || marks.length === 0) return;
    const targets = marks.flatMap(({ id }) => {
      const target = document.getElementById(id);
      return target && root.contains(target) ? [target] : [];
    });
    let frame = 0;
    let lastActive: string | undefined;
    const sync = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        const readingLine = root.getBoundingClientRect().top + 48;
        let first = 0;
        let last = targets.length - 1;
        while (first < last) {
          const middle = Math.ceil((first + last) / 2);
          if (targets[middle].getBoundingClientRect().top <= readingLine) first = middle;
          else last = middle - 1;
        }
        const id = targets[first]?.id;
        if (id !== lastActive) {
          lastActive = id;
          setActive(id);
        }
      });
    };
    const observer = new IntersectionObserver(sync, { root });
    targets.forEach((target) => observer.observe(target));
    // Scroll events also handle jumps past turns with no anchor left in view.
    root.addEventListener("scroll", sync, { passive: true });
    sync();
    return () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
      root.removeEventListener("scroll", sync);
    };
  }, [marks, scrollRef]);

  if (!marks.length) return null;
  return (
    <nav aria-label="消息时间轴" className="pointer-events-none absolute inset-y-3 left-0 z-[2] flex w-6 items-center">
      <ol className="flex h-full max-h-[22.5rem] w-full flex-col justify-center">
        {marks.map(({ id, turn, summary }) => (
          <li key={id} className="group relative min-h-0 max-h-3 flex-1">
            <button
              type="button"
              aria-label={`第 ${turn} 轮：${summary}`}
              aria-current={id === active ? "location" : undefined}
              onClick={() => {
                const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
                document.getElementById(id)?.scrollIntoView({ behavior: reducedMotion ? "instant" : "smooth", block: "start" });
              }}
              className="pointer-events-auto flex h-full w-full items-center justify-center rounded-control text-muted outline-offset-[-2px] aria-[current=location]:text-accent group-hover:text-accent"
            >
              <span className={`h-0.5 rounded-full bg-current ${id === active ? "w-3" : "w-2 opacity-60"}`} aria-hidden="true" />
            </button>
            <span aria-hidden="true" className="pointer-events-none absolute left-full top-1/2 hidden max-w-56 -translate-y-1/2 truncate rounded-control border border-line bg-ground px-2 py-1 text-[13px] text-text shadow-float group-hover:block group-focus-within:block">
              {summary}
            </span>
          </li>
        ))}
      </ol>
    </nav>
  );
}
