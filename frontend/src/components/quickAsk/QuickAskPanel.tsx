import { useCallback, useEffect, useId, useRef, useState } from "react";
import { Send, Sparkles, Square, X } from "lucide-react";
import { api, ApiError, streamMessage, StreamUnsupportedError } from "../../api/client";
import type { ChatMessage, ChatSession } from "../../api/types";
import { MarkdownAnswer } from "../MarkdownAnswer";
import { Button } from "../Button";
import { Spinner } from "../Spinner";
import { useToast, useToastHost } from "../Toast";
import { EXAM_ASK_LOCK_TEXT, useExamMode } from "../exam/ExamMode";
import { AssistantAskPanel } from "../assistant/AssistantAskPanel";
import { isHomeSurface } from "../../utils/assistantView";
import {
  contextDisplayText,
  contextPayload,
  QUICK_ASK_TITLE,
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

function errorText(error: unknown, fallback: string): string {
  const detail = error instanceof Error ? error.message : typeof error === "string" ? error : "";
  return /[\u3400-\u9fff]/.test(detail) ? detail : fallback;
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
  const { locked } = useExamMode();
  const toast = useToast();
  const setToastHost = useToastHost();
  const titleId = useId();
  const dialogRef = useRef<HTMLDialogElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const abortRef = useRef<AbortController | null>(null);
  const streamRef = useRef<StreamView | null>(null);
  const frameRef = useRef<number | null>(null);
  const initializingRef = useRef(false);
  const followingRef = useRef(true);
  const presetPromptRef = useRef("");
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

  // 考试模式开始锁定问答时立即收起面板；提交或离开页面后自动解除。
  useEffect(() => { if (locked) setOpen(false); }, [locked, setOpen]);

  const payload = contextPayload(context);
  const contextKey = JSON.stringify({ ...payload, document_ids: context.document_ids });
  const contextVisible = dismissedKey !== contextKey;
  const contextText = contextDisplayText(context);

  /** 打开/关闭原生 dialog：关闭时先让 200ms 位移动画走完。 */
  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    if (open) {
      if (!dialog.open) dialog.showModal();
      setToastHost(dialog);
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
    const timer = window.setTimeout(() => {
      dialog.close();
      setToastHost(null);
    }, reducedMotion() ? 0 : 200);
    return () => window.clearTimeout(timer);
  }, [open, setToastHost]);

  // 软键盘可能只缩小可视视口，让移动端输入区跟随其可用高度。
  useEffect(() => {
    const dialog = dialogRef.current;
    const viewport = window.visualViewport;
    if (!open || !dialog || !viewport) return;
    const resize = () => {
      if (window.innerWidth < 768) {
        dialog.style.setProperty("--quick-ask-height", `${viewport.height}px`);
        dialog.style.setProperty("--quick-ask-top", `${viewport.offsetTop}px`);
      } else {
        dialog.style.removeProperty("--quick-ask-height");
        dialog.style.removeProperty("--quick-ask-top");
      }
    };
    resize();
    viewport.addEventListener("resize", resize);
    viewport.addEventListener("scroll", resize);
    return () => {
      viewport.removeEventListener("resize", resize);
      viewport.removeEventListener("scroll", resize);
      dialog.style.removeProperty("--quick-ask-height");
      dialog.style.removeProperty("--quick-ask-top");
    };
  }, [open]);

  useEffect(() => () => {
    abortRef.current?.abort();
    if (frameRef.current !== null) cancelAnimationFrame(frameRef.current);
    dialogRef.current?.close();
  }, []);

  const sessionTitle = context.label?.trim()
    ? `问 AI · ${context.label.trim().slice(0, 24)}`
    : QUICK_ASK_TITLE;

  const initialize = useCallback(async () => {
    if (initializingRef.current) return;
    initializingRef.current = true;
    setLoadingSession(true);
    setInitError("");
    try {
      const sessions = await api.sessions();
      const existing = sessions.find((item) => item.title === sessionTitle);
      const quickSession = existing ?? await api.createSession([], sessionTitle);
      if (!existing) {
        window.dispatchEvent(new CustomEvent("ai-learner:sessions-changed", { detail: { source: "quick-ask" } }));
      }
      const history = await api.messages(quickSession.id);
      setMessages(history.filter(Boolean).map(normalizeMessage));
      setSession(quickSession);
    } catch (error) {
      const message = errorText(error, "快捷会话准备失败，请重试。");
      setInitError(message);
      toast(message);
    } finally {
      initializingRef.current = false;
      setLoadingSession(false);
    }
  }, [sessionTitle, toast]);

  useEffect(() => {
    if (!open || session || loadingSession || initError) return;
    void initialize();
  }, [open, session, loadingSession, initError, initialize]);

  useEffect(() => {
    if (!open) return;
    const element = scrollRef.current;
    if (element && followingRef.current) element.scrollTop = element.scrollHeight;
  }, [messages, streaming, open]);

  useEffect(() => {
    if (open && session && !loadingSession) inputRef.current?.focus({ preventScroll: true });
  }, [open, session, loadingSession]);

  // 页面通过 ask({ prompt }) 打开时，把提问意图预填到输入框；prompt 不进入请求上下文。
  useEffect(() => {
    if (!open) {
      presetPromptRef.current = "";
      return;
    }
    const prompt = context.prompt?.trim();
    if (!prompt || presetPromptRef.current === prompt) return;
    presetPromptRef.current = prompt;
    setDraft(prompt);
  }, [open, context.prompt]);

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
    window.dispatchEvent(new CustomEvent("ai-learner:sessions-changed", { detail: { source: "quick-ask" } }));
    streamRef.current = null;
    setStreaming(null);
    if (frameRef.current !== null) {
      cancelAnimationFrame(frameRef.current);
      frameRef.current = null;
    }
  }, []);

  function failSend(text: string, error: unknown) {
    const message = errorText(error, "回答生成失败，请稍后重试。");
    toast(message);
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
    if (!text || !session || sending || abortRef.current) return;
    followingRef.current = true;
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
        document_ids: outgoing ? context.document_ids ?? [] : [],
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
        toast("流式连接中断，已保留已生成内容，请重试。");
        return;
      }
      if (result.message_id && streamRef.current) {
        streamRef.current = { ...streamRef.current, assistant: { ...streamRef.current.assistant, id: result.message_id } };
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
          const result = await api.send(session.id, text, [], "fallback", "auto", outgoing, controller.signal);
          const active = streamRef.current;
          if (!active || controller.signal.aborted) return;
          const answer = normalizeMessage(result.assistant_message);
          if (!answer.content.trim()) throw new ApiError("回答生成失败：服务未返回内容，请重试。", 200);
          streamRef.current = {
            ...active,
            user: normalizeMessage(result.user_message),
            assistant: answer,
          };
          finishStream();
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

  // 首页无具体上下文：走 Q9 全局助手（surface="home"）；课程内问答保持原有 quickAsk 行为。
  if (open && isHomeSurface(context)) return <AssistantAskPanel onClose={() => setOpen(false)} />;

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
      className="quick-ask-dialog fixed inset-0 m-0 h-dvh max-h-none w-full max-w-none overflow-hidden border-0 bg-transparent p-0 text-text"
    >
      <div className="flex h-full w-full justify-end" onClick={(event) => {
        if (event.target === event.currentTarget) close();
      }}>
        <section
          aria-label="问 AI"
          className={`quick-ask-surface flex h-full w-full min-w-0 flex-col bg-ground shadow-float transition-transform duration-200 ease-out motion-reduce:transition-none md:max-w-[420px] md:border-l md:border-line ${visible ? "translate-x-0" : "translate-x-full"}`}
        >
          <header className="flex shrink-0 items-start justify-between gap-3 border-b border-line px-4 pb-3 pt-[max(12px,env(safe-area-inset-top))]">
            <div className="min-w-0">
              <h2 id={titleId} className="flex items-center gap-2 text-base font-semibold">
                <Sparkles size={17} aria-hidden="true" className="shrink-0 text-accent" />
                问 AI
                <span className="hidden text-[12px] font-normal text-muted md:inline">Ctrl K</span>
              </h2>
              <p className="mt-0.5 text-[13px] text-muted">基于当前页面快速提问</p>
            </div>
            <div className="flex items-center gap-1">
              {session && (
                <a
                  href={`/?session=${encodeURIComponent(session.id)}`}
                  onClick={close}
                  className="inline-flex h-8 items-center rounded-row px-2.5 text-xs font-medium text-accent transition-colors hover:bg-accent/10"
                >
                  在首页继续
                </a>
              )}
              <button
                type="button"
                aria-label="关闭问 AI 面板"
                onClick={close}
                className="flex h-11 w-11 shrink-0 items-center justify-center rounded-row text-muted transition-colors duration-150 hover:text-text"
              >
                <X size={20} aria-hidden="true" />
              </button>
            </div>
          </header>

          {contextVisible && (
            <div className="shrink-0 border-b border-line px-4 py-2">
              <div className="flex min-w-0 items-center gap-2 rounded-row bg-surface pl-3 pr-1 text-sm text-muted">
                <span className="min-w-0 flex-1 truncate" title={`上下文：${contextText}`}>
                  上下文：{contextText}
                </span>
                <button
                  type="button"
                  aria-label="关闭当前上下文（本次不发送）"
                  onClick={() => setDismissedKey(contextKey)}
                  className="flex h-11 w-11 shrink-0 items-center justify-center rounded-row text-muted transition-colors duration-150 hover:bg-active hover:text-text"
                >
                  <X size={14} aria-hidden="true" />
                </button>
              </div>
            </div>
          )}

          <div ref={scrollRef} role="log" aria-label="快捷提问消息" aria-live="polite" aria-relevant="additions" className="min-h-0 flex-1 overflow-y-auto overscroll-contain p-4" onScroll={(event) => {
            const element = event.currentTarget;
            followingRef.current = element.scrollHeight - element.scrollTop - element.clientHeight < 80;
          }}>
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
            {locked ? <p role="status" data-exam-ask-lock className="py-2 text-[13px] text-muted">{EXAM_ASK_LOCK_TEXT}</p> : <>
            {sendError && <p role="alert" className="mb-2 text-[13px] text-negative">{sendError}</p>}
            <div className="flex items-end gap-2">
              <textarea
                ref={inputRef}
                aria-label="问 AI 输入框"
                rows={1}
                className="min-h-11 max-h-32 w-full min-w-0 resize-none !text-base"
                value={draft}
                disabled={!session || loadingSession || Boolean(initError)}
                placeholder="输入你的问题…"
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
            </>}
          </div>
        </section>
      </div>
    </dialog>
  );
}
