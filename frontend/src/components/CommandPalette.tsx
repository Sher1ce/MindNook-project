import { useEffect, useId, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { BookOpen, FileText, GraduationCap, History, ListChecks, MessageSquare, Search } from "lucide-react";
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

export function CommandPalette({ onClose }: { onClose: () => void }) {
  const navigate = useNavigate();
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<SearchResult[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const [selected, setSelected] = useState(0);
  const listId = useId();
  const list = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const ordered = groups.flatMap(group => results.filter(result => result.type === group.type));
  const trimmed = query.trim();

  useEffect(() => { input.current?.focus(); }, []);

  useEffect(() => {
    const controller = new AbortController();
    setResults([]);
    setSelected(0);
    setError("");
    setLoading(!!trimmed);
    if (!trimmed) return () => controller.abort();
    const timer = setTimeout(() => {
      void api.search(trimmed, controller.signal)
        .then(data => { if (!controller.signal.aborted) setResults(data.results); })
        .catch(cause => {
          if (!controller.signal.aborted) setError(cause instanceof Error ? cause.message : "搜索失败，请重试。");
        })
        .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    }, 300);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [trimmed, retry]);

  useEffect(() => {
    list.current?.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: "nearest" });
  }, [selected]);

  function open(result: SearchResult) {
    onClose();
    navigate(resultPath(result));
  }

  return <Modal title="全局搜索" onClose={onClose}>
    <label className="flex min-w-0 items-center gap-2 rounded-control border border-control bg-ground px-3 focus-within:ring-2 focus-within:ring-accent">
      <Search size={18} aria-hidden="true" className="shrink-0 text-muted" />
      <input ref={input} autoFocus role="combobox" aria-label="搜索全部学习内容" aria-autocomplete="list"
        aria-expanded={ordered.length > 0} aria-controls={listId}
        aria-activedescendant={ordered[selected] ? `${listId}-${selected}` : undefined}
        value={query} placeholder="搜索资料、知识点、题目、课程、记录和对话"
        className="min-h-11 w-full min-w-0 !rounded-none !border-0 !bg-transparent !px-0 !text-base text-text !outline-none"
        onChange={event => setQuery(event.target.value)}
        onKeyDown={event => {
          if (event.nativeEvent.isComposing) return;
          if ((event.key === "ArrowDown" || event.key === "ArrowUp") && ordered.length) {
            event.preventDefault();
            setSelected(index => (index + (event.key === "ArrowDown" ? 1 : -1) + ordered.length) % ordered.length);
          }
          if (event.key === "Enter" && ordered[selected]) {
            event.preventDefault();
            open(ordered[selected]);
          }
        }} />
    </label>
    <p className="my-3 text-xs text-muted" role="status" aria-live="polite">
      {!trimmed ? "输入关键词，搜索你的全部学习内容" : loading ? "正在搜索…" : error ? "搜索未完成" : `找到 ${ordered.length} 条结果，每类最多显示 20 条`}
    </p>
    {loading && <Skeleton label="正在搜索学习内容" />}
    {error && <div role="alert" className="py-4 text-sm text-negative">
      <p>{error}</p><Button variant="secondary" className="mt-3" onClick={() => setRetry(value => value + 1)}>重试搜索</Button>
    </div>}
    {!loading && !error && trimmed && !ordered.length && <p className="py-6 text-sm text-muted">没有匹配内容，试试更短的关键词。</p>}
    <div ref={list} id={listId} role="listbox" aria-label="搜索结果" className="max-h-[45dvh] space-y-4 overflow-y-auto overscroll-contain">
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
    <p className="mt-4 text-xs text-muted">↑↓ 选择 · Enter 打开 · Esc 关闭</p>
  </Modal>;
}
