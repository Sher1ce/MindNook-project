import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Send, Sparkles, X } from "lucide-react";
import { api } from "../../api/client";
import type { AssistantAnswer } from "../../api/types";
import { actionLink, citationLink } from "../../utils/assistantView";
import { Button } from "../Button";
import { MarkdownAnswer } from "../MarkdownAnswer";
import { Spinner } from "../Spinner";

interface Turn { id: string; question: string; answer?: AssistantAnswer; error?: string; loading: boolean }

/**
 * 首页「问 AI」= 全局学习助手（Q9）：带 surface="home" + 空 anchors 提问，
 * 回答渲染 answer_md + 可点引用 + 建议动作（只跳转；写操作仍由目标页二次确认）。
 */
export function AssistantAskPanel({ onClose }: { onClose: () => void }) {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [draft, setDraft] = useState("");
  const busy = turns.some((turn) => turn.loading);
  const scrollRef = useRef<HTMLDivElement>(null);
  const dialogRef = useRef<HTMLDialogElement>(null);

  // 原生 dialog 必须显式 showModal，否则只有 DOM 没有浮层（Esc/遮罩行为也交给它）。
  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog || dialog.open) return;
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    dialog.showModal();
    return () => {
      document.body.style.overflow = overflow;
      if (dialog.open) dialog.close();
    };
  }, []);

  async function submit() {
    const question = draft.trim();
    if (!question || busy) return;
    const id = `${Date.now()}`;
    setDraft("");
    setTurns((old) => [...old, { id, question, loading: true }]);
    try {
      const answer = await api.askAssistant({ surface: "home", anchors: {}, question });
      setTurns((old) => old.map((turn) => (turn.id === id ? { ...turn, answer, loading: false } : turn)));
    } catch (cause) {
      const message = cause instanceof Error ? cause.message : "回答失败，请稍后重试。";
      setTurns((old) => old.map((turn) => (turn.id === id ? { ...turn, error: message, loading: false } : turn)));
    } finally {
      requestAnimationFrame(() => scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight }));
    }
  }

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby="assistant-panel-title"
      onCancel={(event) => { event.preventDefault(); onClose(); }}
      onClick={(event) => { if (event.target === event.currentTarget) onClose(); }}
      className="quick-ask-dialog fixed inset-0 m-0 h-dvh max-h-none w-full max-w-none overflow-hidden border-0 bg-transparent p-0 text-text"
    >
      <div className="flex h-full w-full justify-end" onClick={(event) => { if (event.target === event.currentTarget) onClose(); }}>
        <section aria-label="问 AI"
          className="quick-ask-surface flex h-full w-full min-w-0 flex-col bg-ground shadow-float md:max-w-[460px] md:border-l md:border-line">
          <header className="flex shrink-0 items-start justify-between gap-3 border-b border-line px-4 pb-3 pt-[max(12px,env(safe-area-inset-top))]">
            <div className="min-w-0">
              <h2 id="assistant-panel-title" className="flex items-center gap-2 text-base font-semibold">
                <Sparkles size={17} aria-hidden="true" className="shrink-0 text-accent" />学习总管
              </h2>
              <p className="mt-0.5 text-[13px] text-muted">基于今日任务、进度、薄弱点与到期复习回答</p>
            </div>
            <button type="button" aria-label="关闭问 AI 面板" onClick={onClose}
              className="flex h-11 w-11 shrink-0 items-center justify-center rounded-row text-muted hover:text-text">
              <X size={20} aria-hidden="true" />
            </button>
          </header>

          <div ref={scrollRef} role="log" aria-label="学习总管回答" aria-live="polite" className="min-h-0 flex-1 space-y-3 overflow-y-auto overscroll-contain p-4">
            {turns.length === 0 && (
              <div className="rounded-panel border border-line bg-surface p-4 text-[13px] leading-6 text-muted">
                可以问：「我今天该学什么」「哪里薄弱」「先复习还是先看新课」。
                回答只读你的学习事实；建议动作点一下只会跳转，不会直接改数据。
              </div>
            )}
            {turns.map((turn) => (
              <article key={turn.id} className="min-w-0 space-y-2">
                <p className="min-w-0 break-words rounded-panel bg-active px-3 py-2 text-sm text-text">{turn.question}</p>
                {turn.loading ? (
                  <p role="status" className="flex items-center gap-2 text-[13px] text-muted"><Spinner />正在整理你的学习事实…</p>
                ) : turn.error ? (
                  <p role="alert" className="break-words rounded-panel border border-line bg-ground px-3 py-2 text-[13px] text-negative">{turn.error}</p>
                ) : turn.answer ? (
                  <div className="min-w-0 space-y-2">
                    {turn.answer.degraded && (
                      <p role="status" className="rounded-row bg-surface px-3 py-2 text-[13px] text-warning">
                        仅文字回答：本次没有可引用的来源，下面的结论不含引用，请谨慎参考。
                      </p>
                    )}
                    <div className="min-w-0 rounded-panel border border-line bg-ground px-3 py-2">
                      <MarkdownAnswer content={turn.answer.answer_md} />
                    </div>
                    {turn.answer.citations.length > 0 && (
                      <div className="min-w-0">
                        <p className="mb-1 text-[13px] text-muted">依据</p>
                        <ul className="flex min-w-0 flex-wrap gap-1.5">
                          {turn.answer.citations.map((citation, index) => {
                            const link = citationLink(citation);
                            return (
                              <li key={`${citation.source}-${index}`} className="min-w-0">
                                <Link to={link.href}
                                  className="inline-flex min-h-9 max-w-[16rem] items-center truncate rounded-control border border-line px-2 text-[13px] text-accent hover:border-control">
                                  <span className="shrink-0">{link.label}</span>
                                  <span className="num ml-1 min-w-0 truncate text-muted">{citation.locator}</span>
                                </Link>
                              </li>
                            );
                          })}
                        </ul>
                      </div>
                    )}
                    {turn.answer.suggested_actions.length > 0 && (
                      <div className="flex min-w-0 flex-wrap gap-2">
                        {turn.answer.suggested_actions.map((action, index) => {
                          const link = actionLink(action);
                          return (
                            <Link key={`${action.kind}-${index}`} to={link.href}
                              className="inline-flex min-h-11 items-center rounded-control border border-line bg-ground px-3 text-[13px] font-medium text-accent hover:border-control">
                              {link.label}
                            </Link>
                          );
                        })}
                      </div>
                    )}
                  </div>
                ) : null}
              </article>
            ))}
          </div>

          <div className="shrink-0 border-t border-line p-3">
            <div className="flex min-w-0 items-end gap-2">
              <textarea
                aria-label="向学习总管提问"
                rows={2}
                className="min-w-0 flex-1 resize-none"
                placeholder="问：今天该学什么 / 哪里薄弱…"
                value={draft}
                onChange={(event) => setDraft(event.target.value)}
                onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey) { event.preventDefault(); void submit(); } }}
              />
              <Button aria-label="发送问题" disabled={!draft.trim() || busy} onClick={() => void submit()}>
                <Send size={16} aria-hidden="true" />
              </Button>
            </div>
          </div>
        </section>
      </div>
    </dialog>
  );
}
