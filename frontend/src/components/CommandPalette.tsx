import { useEffect, useId, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { BookOpen, CornerDownLeft, FileText, GraduationCap, History, ListChecks, MessageSquare, Search, X } from "lucide-react";
import { api } from "../api/client";
import type { SearchResult, SearchType } from "../api/types";
import { formatLearningTime } from "../utils/learning";
import { Button } from "./Button";
import { Skeleton } from "./Skeleton";

const groups = [
  { type: "documents", label: "资料", icon: FileText },
  { type: "knowledge", label: "知识点", icon: BookOpen },
  { type: "quiz", label: "题目", icon: ListChecks },
  { type: "courses", label: "课程", icon: GraduationCap },
  { type: "events", label: "记录", icon: History },
  { type: "chat", label: "对话", icon: MessageSquare },
] satisfies { type: SearchType; label: string; icon: typeof Search }[];

const historyKey = "study-agent.search-history";

function readHistory(): string[] {
  try {
    const stored: unknown = JSON.parse(localStorage.getItem(historyKey) ?? "[]");
    return Array.isArray(stored)
      ? [...new Set(stored.filter((value): value is string => typeof value === "string").map((value) => value.trim()).filter(Boolean))].slice(0, 8)
      : [];
  } catch {
    return [];
  }
}

function resultPath(result: SearchResult): string {
  const id = encodeURIComponent(result.id);
  const subject = encodeURIComponent(result.subject_id ?? "");
  switch (result.type) {
    case "documents": return `/library?document=${id}`;
    case "knowledge": return `/knowledge?subject=${subject}&kp=${id}`;
    case "quiz": return `/practice?tab=quiz&quiz=${encodeURIComponent(result.quiz_id ?? "")}&question=${id}`;
    case "courses": return `/courses/${id}`;
    case "events": return result.subject_id ? `/subjects/${subject}?tab=records` : "/subjects";
    case "chat": return `/chat?session=${encodeURIComponent(result.session_id ?? "")}`;
  }
}

export function CommandPalette({ onClose, focusRequest = 0, showHelp = false }: {
  onClose: () => void; focusRequest?: number; showHelp?: boolean;
}) {
  const navigate = useNavigate();
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<SearchResult[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const [selected, setSelected] = useState(0);
  const [history, setHistory] = useState(readHistory);
  const [filter, setFilter] = useState<SearchType | "all">("all");
  const [helpOpen, setHelpOpen] = useState(showHelp);
  const listId = useId();
  const list = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const ordered = groups.flatMap((group) => results.filter((result) => result.type === group.type && (filter === "all" || filter === result.type)));
  const trimmed = query.trim();
  const itemCount = trimmed ? ordered.length : history.length;

  useEffect(() => {
    const dialog = dialogRef.current;
    const previous = document.activeElement;
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    dialog?.showModal();
    return () => {
      dialog?.close();
      document.body.style.overflow = overflow;
      if (previous instanceof HTMLElement && previous.isConnected) previous.focus({ preventScroll: true });
    };
  }, []);

  useEffect(() => {
    setHelpOpen(showHelp);
    if (!showHelp) input.current?.focus();
  }, [focusRequest, showHelp]);

  useEffect(() => {
    try { localStorage.setItem(historyKey, JSON.stringify(history)); } catch { /* ignore */ }
  }, [history]);

  useEffect(() => {
    const controller = new AbortController();
    setResults([]);
    setSelected(0);
    setError("");
    setLoading(!!trimmed);
    if (!trimmed) return () => controller.abort();
    const timer = setTimeout(() => {
      void api.search(trimmed, controller.signal)
        .then((data) => {
          if (controller.signal.aborted) return;
          setResults(data.results);
          setHistory((previous) => [trimmed, ...previous.filter((value) => value !== trimmed)].slice(0, 8));
        })
        .catch((cause) => {
          if (!controller.signal.aborted) setError(cause instanceof Error ? cause.message : "搜索失败，请重试。");
        })
        .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    }, 250);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [trimmed, retry]);

  useEffect(() => {
    list.current?.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: "nearest" });
  }, [selected, trimmed, filter]);

  useEffect(() => { setSelected(0); }, [filter]);

  function searchAgain(value: string) {
    setFilter("all");
    setSelected(0);
    setQuery(value);
    input.current?.focus();
  }

  function open(result: SearchResult) {
    onClose();
    navigate(resultPath(result));
  }

  return (
    <dialog
      ref={dialogRef}
      aria-label="全局搜索"
      aria-modal="true"
      onCancel={(event) => { event.preventDefault(); onClose(); }}
      onClick={(event) => { if (event.target === event.currentTarget) onClose(); }}
      className="mx-auto mt-[8vh] w-[min(640px,92vw)] overflow-hidden rounded-panel border border-line bg-ground p-0 text-text shadow-float animate-panel-in backdrop:bg-black/35"
    >
      {/* 顶部无边框 Spotlight 搜索输入栏 */}
      <div className="flex items-center gap-3 border-b border-line px-4 py-3">
        <Search size={18} aria-hidden="true" className="shrink-0 text-muted" />
        <input
          ref={input}
          autoFocus
          role="combobox"
          aria-label="搜索全部学习内容"
          aria-autocomplete="list"
          aria-expanded={itemCount > 0}
          aria-controls={listId}
          aria-activedescendant={selected < itemCount ? `${listId}-${selected}` : undefined}
          value={query}
          placeholder="搜索资料、知识点、课程、题目或对话…"
          className="h-8 w-full min-w-0 border-0 bg-transparent px-0 text-[15px] text-text placeholder:text-muted/70 focus:outline-none"
          onChange={(event) => { setSelected(0); setQuery(event.target.value); setHelpOpen(false); }}
          onKeyDown={(event) => {
            if (event.nativeEvent.isComposing) return;
            if (event.key === "?" && !trimmed) {
              event.preventDefault();
              setHelpOpen((v) => !v);
            }
            if ((event.key === "ArrowDown" || event.key === "ArrowUp") && itemCount) {
              event.preventDefault();
              setSelected((index) => (index + (event.key === "ArrowDown" ? 1 : -1) + itemCount) % itemCount);
            }
            if (event.key === "Enter" && itemCount) {
              event.preventDefault();
              if (trimmed && ordered[selected]) open(ordered[selected]);
              else if (!trimmed && history[selected]) searchAgain(history[selected]);
            }
          }}
        />
        {query && (
          <button
            type="button"
            aria-label="清空搜索"
            onClick={() => { setQuery(""); input.current?.focus(); }}
            className="flex h-7 w-7 shrink-0 items-center justify-center rounded-row text-muted hover:bg-surface hover:text-text"
          >
            <X size={15} />
          </button>
        )}
        <button
          type="button"
          onClick={onClose}
          className="shrink-0 rounded-control border border-line bg-surface px-2 py-0.5 text-[11px] font-medium text-muted hover:text-text"
        >
          Esc
        </button>
      </div>

      {/* 紧凑单行类型筛选 */}
      {!helpOpen && (
        <div role="group" aria-label="结果类型筛选" className="flex items-center gap-1 overflow-x-auto border-b border-line px-3 py-1.5">
          {[{ type: "all", label: "全部" }, ...groups].map(({ type, label }) => {
            const active = filter === type;
            return (
              <button
                key={type}
                type="button"
                aria-pressed={active}
                onClick={() => { setSelected(0); setFilter(type as SearchType | "all"); }}
                className={`shrink-0 rounded-control px-2.5 py-1 text-xs font-medium transition-colors ${
                  active ? "bg-accent text-accent-ink" : "text-muted hover:bg-surface hover:text-text"
                }`}
              >
                {label}
              </button>
            );
          })}
          {trimmed && !loading && !error && (
            <span className="ml-auto shrink-0 pr-1 text-[11px] text-muted" role="status" aria-live="polite">
              {ordered.length} 条结果
            </span>
          )}
        </div>
      )}

      {/* 内容区 */}
      {helpOpen ? (
        <div className="space-y-2.5 p-4 text-sm">
          <div className="flex items-center justify-between">
            <span className="font-medium text-text">快捷键</span>
            <button type="button" onClick={() => { setHelpOpen(false); input.current?.focus(); }} className="text-xs text-accent hover:underline">
              返回搜索
            </button>
          </div>
          <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
            {[
              ["Ctrl + K", "打开全局搜索"],
              ["Ctrl + J", "打开随手问 AI"],
              ["↑ / ↓", "上下切换结果"],
              ["Enter", "打开选中项"],
              ["Esc", "关闭搜索"],
            ].map(([k, desc]) => (
              <div key={k} className="flex items-center justify-between rounded-row border border-line bg-surface/50 px-3 py-2 text-xs">
                <span className="text-muted">{desc}</span>
                <kbd className="rounded border border-line bg-ground px-1.5 py-0.5 font-mono text-[11px] text-text">{k}</kbd>
              </div>
            ))}
          </div>
        </div>
      ) : (
        <div ref={list} id={listId} role="listbox" aria-label={trimmed ? "搜索结果" : "最近搜索"} className="max-h-[46dvh] overflow-y-auto overscroll-contain p-2">
          {loading && <div className="p-2"><Skeleton label="正在搜索学习内容" /></div>}
          {error && (
            <div role="alert" className="p-4 text-sm text-negative">
              <p>{error}</p>
              <Button variant="secondary" className="mt-2" onClick={() => setRetry((value) => value + 1)}>重试</Button>
            </div>
          )}
          {!loading && !error && trimmed && !ordered.length && (
            <div className="py-10 text-center text-sm text-muted">
              <p className="font-medium text-text">未找到与「{trimmed}」相关的内容</p>
              {filter !== "all" && (
                <button type="button" onClick={() => setFilter("all")} className="mt-2 text-xs text-accent hover:underline">
                  查看全部分类结果
                </button>
              )}
            </div>
          )}
          {!trimmed && !history.length && (
            <div className="py-10 text-center text-sm text-muted">
              输入关键词即可检索资料、知识点、课程与历史对话
            </div>
          )}
          {!trimmed && history.length > 0 && (
            <div className="space-y-0.5">
              <p className="px-2.5 py-1 text-[11px] font-medium text-muted">最近搜索</p>
              {history.map((value, index) => (
                <div key={value} role="presentation" className="flex min-w-0 items-center gap-1">
                  <button
                    type="button"
                    role="option"
                    id={`${listId}-${index}`}
                    aria-selected={selected === index}
                    tabIndex={-1}
                    onMouseEnter={() => setSelected(index)}
                    onClick={() => searchAgain(value)}
                    className={`flex h-9 min-w-0 flex-1 items-center gap-2.5 rounded-row px-2.5 text-left text-sm ${
                      selected === index ? "bg-surface text-accent" : "text-text hover:bg-surface/70"
                    }`}
                  >
                    <History size={14} aria-hidden="true" className="shrink-0 text-muted" />
                    <span className="min-w-0 truncate">{value}</span>
                  </button>
                  <button
                    type="button"
                    aria-label={`删除搜索记录：${value}`}
                    onClick={() => {
                      setHistory((previous) => previous.filter((item) => item !== value));
                      setSelected(0);
                      input.current?.focus();
                    }}
                    className="flex h-8 w-8 shrink-0 items-center justify-center rounded-row text-muted hover:bg-surface hover:text-negative"
                  >
                    <X size={14} aria-hidden="true" />
                  </button>
                </div>
              ))}
            </div>
          )}
          {trimmed && !loading && !error && groups.map(({ type, label, icon: Icon }) => {
            const entries = ordered.filter((result) => result.type === type);
            if (!entries.length) return null;
            return (
              <div key={type} role="group" aria-label={label} className="mb-2 last:mb-0">
                <div className="flex items-center gap-1.5 px-2.5 py-1 text-[11px] font-medium text-muted">
                  <Icon size={13} aria-hidden="true" />
                  <span>{label}</span>
                  <span className="num opacity-70">{entries.length}</span>
                </div>
                {entries.map((result) => {
                  const index = ordered.indexOf(result);
                  const active = selected === index;
                  const meta = [result.subject_name, result.understanding_status, result.created_at && result.type === "events" ? formatLearningTime(result.created_at) : null].filter(Boolean).join(" · ");
                  return (
                    <button
                      key={result.id}
                      type="button"
                      role="option"
                      id={`${listId}-${index}`}
                      aria-selected={active}
                      tabIndex={-1}
                      onMouseEnter={() => setSelected(index)}
                      onClick={() => open(result)}
                      className={`flex w-full items-center justify-between gap-3 rounded-row px-3 py-2 text-left ${
                        active ? "bg-surface text-accent" : "text-text hover:bg-surface/70"
                      }`}
                    >
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-2">
                          <span className="truncate text-sm font-medium">{result.title}</span>
                          {meta && <span className="shrink-0 text-[11px] text-muted">{meta}</span>}
                        </div>
                        {result.snippet && (
                          <p className="mt-0.5 line-clamp-1 text-xs text-muted">{result.snippet}</p>
                        )}
                      </div>
                      {active && <CornerDownLeft size={14} aria-hidden="true" className="shrink-0 text-accent" />}
                    </button>
                  );
                })}
              </div>
            );
          })}
        </div>
      )}

      {/* 极简底部提示条 */}
      <div className="flex items-center justify-between border-t border-line bg-surface/40 px-4 py-2 text-[11px] text-muted">
        <span>↑↓ 选择 · Enter 打开 · Esc 关闭</span>
        <button
          type="button"
          onClick={() => setHelpOpen((v) => !v)}
          className="hover:text-text"
        >
          {helpOpen ? "返回" : "? 快捷键"}
        </button>
      </div>
    </dialog>
  );
}
