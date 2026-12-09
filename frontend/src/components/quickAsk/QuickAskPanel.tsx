import { useEffect, useId, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Send, Sparkles, Square, X } from "lucide-react";
import { Button } from "../Button";
import { Spinner } from "../Spinner";
import { useToastHost } from "../Toast";
import { EXAM_ASK_LOCK_TEXT, useExamMode } from "../exam/ExamMode";
import { contextDisplayText, contextPayload, useQuickAsk } from "./QuickAskContext";
import { MessageBubble, reducedMotion } from "./QuickAskMessageBubble";
import { useQuickAskPanel } from "./useQuickAskPanel";

export function QuickAskPanel() {
  const navigate = useNavigate();
  const { open, setOpen, context } = useQuickAsk();
  const { locked } = useExamMode();
  const setToastHost = useToastHost();
  const titleId = useId();
  const dialogRef = useRef<HTMLDialogElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const presetPromptRef = useRef("");
  const [visible, setVisible] = useState(false);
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

  const {
    session, messages, loadingSession, initError, draft, setDraft, sending, streaming, sendError,
    followingRef, retryInitialize, send, stop,
  } = useQuickAskPanel({ open, context, outgoing: contextVisible ? payload : undefined, dialogRef });

  useEffect(() => {
    if (!open) return;
    const element = scrollRef.current;
    if (element && followingRef.current) element.scrollTop = element.scrollHeight;
  }, [messages, streaming, open, followingRef]);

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
  }, [open, context.prompt, setDraft]);

  useEffect(() => {
    const element = inputRef.current;
    if (!element) return;
    element.style.height = "auto";
    element.style.height = `${Math.min(element.scrollHeight, 128)}px`;
  }, [draft, open]);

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
      className="quick-ask-dialog editorial-ui fixed inset-0 m-0 h-dvh max-h-none w-full max-w-none overflow-hidden border-0 bg-transparent p-0 text-text"
    >
      <div className="flex h-full w-full justify-end" onClick={(event) => {
        if (event.target === event.currentTarget) close();
      }}>
        <section
          aria-label="问 AI"
          className={`quick-ask-surface editorial-surface flex h-full w-full min-w-0 flex-col bg-canvas transition-transform duration-200 ease-[var(--ease-drawer)] motion-reduce:transition-none md:max-w-[420px] md:border-l md:border-line ${visible ? "translate-x-0" : "translate-x-full"}`}
        >
          <header className="flex shrink-0 items-start justify-between gap-2 border-b border-line bg-ground px-4 pb-3 pt-[max(12px,env(safe-area-inset-top))]">
            <div className="min-w-0">
              <h2 id={titleId} className="flex flex-wrap items-center gap-x-2 gap-y-1 font-display text-2xl leading-tight tracking-tight">
                <Sparkles size={17} aria-hidden="true" className="shrink-0 text-accent" />
                问 AI
                <kbd className="tabular-nums hidden rounded-row border border-line px-1.5 font-sans text-[13px] tracking-normal text-muted md:inline">Ctrl K</kbd>
              </h2>
              <p className="mt-1 text-[13px] leading-relaxed text-muted">基于当前页面快速提问（已接入智慧库）</p>
            </div>
            <div className="flex shrink-0 items-center gap-1">
              {session && (
                <button
                  type="button"
                  onClick={() => {
                    close();
                    navigate(`/?session=${encodeURIComponent(session.id)}`);
                  }}
                  className="editorial-press inline-flex min-h-11 items-center whitespace-nowrap rounded-control px-2 text-[13px] font-medium text-accent hover:bg-surface"
                >
                  在首页继续
                </button>
              )}
              <button
                type="button"
                aria-label="关闭问 AI 面板"
                onClick={close}
                className="editorial-press flex h-11 w-11 shrink-0 items-center justify-center rounded-control text-muted hover:bg-surface hover:text-text"
              >
                <X size={20} aria-hidden="true" />
              </button>
            </div>
          </header>

          {contextVisible && (
            <div className="shrink-0 px-4 pt-3">
              <div className="flex min-w-0 items-center gap-2 rounded-control border border-line bg-[color:color-mix(in_srgb,var(--surface)_80%,transparent)] pl-3 pr-1 text-[13px] text-muted">
                <span className="min-w-0 flex-1 truncate" title={`上下文：${contextText}`}>
                  上下文：{contextText}
                </span>
                <button
                  type="button"
                  aria-label="关闭当前上下文（本次不发送）"
                  onClick={() => setDismissedKey(contextKey)}
                  className="editorial-press flex h-11 w-11 shrink-0 items-center justify-center rounded-control text-muted hover:bg-active hover:text-text"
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
                  className="editorial-press mt-3"
                  onClick={retryInitialize}
                >
                  重试
                </Button>
              </div>
            ) : !messages.length && !streaming ? (
              <div className="mx-auto flex min-h-full max-w-[32ch] flex-col justify-center px-2 py-8">
                <p className="font-display text-2xl leading-tight tracking-tight text-text">有问题，随时问</p>
                <p className="mt-2 text-sm leading-relaxed text-muted">
                  当前页面会自动作为上下文，例如「这里的定义怎么理解？」
                </p>
              </div>
            ) : (
              <div className="min-w-0 space-y-5">
                {messages.map((message, index) => (
                  <MessageBubble key={message.id || index} message={message} />
                ))}
                {streaming && (
                  <>
                    <MessageBubble message={streaming.user} />
                    <MessageBubble message={streaming.assistant} streaming activeStage={streaming.activeStage} />
                  </>
                )}
              </div>
            )}
          </div>

          <div className="shrink-0 px-4 pb-[max(12px,env(safe-area-inset-bottom))] pt-2">
            {locked ? <p role="status" data-exam-ask-lock className="py-2 text-[13px] text-muted">{EXAM_ASK_LOCK_TEXT}</p> : <>
            {sendError && <p role="alert" className="mb-2 text-[13px] text-negative">{sendError}</p>}
            <div className="editorial-surface flex min-w-0 items-end gap-2 rounded-panel border border-line bg-ground p-1.5 focus-within:border-accent">
              <textarea
                ref={inputRef}
                aria-label="问 AI 输入框"
                rows={1}
                className="min-h-11 max-h-32 w-full min-w-0 resize-none !border-0 !bg-transparent !px-2 !py-2.5 !text-base !shadow-none focus:!outline-none focus-visible:!outline-none"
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
                  className="editorial-press h-11 w-11 shrink-0 !px-0"
                  onClick={stop}
                >
                  <Square size={15} aria-hidden="true" />
                </Button>
              ) : (
                <Button
                  aria-label="发送"
                  className="editorial-press h-11 w-11 shrink-0 !px-0"
                  disabled={!session || loadingSession || Boolean(initError) || !draft.trim()}
                  onClick={() => void send()}
                >
                  <Send size={16} aria-hidden="true" />
                </Button>
              )}
            </div>
            <p className="mt-1.5 px-1 text-[13px] text-muted">Enter 发送 · Shift+Enter 换行</p>
            </>}
          </div>
        </section>
      </div>
    </dialog>
  );
}
