import { useEffect, useRef, useState } from "react";
import { ArrowUp, BookOpen, RotateCcw, Sparkles, Square, X } from "lucide-react";
import { api, streamMessage, StreamUnsupportedError } from "../../api/client";
import { MarkdownAnswer } from "../MarkdownAnswer";
import { Spinner } from "../Spinner";
import { useToast } from "../Toast";

interface QaEntry {
  id: string;
  role: "user" | "assistant";
  content: string;
  error?: string;
}

const STARTER_PROMPTS = [
  "总结这份资料的核心要点与框架",
  "列出其中的关键概念、定理或公式",
  "基于这份资料出 2 道自测题并附解析",
];

function storageKey(documentId: string) {
  return `mindnook.doc_qa_session.${documentId}`;
}

export function DocumentQaPanel({
  documentId,
  documentTitle,
  onClose,
}: {
  documentId: string;
  documentTitle: string;
  onClose: () => void;
}) {
  const toast = useToast();
  const [messages, setMessages] = useState<QaEntry[]>([]);
  const [input, setInput] = useState("");
  const [sending, setSending] = useState(false);
  const [loadingHistory, setLoadingHistory] = useState(false);
  const sessionIdRef = useRef<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    abortRef.current?.abort();
    abortRef.current = null;
    setSending(false);
    setMessages([]);
    sessionIdRef.current = null;

    let savedId: string | null = null;
    try {
      savedId = sessionStorage.getItem(storageKey(documentId));
    } catch {
      // sessionStorage 不可用时忽略
    }
    if (!savedId) return;

    let live = true;
    setLoadingHistory(true);
    sessionIdRef.current = savedId;
    void api.messages(savedId)
      .then((list) => {
        if (!live) return;
        setMessages(list.map((m) => ({ id: m.id, role: m.role, content: m.content })));
      })
      .catch(() => {
        if (!live) return;
        sessionIdRef.current = null;
        try { sessionStorage.removeItem(storageKey(documentId)); } catch { /* ignore */ }
      })
      .finally(() => {
        if (live) setLoadingHistory(false);
      });

    return () => {
      live = false;
    };
  }, [documentId]);

  useEffect(() => () => {
    abortRef.current?.abort();
  }, []);

  useEffect(() => {
    const el = scrollRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [messages, sending]);

  async function ensureSession(): Promise<string> {
    if (sessionIdRef.current) return sessionIdRef.current;
    const title = `伴读 · ${documentTitle.slice(0, 24) || "资料问答"}`;
    const created = await api.createSession([documentId], title);
    sessionIdRef.current = created.id;
    try {
      sessionStorage.setItem(storageKey(documentId), created.id);
    } catch {
      // ignore storage quota errors
    }
    return created.id;
  }

  function stopStreaming() {
    abortRef.current?.abort();
    abortRef.current = null;
    setSending(false);
  }

  async function handleSend(rawText?: string) {
    const text = (rawText ?? input).trim();
    if (!text || sending) return;

    const userEntry: QaEntry = { id: `u-${Date.now()}`, role: "user", content: text };
    const assistantId = `a-${Date.now()}`;
    const assistantEntry: QaEntry = { id: assistantId, role: "assistant", content: "" };

    if (rawText === undefined) setInput("");
    setMessages((old) => [...old, userEntry, assistantEntry]);
    setSending(true);

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      const sid = await ensureSession();
      try {
        const res = await streamMessage(
          sid,
          {
            content: text,
            document_ids: [documentId],
            web_search: "off",
            mode: "material",
            context: { page: "library" },
          },
          {
            onDelta(delta) {
              setMessages((old) => old.map((item) => (
                item.id === assistantId ? { ...item, content: item.content + delta } : item
              )));
            },
          },
          controller.signal,
        );
        if (!res.done && !controller.signal.aborted) {
          throw new Error("流式回答中断，请重试。");
        }
      } catch (err) {
        if (controller.signal.aborted) return;
        if (err instanceof StreamUnsupportedError) {
          const fallback = await api.send(
            sid,
            text,
            [documentId],
            "off",
            "material",
            { page: "library" },
            controller.signal,
          );
          setMessages((old) => old.map((item) => (
            item.id === assistantId ? { ...item, content: fallback.assistant_message.content } : item
          )));
        } else {
          throw err;
        }
      }
    } catch (cause) {
      if (controller.signal.aborted) return;
      const msg = cause instanceof Error ? cause.message : "回答生成失败，请重试。";
      toast(msg, "error");
      setMessages((old) => old.map((item) => (
        item.id === assistantId ? { ...item, error: msg } : item
      )));
    } finally {
      if (abortRef.current === controller) abortRef.current = null;
      setSending(false);
    }
  }

  function resetSession() {
    stopStreaming();
    sessionIdRef.current = null;
    setMessages([]);
    try { sessionStorage.removeItem(storageKey(documentId)); } catch { /* ignore */ }
    inputRef.current?.focus();
  }

  return (
    <aside
      aria-label="当前资料伴读问答"
      className="flex h-full min-h-[420px] flex-col overflow-hidden rounded-panel border border-line bg-right-pane lg:sticky lg:top-4 lg:max-h-[calc(100dvh-6rem)]"
    >
      <header className="flex items-center justify-between gap-2 border-b border-line px-3.5 py-2.5">
        <div className="min-w-0">
          <div className="flex items-center gap-1.5">
            <BookOpen size={14} className="shrink-0 text-accent" aria-hidden="true" />
            <h2 className="truncate text-sm font-semibold text-text">伴读问答</h2>
          </div>
          <p className="mt-0.5 truncate text-[11px] text-muted" title={documentTitle}>
            仅检索当前资料 · 不联网
          </p>
        </div>
        <div className="flex shrink-0 items-center gap-1">
          {messages.length > 0 && (
            <button
              type="button"
              onClick={resetSession}
              title="开启新问答"
              aria-label="开启新问答"
              className="flex h-8 w-8 items-center justify-center rounded-control text-muted hover:bg-surface hover:text-text"
            >
              <RotateCcw size={14} aria-hidden="true" />
            </button>
          )}
          <button
            type="button"
            onClick={onClose}
            aria-label="关闭伴读问答"
            className="flex h-8 w-8 items-center justify-center rounded-control text-muted hover:bg-surface hover:text-text"
          >
            <X size={16} aria-hidden="true" />
          </button>
        </div>
      </header>

      <div ref={scrollRef} className="min-h-0 flex-1 space-y-3 overflow-y-auto overscroll-contain p-3.5 text-sm">
        {loadingHistory ? (
          <p className="flex items-center gap-2 py-6 text-xs text-muted">
            <Spinner />正在恢复伴读记录…
          </p>
        ) : messages.length === 0 ? (
          <div className="space-y-3 py-2">
            <p className="text-xs leading-relaxed text-muted">
              针对「{documentTitle}」直接提问，检索范围已严格锁定为当前资料。
            </p>
            <div className="space-y-1.5">
              {STARTER_PROMPTS.map((prompt) => (
                <button
                  key={prompt}
                  type="button"
                  onClick={() => void handleSend(prompt)}
                  className="flex w-full items-center gap-2 rounded-control border border-line bg-surface/50 px-3 py-2 text-left text-xs text-text transition-colors hover:border-accent hover:bg-surface"
                >
                  <Sparkles size={12} className="shrink-0 text-accent" aria-hidden="true" />
                  <span className="min-w-0 flex-1">{prompt}</span>
                </button>
              ))}
            </div>
          </div>
        ) : (
          messages.map((entry, idx) => (
            <div key={entry.id} className={entry.role === "user" ? "flex justify-end" : "min-w-0"}>
              {entry.role === "user" ? (
                <div className="max-w-[88%] rounded-panel bg-surface px-3 py-2 text-[13px] leading-relaxed text-text">
                  <p className="whitespace-pre-wrap [overflow-wrap:anywhere]">{entry.content}</p>
                </div>
              ) : (
                <div className="min-w-0 space-y-1.5 text-[13px] leading-relaxed text-text">
                  {entry.content ? (
                    <MarkdownAnswer content={entry.content} />
                  ) : !entry.error && sending && idx === messages.length - 1 ? (
                    <span className="inline-flex items-center gap-1.5 text-xs text-muted">
                      <Spinner />正在阅读当前资料并作答…
                    </span>
                  ) : null}
                  {entry.error && (
                    <div role="alert" className="rounded-control border border-cinnabar/35 bg-cinnabar-soft px-2.5 py-2 text-xs text-cinnabar">
                      {entry.error}
                    </div>
                  )}
                </div>
              )}
            </div>
          ))
        )}
      </div>

      <div className="border-t border-rule bg-right-pane p-2.5">
        <div className="flex items-end gap-2 rounded-control border border-composer-border bg-ground px-2.5 py-1.5 focus-within:border-accent">
          <textarea
            ref={inputRef}
            rows={2}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault();
                void handleSend();
              }
            }}
            placeholder="针对这份资料提问…（Enter 发送）"
            className="max-h-28 min-h-[38px] flex-1 resize-none border-0 bg-transparent p-0 text-[13px] text-text placeholder:text-muted focus:outline-none"
          />
          <button
            type="button"
            aria-label={sending ? "停止回答" : "发送问题"}
            disabled={!sending && !input.trim()}
            onClick={() => (sending ? stopStreaming() : void handleSend())}
            className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-accent text-accent-ink hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-40"
          >
            {sending ? <Square size={12} fill="currentColor" /> : <ArrowUp size={15} />}
          </button>
        </div>
      </div>
    </aside>
  );
}
