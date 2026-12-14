import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Lightbulb, X } from "lucide-react";
import { api } from "../../api/client";
import type { AssistantHint } from "../../api/types";
import { actionLink, takeHints } from "../../utils/assistantView";

/**
 * 首页主动提醒（Q9）：非模态卡片，最多 3 条，每条「现在处理 / 稍后」。
 * 每次进入首页只取一次（不轮询）；设置里关掉开关后连请求都不发。
 */
const DISMISSED_HINTS_KEY = "mindnook.dismissed_hints.v1";

function loadDismissedHints(): string[] {
  try {
    const raw = JSON.parse(sessionStorage.getItem(DISMISSED_HINTS_KEY) ?? "[]");
    return Array.isArray(raw) ? raw.filter((item): item is string => typeof item === "string") : [];
  } catch {
    return [];
  }
}

export function AssistantHints() {
  const [hints, setHints] = useState<AssistantHint[]>([]);
  const [dismissed, setDismissed] = useState<string[]>(loadDismissedHints);
  const [ready, setReady] = useState(false);

  const dismissHint = (key: string) => {
    setDismissed((old) => {
      const next = old.includes(key) ? old : [...old, key];
      try { sessionStorage.setItem(DISMISSED_HINTS_KEY, JSON.stringify(next)); } catch { /* ignore */ }
      return next;
    });
  };

  useEffect(() => {
    let live = true;
    void api.assistantSettings()
      .then((settings) => {
        if (!live) return;
        // 关闭「AI 主动提醒」后既不展示也不请求 hints。
        if (!settings.ai_proactive_hints) return null;
        return api.assistantHints();
      })
      .then((data) => {
        if (!live || !data) return;
        setHints(takeHints(data.hints));
      })
      .catch(() => { /* 提醒不是主流程：失败静默，不打断首页 */ })
      .finally(() => { if (live) setReady(true); });
    return () => { live = false; };
  }, []);

  const visible = hints.filter((hint) => !dismissed.includes(hint.kind + hint.title));
  if (!ready || visible.length === 0) return null;

  return (
    <section aria-labelledby="assistant-hints-title" className="mb-6">
      <div className="mb-2 flex items-baseline justify-between gap-2">
        <h2 id="assistant-hints-title" className="flex items-center gap-2 text-lg font-semibold text-text">
          <Lightbulb size={17} aria-hidden="true" className="text-muted" />AI 提醒
        </h2>
        <span className="num text-[13px] text-muted">{visible.length} 条</span>
      </div>
      <ul className="min-w-0 space-y-2">
        {visible.map((hint) => {
          const key = hint.kind + hint.title;
          const primary = hint.actions[0];
          const link = primary ? actionLink(primary) : null;
          return (
            <li key={key} className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-2 rounded-panel border border-line bg-ground px-4 py-3">
              <div className="min-w-0 flex-1">
                <p className="break-words text-sm font-medium text-text">{hint.title}</p>
                <p className="mt-0.5 break-words text-[13px] leading-6 text-muted">{hint.detail}</p>
              </div>
              <div className="flex shrink-0 items-center gap-2">
                {link && (
                  <Link to={link.href}
                    className="inline-flex min-h-11 items-center rounded-control border border-line bg-ground px-3 text-[13px] font-medium text-accent hover:border-control">
                    现在处理
                  </Link>
                )}
                <button type="button" onClick={() => dismissHint(key)}
                  className="inline-flex min-h-11 items-center gap-1 rounded-control px-2 text-[13px] text-muted hover:bg-surface">
                  <X size={14} aria-hidden="true" />稍后
                </button>
              </div>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
