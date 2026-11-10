import { useEffect, useId, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { BookOpen, FileText, GraduationCap, History, ListChecks, MessageSquare, Search, X } from "lucide-react";
import { api } from "../api/client";
import type { SearchResult, SearchType } from "../api/types";
import { formatLearningTime } from "../utils/learning";
import { Button } from "./Button";
import { Modal } from "./Modal";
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
      ? [...new Set(stored.filter((value): value is string => typeof value === "string").map(value => value.trim()).filter(Boolean))].slice(0, 8)
      : [];
  } catch { return []; }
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
  const ordered = groups.flatMap(group => results.filter(result => result.type === group.type && (filter === "all" || filter === result.type)));
  const trimmed = query.trim();
  const itemCount = trimmed ? ordered.length : history.length;

  useEffect(() => {
    setHelpOpen(showHelp);
    if (!showHelp) input.current?.focus();
  }, [focusRequest, showHelp]);

  useEffect(() => {
    try { localStorage.setItem(historyKey, JSON.stringify(history)); } catch { /* Search still works when storage is unavailable. */ }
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
        .then(data => {
          if (controller.signal.aborted) return;
          setResults(data.results);
          setHistory(previous => [trimmed, ...previous.filter(value => value !== trimmed)].slice(0, 8));
        })
        .catch(cause => {
          if (!controller.signal.aborted) setError(cause instanceof Error ? cause.message : "搜索失败，请重试。");
        })
        .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    }, 300);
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

  function closeHelp() {
    setHelpOpen(false);
    input.current?.focus();
  }

  function open(result: SearchResult) {
    onClose();
    navigate(resultPath(result));
  }

  return <><Modal title="全局搜索" onClose={onClose}>
    <label className="flex min-w-0 items-center gap-2 rounded-control border border-control bg-ground px-3 focus-within:ring-2 focus-within:ring-accent">
      <Search size={18} aria-hidden="true" className="shrink-0 text-muted" />
      <input ref={input} autoFocus role="combobox" aria-label="搜索全部学习内容" aria-autocomplete="list"
        aria-expanded={itemCount > 0} aria-controls={listId}
        aria-activedescendant={selected < itemCount ? `${listId}-${selected}` : undefined}
        value={query} placeholder="搜索资料、知识点、题目、课程、记录和对话"
        className="min-h-11 w-full min-w-0 !rounded-none !border-0 !bg-transparent !px-0 !text-base text-text focus-visible:!outline-none"
        onChange={event => { setSelected(0); setQuery(event.target.value); }}
        onKeyDown={event => {
          if (event.nativeEvent.isComposing) return;
          if (event.key === "?" && !trimmed) {
            event.preventDefault();
            setHelpOpen(true);
          }
          if ((event.key === "ArrowDown" || event.key === "ArrowUp") && itemCount) {
            event.preventDefault();
            setSelected(index => (index + (event.key === "ArrowDown" ? 1 : -1) + itemCount) % itemCount);
          }
          if (event.key === "Enter" && itemCount) {
            event.preventDefault();
            if (trimmed && ordered[selected]) open(ordered[selected]);
            else if (!trimmed && history[selected]) searchAgain(history[selected]);
          }
        }} />
    </label>
    <p className="mt-3 text-xs text-muted">Ctrl+K 优先用于搜索；问 AI 请用 Ctrl+J（原 Ctrl+K）。</p>
    <div role="group" aria-label="结果类型筛选" className="mt-4 flex flex-wrap gap-2">
      {[{ type: "all", label: "全部" }, ...groups].map(({ type, label }) => <button
        key={type} type="button" aria-pressed={filter === type}
        onClick={() => { setSelected(0); setFilter(type as SearchType | "all"); }}
        className={`min-h-11 rounded-control border px-3 py-2 text-sm font-medium focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent ${filter === type ? "border-accent bg-accent text-accent-ink" : "border-control text-text hover:bg-surface"}`}>
        {label}
      </button>)}
    </div>
    <p className="my-3 text-xs text-muted" role="status" aria-live="polite">
      {!trimmed ? "最近搜索" : loading ? "正在搜索…" : error ? "搜索未完成" : `找到 ${ordered.length} 条结果，每类最多显示 20 条`}
    </p>
    {loading && <Skeleton label="正在搜索学习内容" />}
    {error && <div role="alert" className="py-4 text-sm text-negative">
      <p>{error}</p><Button variant="secondary" className="mt-3" onClick={() => setRetry(value => value + 1)}>重试搜索</Button>
    </div>}
    {!loading && !error && trimmed && !ordered.length && <div className="py-4 text-sm text-muted">
      <p className="font-medium text-text">没有匹配内容</p>
      <p className="mt-2">换个关键词，或试试更短的词。</p>
      {filter !== "all" ? <Button variant="secondary" className="mt-3" onClick={() => setFilter("all")}>去掉类型筛选</Button>
        : <p className="mt-2">当前已搜索全部类型，试试其他关键词。</p>}
    </div>}
    {!trimmed && !history.length && <p className="py-4 text-sm text-muted">暂无搜索历史，输入关键词开始搜索。最近 8 条关键词会保存在此浏览器。</p>}
    <div ref={list} id={listId} role="listbox" aria-label={trimmed ? "搜索结果" : "最近搜索"} className="max-h-[40dvh] space-y-2 overflow-y-auto overscroll-contain">
      {!trimmed && history.map((value, index) => <div key={value} role="presentation" className="flex min-w-0 items-center gap-2">
        <button type="button" role="option" id={`${listId}-${index}`} aria-selected={selected === index} tabIndex={-1}
          onMouseEnter={() => setSelected(index)} onClick={() => searchAgain(value)}
          className={`flex min-h-11 min-w-0 flex-1 items-center gap-2 rounded-row p-3 text-left text-sm focus-visible:ring-2 focus-visible:ring-accent ${selected === index ? "bg-surface text-accent" : "text-text hover:bg-surface"}`}>
          <History size={16} aria-hidden="true" className="shrink-0" /><span className="min-w-0 break-all">{value}</span>
        </button>
        <button type="button" aria-label={`删除搜索记录：${value}`} title="删除搜索记录"
          onClick={() => {
            setHistory(previous => previous.filter(item => item !== value));
            setSelected(0);
            input.current?.focus();
          }}
          className="flex h-11 w-11 shrink-0 items-center justify-center rounded-control text-muted hover:bg-surface hover:text-negative focus-visible:ring-2 focus-visible:ring-accent">
          <X size={16} aria-hidden="true" />
        </button>
      </div>)}
      {groups.map(({ type, label, icon: Icon }) => {
        const entries = ordered.filter(result => result.type === type);
        if (!entries.length) return null;
        return <div key={type} role="group" aria-label={label}>
          <h3 className="mb-2 flex items-center gap-2 text-sm font-medium text-muted"><Icon size={16} aria-hidden="true" />{label}<span className="num">{entries.length}</span></h3>
          {entries.map(result => {
            const index = ordered.indexOf(result);
            return <button key={result.id} type="button" role="option" id={`${listId}-${index}`}
              aria-selected={selected === index} tabIndex={-1}
              onMouseEnter={() => setSelected(index)} onClick={() => open(result)}
              className={`block min-h-11 w-full rounded-row p-3 text-left focus-visible:ring-2 focus-visible:ring-accent ${selected === index ? "bg-surface text-accent" : "text-text hover:bg-surface"}`}>
              <span className="block break-words text-sm font-medium">{result.title}</span>
              <span className="mt-1 block break-words text-xs text-muted">{[result.subject_name, result.understanding_status, result.created_at && result.type === "events" ? formatLearningTime(result.created_at) : null].filter(Boolean).join(" · ")}</span>
              <span className="mt-1 line-clamp-2 break-words text-sm text-muted">{result.snippet}</span>
            </button>;
          })}
        </div>;
      })}
    </div>
    <p className="mt-4 text-xs leading-5 text-muted">↑↓ 选择 · Enter 打开 · Esc 关闭 · Ctrl+K 再次聚焦</p>
    <button type="button" onClick={() => setHelpOpen(true)} className="mt-2 min-h-11 rounded-control px-3 text-sm text-accent hover:bg-surface focus-visible:ring-2 focus-visible:ring-accent">? 快捷键帮助</button>
  </Modal>
  {helpOpen && <Modal title="搜索快捷键帮助" compact onClose={closeHelp}>
    <dl className="space-y-3 text-sm">
      {[["↑ / ↓", "选择结果或最近搜索"], ["Enter", "打开结果或重新搜索"], ["Esc", "关闭当前弹层"], ["Ctrl+K", "打开搜索或再次聚焦"], ["Ctrl+Shift+K", "兼容原搜索快捷键"], ["Ctrl+J", "打开或关闭问 AI"], ["?", "打开此帮助（输入框为空时也可用）"]].map(([key, description]) =>
        <div key={key} className="flex flex-wrap justify-between gap-2"><dt className="font-medium text-text">{key}</dt><dd className="text-muted">{description}</dd></div>)}
    </dl>
    <p className="mt-4 text-xs leading-5 text-muted">Mac 可用 ⌘ 替代 Ctrl。Ctrl+K 与旧版问 AI 冲突时，优先打开搜索。</p>
    <Button variant="secondary" className="mt-4" onClick={closeHelp}>返回搜索</Button>
  </Modal>}
  </>;
}
