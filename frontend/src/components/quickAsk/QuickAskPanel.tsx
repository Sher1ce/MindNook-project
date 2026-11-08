import { useCallback, useEffect, useId, useRef, useState } from "react";
import { Send, Sparkles, Square, X } from "lucide-react";
import { api, ApiError, streamMessage, StreamUnsupportedError } from "../../api/client";
import type { ChatMessage, ChatSession } from "../../api/types";
import { MarkdownAnswer } from "../MarkdownAnswer";
import { Button } from "../Button";
import { Spinner } from "../Spinner";
import { useToast } from "../Toast";
import {
  contextDisplayText,
  contextHasTarget,
  contextPayload,
  useQuickAsk,
} from "./QuickAskContext";

interface StreamView {
  user: ChatMessage;
  assistant: ChatMessage;
  phase: "connecting" | "streaming" | "fallback";
}

function localId(prefix: string): string {
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

function normalizeMessage(message: ChatMessage): ChatMessage {
  return {
    ...message,
    content: typeof message.content === "string" ? message.content : "",
    citations: Array.isArray(message.citations) ? message.citations : [],
    web_citations: Array.isArray(message.web_citations) ? message.web_citations : [],
  };
}

function reducedMotion(): boolean {
  return typeof window !== "undefined"
    && typeof window.matchMedia === "function"
    && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function MessageBubble({ message, streaming = false }: { message: ChatMessage; streaming?: boolean }) {
  if (message.role === "user") {
    return (
      <div className="flex justify-end">
        <p className="max-w-[88%] whitespace-pre-wrap break-words rounded-panel bg-accent px-3.5 py-2.5 text-sm leading-6 text-accent-ink">
          {message.content}
        </p>
      </div>
    );
  }
  return (
    <div className="min-w-0">
      <p className="mb-1 flex items-center gap-1.5 text-[12px] text-muted">
        <Sparkles size={13} aria-hidden="true" className="text-accent" />
        AI
      </p>
      <MarkdownAnswer content={message.content || (streaming ? "…" : "")} citations={message.citations ?? []} />
      {streaming && (
        <p role="status" className="mt-1 flex items-center gap-2 text-[13px] text-muted">
          <Spinner />
          {message.content ? "正在回答…" : "正在思考…"}
        </p>
      )}
      {message.stream_error && <p className="mt-1 text-[13px] text-warning">{message.stream_error}</p>}
    </div>
  );
}

export function QuickAskPanel() {
  const { open, setOpen, context } = useQuickAsk();
  const toast = useToast();
  const titleId = useId();
  const dialogRef = useRef<HTMLDialogElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const abortRef = useRef<AbortController | null>(null);
  const streamRef = useRef<StreamView | null>(null);
  const frameRef = useRef<number | null>(null);
  const [visible, setVisible] = useState(false);
  const [session, setSession] = useState<ChatSession | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [loadingSession, setLoadingSession] = useState(false);
  const [initError, setInitError] = useState("");
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const [streaming, setStreaming] = useState<StreamView | null>(null);
  const [sendError, setSendError] = useState("");
  const [dismissedKey, setDismissedKey] = useState<string | null>(null);

  const payload = contextPayload(context);
  const contextKey = JSON.stringify(payload);
  const contextVisible = contextHasTarget(context) && dismissedKey !== contextKey;
  const contextText = contextDisplayText(context);

  /** 打开/关闭原生 dialog：关闭时先让 200ms 位移动画走完。 */
  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open) {
      if (!dialog.open) dialog.showModal();
      const frame = requestAnimationFrame(() => setVisible(true));
      const overflow = document.body.style.overflow;
      document.body.style.overflow = "hidden";
      const focusTimer = window.setTimeout(() => {
        if (inputRef.current && !inputRef.current.disabled) inputRef.current.focus();
      }, 80);
      return () => {
        cancelAnimationFrame(frame);
        window.clearTimeout(focusTimer);
        document.body.style.overflow = overflow;
      };
    }
    if (!dialog.open) return;
    setVisible(false);
    const timer = window.setTimeout(() => dialog.close(), reducedMotion() ? 0 : 200);
    return () => window.clearTimeout(timer);
  }, [open]);

  useEffect(() => () => {
    abortRef.current?.abort();
    if (frameRef.current !== null) cancelAnimationFrame(frameRef.current);
    dialogRef.current?.close();
  }, []);

  const initialize = useCallback(async () => {
    setLoadingSession(true);
    setInitError("");
    try {
      const sessions = await api.sessions();
      const quickSession = sessions.find((item) => item.title === "快捷提问")
        ?? await api.createSession([], "快捷提问");
      setSession(quickSession);
      const history = await api.messages(quickSession.id);
      setMessages(history.filter(Boolean).map(normalizeMessage));
    } catch (error) {
      const message = error instanceof Error && error.message ? error.message : "快捷会话准备失败，请重试。";
      setInitError(message);
      toast(error);
    } finally {
      setLoadingSession(false);
    }
  }, [toast]);

  useEffect(() => {
    if (!open || session || loadingSession || initError) return;
    void initialize();
  }, [open, session, loadingSession, initError, initialize]);

  useEffect(() => {
    if (!open) return;
    const element = scrollRef.current;
    if (element) element.scrollTop = element.scrollHeight;
  }, [messages, streaming, open]);

  useEffect(() => {
    const element = inputRef.current;
    if (!element) return;
    element.style.height = "auto";
    element.style.height = `${Math.min(element.scrollHeight, 128)}px`;
  }, [draft, open]);

  const updateStream = useCallback((update: (view: StreamView) => StreamView) => {
    const active = streamRef.current;
    if (!active) return;
    streamRef.current = update(active);
    if (frameRef.current !== null) return;
    frameRef.current = requestAnimationFrame(() => {
      frameRef.current = null;
      setStreaming(streamRef.current);
    });
  }, []);

  const finishStream = useCallback((note?: string) => {
    const active = streamRef.current;
    if (!active) return;
    const assistant: ChatMessage = note
      ? { ...active.assistant, stream_error: note }
      : active.assistant;
    setMessages((old) => [...old, active.user, assistant]);
    streamRef.current = null;
    setStreaming(null);
    if (frameRef.current !== null) {
      cancelAnimationFrame(frameRef.current);
      frameRef.current = null;
    }
  }, []);

  function failSend(text: string, error: unknown) {
    const message = error instanceof Error && error.message ? error.message : "发送失败，请稍后重试。";
    toast(error);
    if (streamRef.current?.assistant.content.trim()) {
      finishStream("回答中断，已保留已生成内容。");
    } else {
      streamRef.current = null;
      setStreaming(null);
      setDraft((old) => (old.trim() ? old : text));
    }
    setSendError(message);
  }

  async function send() {
    const text = draft.trim();
    if (!text || !session || sending) return;
    const outgoing = dismissedKey === contextKey ? undefined : payload;
    const createdAt = new Date().toISOString();
    const user: ChatMessage = {
      id: localId("quick-user"),
      session_id: session.id,
      role: "user",
      content: text,
      citations: [],
      web_citations: [],
      created_at: createdAt,
    };
    const assistant: ChatMessage = {
      id: localId("quick-assistant"),
      session_id: session.id,
      role: "assistant",
      content: "",
      citations: [],
      web_citations: [],
      created_at: createdAt,
    };
    setDraft("");
    setSendError("");
    setSending(true);
    const controller = new AbortController();
    abortRef.current = controller;
    const view: StreamView = { user, assistant, phase: "connecting" };
    streamRef.current = view;
    setStreaming(view);
    try {
      const result = await streamMessage(session.id, {
        content: text,
        document_ids: [],
        web_search: "auto",
        mode: "auto",
        ...(outgoing ? { context: outgoing } : {}),
      }, {
        onDelta(chunk) {
          updateStream((current) => ({
            ...current,
            phase: "streaming",
            assistant: { ...current.assistant, content: current.assistant.content + chunk },
          }));
        },
        onCitations(data) {
          updateStream((current) => ({
            ...current,
            assistant: {
              ...current.assistant,
              ...(data.citations ? { citations: data.citations } : {}),
              ...(data.web_citations ? { web_citations: data.web_citations } : {}),
            },
          }));
        },
        onError(detail) {
          setSendError(detail);
        },
      }, controller.signal);

      const active = streamRef.current;
      if (!active || controller.signal.aborted) return;
      const content = active.assistant.content.trim() ? active.assistant.content : result.content;
      if (!content.trim()) throw new ApiError("回答生成失败：服务未返回内容，请重试。", 200);
      if (!active.assistant.content.trim()) {
        streamRef.current = { ...active, assistant: { ...active.assistant, content } };
      }
      if (!result.done) {
        finishStream("流式连接中断，已保留已生成内容。");
        setSendError("流式连接中断，回答可能不完整。");
        return;
      }
      finishStream();
    } catch (error) {
      if (controller.signal.aborted) {
        const active = streamRef.current;
        if (active?.assistant.content.trim()) {
          finishStream("已停止生成。");
        } else {
          streamRef.current = null;
          setStreaming(null);
          setDraft((old) => (old.trim() ? old : text));
        }
        setSendError("已停止生成。");
        return;
      }
      if (error instanceof StreamUnsupportedError) {
        updateStream((current) => ({
          ...current,
          phase: "fallback",
          assistant: { ...current.assistant },
        }));
        try {
          const result = await api.send(session.id, text, [], "fallback", "auto", outgoing);
          const active = streamRef.current;
          if (!active || controller.signal.aborted) return;
          setMessages((old) => [
            ...old,
            normalizeMessage(result.user_message),
            normalizeMessage(result.assistant_message),
          ]);
          streamRef.current = null;
          setStreaming(null);
          return;
        } catch (fallbackError) {
          if (controller.signal.aborted) {
            const active = streamRef.current;
            if (active?.assistant.content.trim()) finishStream("已停止生成。");
            else {
              streamRef.current = null;
              setStreaming(null);
              setDraft((old) => (old.trim() ? old : text));
            }
            setSendError("已停止生成。");
            return;
          }
          failSend(text, fallbackError);
          return;
        }
      }
      failSend(text, error);
    } finally {
      if (abortRef.current === controller) abortRef.current = null;
      setSending(false);
    }
  }

  function stop() {
    abortRef.current?.abort();
  }

  function close() {
    setOpen(false);
  }

  return (
    <dialog
      ref={dialogRef}
      id="quick-ask-panel"
      aria-labelledby={titleId}
      onCancel={(event) => {
        event.preventDefault();
        close();
      }}
      onClick={(event) => {
        if (event.target === event.currentTarget) close();
      }}
      className="fixed inset-0 m-0 h-dvh max-h-none w-full max-w-none overflow-hidden border-0 bg-transparent p-0 text-text backdrop:bg-black/30"
    >
      <div className="flex h-full w-full justify-end">
        <section
          aria-label="问 AI"
          className={`flex h-full w-full max-w-[420px] flex-col border-l border-line bg-ground shadow-float transition-transform duration-200 ease-out motion-reduce:transition-none ${visible ? "translate-x-0" : "translate-x-full"}`}
        >
          <header className="flex shrink-0 items-start justify-between gap-3 border-b border-line px-4 py-3">
            <div className="min-w-0">
              <h2 id={titleId} className="flex items-center gap-2 text-base font-semibold">
                <Sparkles size={17} aria-hidden="true" className="shrink-0 text-accent" />
                问 AI
                <span className="hidden text-[12px] font-normal text-muted md:inline">Ctrl K</span>
              </h2>
              <p className="mt-0.5 text-[13px] text-muted">基于当前页面快速提问</p>
            </div>
            <button
              type="button"
              aria-label="关闭问 AI 面板"
              onClick={close}
              className="flex h-9 w-9 shrink-0 items-center justify-center rounded-row text-muted transition-colors duration-150 hover:text-text"
            >
              <X size={20} aria-hidden="true" />
            </button>
          </header>

          {contextVisible && (
            <div className="shrink-0 border-b border-line px-4 py-2">
              <div className="flex min-w-0 items-center gap-2 rounded-full border border-line bg-surface px-3 py-1.5 text-[13px] text-muted">
                <span className="min-w-0 flex-1 truncate" title={`上下文：${contextText}`}>
                  上下文：{contextText}
                </span>
                <button
                  type="button"
                  aria-label="关闭当前上下文（本次不发送）"
                  onClick={() => setDismissedKey(contextKey)}
                  className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-muted transition-colors duration-150 hover:bg-active hover:text-text"
                >
                  <X size={14} aria-hidden="true" />
                </button>
              </div>
            </div>
          )}

          <div ref={scrollRef} className="min-h-0 flex-1 overflow-y-auto overscroll-contain p-4">
            {loadingSession ? (
              <p role="status" className="flex items-center gap-2 py-6 text-sm text-muted">
                <Spinner />
                正在准备快捷提问…
              </p>
            ) : initError ? (
              <div role="alert" className="rounded-row border border-line bg-surface p-3 text-sm">
                <p className="text-negative">{initError}</p>
                <Button
                  variant="secondary"
                  className="mt-3"
                  onClick={() => {
                    setInitError("");
                    void initialize();
                  }}
                >
                  重试
                </Button>
              </div>
            ) : !messages.length && !streaming ? (
              <div className="flex h-full flex-col items-center justify-center px-4 py-10 text-center">
                <Sparkles size={28} aria-hidden="true" className="text-accent" />
                <p className="mt-3 text-sm font-medium text-text">有问题，随时问</p>
                <p className="mt-1 text-[13px] leading-6 text-muted">
                  当前页面会自动作为上下文，例如「这里的定义怎么理解？」
                </p>
              </div>
            ) : (
              <div className="space-y-4">
                {messages.map((message, index) => (
                  <MessageBubble key={message.id || index} message={message} />
                ))}
                {streaming && (
                  <>
                    <MessageBubble message={streaming.user} />
                    <MessageBubble message={streaming.assistant} streaming />
                  </>
                )}
              </div>
            )}
          </div>

          <div className="shrink-0 border-t border-line p-3 pb-[max(12px,env(safe-area-inset-bottom))]">
            {sendError && <p role="alert" className="mb-2 text-[13px] text-negative">{sendError}</p>}
            <div className="flex items-end gap-2">
              <textarea
                ref={inputRef}
                aria-label="问 AI 输入框"
                rows={1}
                className="min-h-11 max-h-32 w-full min-w-0 resize-none"
                value={draft}
                disabled={!session || loadingSession || Boolean(initError)}
                placeholder="问点什么…（Enter 发送，Shift+Enter 换行）"
                onChange={(event) => setDraft(event.target.value)}
                onKeyDown={(event) => {
                  if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
                    event.preventDefault();
                    void send();
                  }
                }}
              />
              {sending ? (
                <Button
                  variant="secondary"
                  aria-label="停止生成"
                  className="h-11 w-11 shrink-0 !px-0"
                  onClick={stop}
                >
                  <Square size={15} aria-hidden="true" />
                </Button>
              ) : (
                <Button
                  aria-label="发送"
                  className="h-11 w-11 shrink-0 !px-0"
                  disabled={!session || loadingSession || Boolean(initError) || !draft.trim()}
                  onClick={() => void send()}
                >
                  <Send size={16} aria-hidden="true" />
                </Button>
              )}
            </div>
            <p className="mt-1.5 text-[12px] text-muted">Enter 发送 · Shift+Enter 换行</p>
          </div>
        </section>
      </div>
    </dialog>
  );
}
