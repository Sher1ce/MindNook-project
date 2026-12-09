import { useEffect, useRef, useState, type ReactNode } from "react";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { ArrowDown, ArrowUpRight, Bookmark, ChevronDown, Compass, Download, GitCompare, MessageSquare, PanelRightClose, PanelRightOpen, Pencil, Quote, RefreshCw, Sparkles, Trash2, X } from "lucide-react";
import { api } from "../../api/client";
import type { Citation, QuoteCategoryFilter, TodayQuote } from "../../api/types";
import { Button } from "../Button";
import { ChatMessageItem, useTurnActions } from "./ChatMessageItem";
import { ConfirmActionDialog } from "../ConfirmActionDialog";
import { Skeleton } from "../Skeleton";
import { Spinner } from "../Spinner";
import { WebSources } from "../WebSources";
import { useToast } from "../Toast";
import { AgentComposer } from "./AgentComposer";
import { DiagnosisProgressRail } from "./DiagnosisProgressRail";
import { MicroCheckCard } from "./MicroCheckCard";
import { SessionActionBar } from "./SessionActionBar";
import { SubagentWorkbenchPanel, extractSubagentTasks } from "./SubagentWorkbenchPanel";
import { previousUserContent, useAgentChat } from "./useAgentChat";
import { uiSpring } from "./motion";

const STARTER_PROMPTS = [
  { title: "梳理概念", prompt: "梳理我最近资料里的核心概念框架", Icon: Compass },
  { title: "针对性练习", prompt: "结合我的薄弱点出 2 道针对性练习题", Icon: Sparkles },
  { title: "辨析知识点", prompt: "帮我对比容易混淆的知识点", Icon: GitCompare },
];

interface AgentWorkspaceProps {
  topContent?: ReactNode;
  embedded?: boolean;
  rightSidebar?: ReactNode;
  rightOpen?: boolean;
  rightSummary?: string;
  onToggleRight?: () => void;
}

export function AgentWorkspace({
  topContent,
  rightSidebar,
  rightOpen = false,
  rightSummary,
  onToggleRight,
}: AgentWorkspaceProps) {
  const chat = useAgentChat();
  const reduceMotion = useReducedMotion();
  const toast = useToast();
  const [renaming, setRenaming] = useState(false);
  const [quoteEnabled, setQuoteEnabled] = useState(true);
  const [quoteCategory, setQuoteCategory] = useState<QuoteCategoryFilter | undefined>(undefined);
  const [todayQuote, setTodayQuote] = useState<TodayQuote | null>(null);
  const [quoteLoading, setQuoteLoading] = useState(false);
  const sessionId = chat.current?.id ?? "";
  const [quotes, setQuotes] = useState<Record<string, string>>({});
  const quotedText = quotes[sessionId] ?? "";
  const setQuotedText = (text: string) => setQuotes((old) => ({ ...old, [sessionId]: text }));
  const [source, setSource] = useState<{ sessionId: string; messageIndex: number; selectedCitation?: Citation } | null>(null);
  const [localRightOpen, setLocalRightOpen] = useState(false);
  const displayedMessages = chat.stream ? [...chat.messages, chat.stream.user, chat.stream.assistant] : chat.messages;
  const subagentTasks = extractSubagentTasks(displayedMessages, Boolean(chat.stream));
  const hasSubagents = subagentTasks.length > 0;
  const effectiveRightOpen = onToggleRight ? rightOpen : localRightOpen;
  const handleToggleRight = onToggleRight ?? (() => setLocalRightOpen((v) => !v));
  const sourceMessage = source?.sessionId === sessionId ? displayedMessages[source.messageIndex] : undefined;
  const selectedCitation = sourceMessage ? source?.selectedCitation : undefined;
  const sourceTrigger = useRef<HTMLElement | null>(null);
  const sourceClose = useRef<HTMLButtonElement>(null);
  const empty = Boolean(sessionId) && !chat.loading && !chat.messageLoading && !chat.messageError && !displayedMessages.length && !chat.sending;
  const latestUser = [...displayedMessages].reverse().find((message) => message.role === "user");
  const defaultSubjectId = chat.current?.document_ids.map((id) => chat.documents.find((doc) => doc.id === id)?.subject_id).find((id): id is string => !!id);
  const turnActions = useTurnActions({
    openSource, onImported: chat.documentImported, onAskVariant: chat.askVariant,
    onSendPrompt: (prompt) => void chat.send({ content: prompt }),
    onRecall: (id) => { setSource(null); void chat.recallMessage(id); },
    onEditMessage: (message, next) => { setSource(null); void chat.editMessage(message, next); },
  });

  useEffect(() => {
    if (effectiveRightOpen || source && source.sessionId === sessionId) window.dispatchEvent(new Event("mindnook:collapse-sidebar"));
  }, [effectiveRightOpen, source, sessionId]);

  useEffect(() => {
    if (source?.sessionId === sessionId) sourceClose.current?.focus({ preventScroll: true });
  }, [source, sessionId]);

  function openSource(messageIndex: number, citation?: Citation) {
    sourceTrigger.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    setSource({ sessionId, messageIndex, selectedCitation: citation });
  }
  function closeSource() {
    setSource(null);
    requestAnimationFrame(() => {
      const trigger = sourceTrigger.current;
      if (trigger?.isConnected) trigger.focus({ preventScroll: true });
    });
  }
  const [selectionQuote, setSelectionQuote] = useState<{ text: string; top: number; left: number } | null>(null);
  function updateSelectionQuote() {
    const sel = window.getSelection();
    const container = chat.scrollRef.current;
    if (!sel || sel.isCollapsed || !container) {
      setSelectionQuote(null);
      return;
    }
    const text = sel.toString().trim();
    if (text.length < 2 || !sel.anchorNode || !container.contains(sel.anchorNode)) {
      setSelectionQuote(null);
      return;
    }
    const rect = sel.getRangeAt(0).getBoundingClientRect();
    if (!rect.width && !rect.height) {
      setSelectionQuote(null);
      return;
    }
    setSelectionQuote({
      text: text.slice(0, 400),
      top: Math.max(12, rect.top - 38),
      left: Math.min(window.innerWidth - 116, Math.max(12, rect.left + rect.width / 2 - 48)),
    });
  }

  useEffect(() => {
    let active = true;
    void api.quotePreferences()
      .then((prefs) => {
        if (!active) return;
        setQuoteEnabled(prefs.quote_enabled !== false);
        if (prefs.quote_categories && prefs.quote_categories !== "all") {
          setQuoteCategory(prefs.quote_categories);
        }
      })
      .catch(() => undefined);
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (!quoteEnabled) {
      setTodayQuote(null);
      return;
    }
    let active = true;
    setQuoteLoading(true);
    void api.todayQuote(quoteCategory)
      .then((data) => { if (active) setTodayQuote(data); })
      .catch(() => { if (active) setTodayQuote(null); })
      .finally(() => { if (active) setQuoteLoading(false); });
    return () => { active = false; };
  }, [quoteEnabled, quoteCategory]);

  async function toggleQuoteFavorite() {
    if (!todayQuote?.quote) return;
    try {
      const res = todayQuote.favorite
        ? await api.unfavoriteQuote(todayQuote.quote.id)
        : await api.favoriteQuote(todayQuote.quote.id);
      setTodayQuote((prev) => (prev ? { ...prev, favorite: res.favorite } : prev));
      toast(res.favorite ? "已收藏这句名言" : "已取消收藏", "success");
    } catch (error) {
      toast(error);
    }
  }
  function switchQuoteCategory() {
    if (quoteLoading || !todayQuote?.quote) return;
    setQuoteCategory(todayQuote.quote.category === "inspiration" ? "reflection" : "inspiration");
  }
  return (
    <div className="editorial-ui flex h-full min-h-0 min-w-0 flex-1 flex-col overflow-hidden bg-canvas">
      <header className="relative z-10 flex min-h-14 shrink-0 items-center justify-between gap-2 px-3 sm:px-6">
        <div className="flex min-w-0 items-center gap-1 sm:gap-2">
          <h1 className="shrink-0 font-display text-xl leading-tight tracking-[-0.02em] text-text sm:text-2xl">学习工作台</h1>
          <span aria-hidden="true" className="hidden h-4 w-px shrink-0 bg-line sm:block" />
          <button
            type="button"
            aria-expanded={chat.sessionsOpen}
            onClick={() => chat.setSessionsOpen((v) => !v)}
            className="editorial-press inline-flex min-h-9 min-w-0 max-w-[260px] items-center gap-1 rounded-control px-1.5 text-[13px] font-medium text-muted hover:bg-surface hover:text-text sm:gap-1.5 sm:px-2"
          >
            <MessageSquare size={14} className="hidden shrink-0 text-accent sm:block" aria-hidden="true" />
            <span className="truncate">{chat.current?.title ?? "新对话"}</span>
            <ChevronDown size={13} aria-hidden="true" className={`shrink-0 text-muted ${chat.sessionsOpen ? "rotate-180" : ""}`} />
          </button>

          {chat.current && (
            <button
              type="button"
              title="重命名当前会话"
              onClick={() => setRenaming((v) => !v)}
              className="editorial-press hidden h-9 w-9 shrink-0 items-center justify-center rounded-control text-muted hover:bg-surface hover:text-text sm:inline-flex"
            >
              <Pencil size={13} />
            </button>
          )}
        </div>

        <div className="flex shrink-0 items-center gap-1.5">
          {chat.current && chat.messages.length > 0 && (
            <button
              type="button"
              title="导出对话为 Markdown"
              disabled={chat.locked || chat.messageLoading}
              onClick={() => {
                if (!chat.current) return;
                const md = chat.messages.map((m) => `## ${m.role === "user" ? "我" : "AI"}\n\n${m.content}`).join("\n\n");
                const safeTitle = (chat.current.title || "对话记录").replace(/[\\/:*?"<>|]/g, "_").trim() || "对话记录";
                const filename = `${safeTitle}.md`;
                const pyApi = (window as Window & {
                  pywebview?: { api?: { save_markdown?: (name: string, content: string) => Promise<{ saved?: boolean; cancelled?: boolean; path?: string; error?: string }> } };
                }).pywebview?.api;
                if (pyApi?.save_markdown) {
                  void pyApi.save_markdown(filename, md).then((res) => {
                    if (res?.saved) toast("已导出 Markdown 对话记录。", "success");
                    else if (res && !res.cancelled) toast(res.error || "导出 Markdown 失败。");
                  }).catch(() => toast("导出 Markdown 失败。"));
                  return;
                }
                const url = URL.createObjectURL(new Blob([md], { type: "text/markdown;charset=utf-8" }));
                const link = document.createElement("a");
                link.href = url;
                link.download = filename;
                document.body.appendChild(link);
                link.click();
                link.remove();
                window.setTimeout(() => URL.revokeObjectURL(url), 1000);
                toast("已开始导出 Markdown 对话记录。", "success");
              }}
              className="editorial-press hidden h-9 w-9 items-center justify-center rounded-control text-muted hover:bg-surface hover:text-text disabled:opacity-50 sm:inline-flex"
            >
              <Download size={15} />
            </button>
          )}
          {(onToggleRight || hasSubagents) && (
            <button
              type="button"
              aria-label={effectiveRightOpen ? "收起右侧学习栏" : "展开右侧学习栏"}
              title={effectiveRightOpen ? "收起学习概览" : "展开学习概览"}
              aria-expanded={effectiveRightOpen}
              onClick={handleToggleRight}
              className={`editorial-press inline-flex h-9 items-center gap-1.5 rounded-control px-2 text-[13px] ${
                effectiveRightOpen ? "bg-active text-text" : "text-muted hover:bg-surface hover:text-text"
              }`}
            >
              {hasSubagents && (
                <span className="tabular-nums rounded-control bg-accent/15 px-1.5 py-0.5 text-[11px] font-medium text-accent">
                  协作 {subagentTasks.filter((t) => t.status === "done").length}/{subagentTasks.length}
                </span>
              )}
              {!effectiveRightOpen && !hasSubagents && rightSummary && (
                <span className="tabular-nums hidden max-w-32 truncate font-medium text-accent lg:inline">
                  {rightSummary}
                </span>
              )}
              {effectiveRightOpen ? <PanelRightClose size={15} /> : <PanelRightOpen size={15} />}
            </button>
          )}
        </div>
        <AnimatePresence>
        {chat.sessionsOpen && (
          <motion.div initial={{ opacity: 0, y: reduceMotion ? 0 : -4 }} animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: reduceMotion ? 0 : -4, pointerEvents: "none" }} transition={uiSpring}
            className="editorial-surface absolute left-3 top-full mt-1 w-72 max-w-[calc(100%-1.5rem)] rounded-panel border border-line bg-ground p-2 sm:left-6">
            {chat.loading ? (
              <Skeleton rowClassName="h-9" />
            ) : chat.initError ? (
              <div className="p-2 text-xs text-negative">
                会话加载失败 <button type="button" className="underline" onClick={() => void chat.initialize()}>重试</button>
              </div>
            ) : (
              <div className="max-h-72 space-y-0.5 overflow-y-auto">
                {chat.sessions.map((session) => (
                  <div
                    key={session.id}
                    className={`flex items-center rounded-row ${chat.current?.id === session.id ? "bg-surface text-accent font-medium" : "hover:bg-surface/60"}`}
                  >
                    <button
                      type="button"
                      disabled={chat.locked}
                      onClick={() => { setSource(null); void chat.choose(session); }}
                      className="editorial-press min-w-0 flex-1 truncate rounded-row px-2.5 py-2 text-left text-[13px]"
                    >
                      {chat.activeSessionIds.includes(session.id) && <span role="img" aria-label="正在生成" className="mr-2 inline-block h-1.5 w-1.5 rounded-full bg-accent align-middle" />}
                      {session.title}
                    </button>
                    <button
                      type="button"
                      disabled={chat.locked}
                      aria-label={`删除会话 ${session.title}`}
                      onClick={() => chat.requestRemove(session)}
                      className="editorial-press flex h-8 w-8 shrink-0 items-center justify-center rounded-row text-muted hover:text-negative"
                    >
                      <Trash2 size={13} />
                    </button>
                  </div>
                ))}
              </div>
            )}
          </motion.div>
        )}
        </AnimatePresence>
      </header>
      {renaming && chat.current && (
        <div className="flex shrink-0 items-center gap-2 px-4 pb-2">
          <input
            aria-label="会话标题"
            className="h-8 min-w-0 flex-1 rounded-control border border-control bg-ground px-2.5 text-xs"
            value={chat.title}
            disabled={chat.locked}
            onChange={(event) => chat.setTitle(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") {
                void chat.rename();
                setRenaming(false);
              }
            }}
          />
          <Button
            variant="secondary"
            className="!min-h-8 !px-3 !py-1 text-xs"
            disabled={chat.locked || !chat.title.trim() || chat.title.trim() === chat.current.title}
            onClick={() => { void chat.rename(); setRenaming(false); }}
          >
            保存
          </Button>
        </div>
      )}

      {topContent}
      <div className="agent-split relative flex min-h-0 min-w-0 flex-1 overflow-hidden">
        <div className={"agent-workbench flex min-h-0 min-w-0 flex-1 flex-col" + (empty ? " agent-workbench-empty" : "")}>
          {chat.activeWisdom?.degraded && (
            <div
              role="status"
              className="flex shrink-0 items-center justify-between gap-2 bg-surface/50 px-4 py-1.5 text-xs text-muted"
            >
              <span className="min-w-0 truncate">
                {chat.activeWisdom.degraded_reason || "当前智慧库处于基础资料检索范围，可在「参考资料」中补充用途备注以精准匹配。"}
              </span>
              <button
                type="button"
                aria-label="关闭范围提示"
                onClick={chat.dismissWisdomDegraded}
                className="flex h-5 w-5 shrink-0 items-center justify-center rounded text-muted transition-colors hover:bg-ground hover:text-text"
              >
                <X size={12} />
              </button>
            </div>
          )}
          <SessionActionBar items={chat.topActions} onDismiss={chat.dismissActions} />
          <div className="agent-conversation agent-canvas-fade relative flex min-h-0 flex-1 flex-col">
            <div
              ref={chat.scrollRef}
              onScroll={() => {
                chat.handleScroll();
                if (selectionQuote) setSelectionQuote(null);
              }}
              onMouseUp={updateSelectionQuote}
              aria-label="对话消息"
              className="agent-message-scroll min-h-0 min-w-0 flex-1 overflow-y-auto overscroll-contain px-3 py-5 sm:px-6 sm:py-8"
            >
              <div className="mx-auto w-full min-w-0 max-w-4xl space-y-5 [overflow-wrap:anywhere]">
                {chat.loading || chat.messageLoading ? (
                  <Skeleton rowClassName="h-20" />
                ) : chat.messageError ? (
                  <div role="alert" className="flex items-center gap-3 py-4 text-sm text-negative">
                    消息加载失败
                    <Button variant="secondary" onClick={() => chat.current && void chat.choose(chat.current)}>重试</Button>
                  </div>
                ) : empty ? (
                  <div className="editorial-enter mx-auto max-w-2xl">
                    <div className="text-center">
                      <img src="/icon.svg" alt="" aria-hidden="true" width={36} height={36} className="mx-auto mb-3 rounded-control" />
                      <h2 className="font-display text-3xl leading-tight tracking-[-0.02em] text-text sm:text-4xl">今天想学点什么？</h2>
                      {quoteEnabled && todayQuote?.quote && (
                        <div className="mt-3 inline-flex flex-col items-center">
                          <p className="max-w-lg text-sm leading-relaxed text-muted">
                            “{todayQuote.quote.text}”
                          </p>
                          <div className="mt-1.5 flex flex-wrap items-center justify-center gap-1 text-[13px] text-muted">
                            <span>— {todayQuote.quote.author}</span>
                            <button
                              type="button"
                              onClick={() => void toggleQuoteFavorite()}
                              title={todayQuote.favorite ? "取消收藏名言" : "收藏名言"}
                              className={`editorial-press inline-flex h-8 w-8 items-center justify-center rounded-control hover:bg-surface ${
                                todayQuote.favorite ? "text-accent" : "text-muted"
                              }`}
                            >
                              <Bookmark size={11} fill={todayQuote.favorite ? "currentColor" : "none"} />
                            </button>
                            <button
                              type="button"
                              onClick={switchQuoteCategory}
                              disabled={quoteLoading}
                              title="换一句名言"
                              className="editorial-press inline-flex h-8 w-8 items-center justify-center rounded-control text-muted hover:bg-surface disabled:opacity-50"
                            >
                              <RefreshCw size={11} className={quoteLoading ? "animate-spin" : ""} />
                            </button>
                          </div>
                        </div>
                      )}
                    </div>
                  </div>
                ) : (
                  displayedMessages.map((message, index) => (
                    <ChatMessageItem
                      key={message.role === "assistant" ? `${sessionId}:${index}:${message.created_at}` : message.id}
                      message={message}
                      streaming={message === chat.stream?.assistant}
                      activeStage={message === chat.stream?.assistant ? chat.stream.activeStage : null}
                      defaultSubjectId={defaultSubjectId}
                      question={message.role === "assistant" ? previousUserContent(displayedMessages, index) : undefined}
                      actionsDisabled={chat.locked || chat.sending}
                      actions={turnActions}
                      index={index}
                      canRecall={!chat.locked && latestUser === message && (!chat.stream || message === chat.stream.user)}
                      thoughtDetail={chat.thoughtDetail}
                      canEdit={!chat.sending}
                    />
                  ))
                )}

                {chat.sending && !chat.stream && (
                  <p role="status" className="flex items-center gap-2 text-xs text-muted">
                    <Spinner /> 思考中…
                  </p>
                )}
              </div>
            </div>

            {chat.stream && !chat.following && (
              <div className="pointer-events-none absolute bottom-4 right-4">
                <Button variant="secondary" className="pointer-events-auto !min-h-8 !px-3 text-xs shadow-sm" onClick={chat.resumeFollow}>
                  <ArrowDown size={14} /> 回到底部
                </Button>
              </div>
            )}
          </div>

          <motion.div layout={reduceMotion ? false : "position"} layoutDependency={empty} transition={uiSpring}
            className="agent-dock relative z-[2] min-w-0 shrink-0 px-3 pb-[max(0.75rem,env(safe-area-inset-bottom))] pt-2 sm:px-6">
            {chat.activeWisdom?.micro_check ? (
              <div className="mx-auto mb-2.5 w-full max-w-4xl">
                <MicroCheckCard
                  check={chat.activeWisdom.micro_check}
                  diagnosis={chat.activeDiagnosis}
                  exitingDiagnosis={chat.exitingDiagnosis}
                  onExitDiagnosis={() => void chat.exitDiagnosis()}
                  onResult={chat.syncDiagnosisFromCheck}
                  onDismiss={chat.dismissMicroCheck}
                  onContinueExplain={() => {
                    chat.dismissMicroCheck();
                    void chat.send({ content: "请直接继续讲解这一步的核心思路和常见易错点。" });
                  }}
                />
              </div>
            ) : chat.activeDiagnosis ? (
              <div className="mx-auto mb-2.5 w-full max-w-4xl">
                <DiagnosisProgressRail
                  diagnosis={chat.activeDiagnosis}
                  exiting={chat.exitingDiagnosis}
                  onExitDiagnosis={() => void chat.exitDiagnosis()}
                  onDirectExplain={() => {
                    chat.dismissDiagnosis();
                    void chat.send({ content: "请直接继续讲解这一步的核心思路和常见易错点。" });
                  }}
                  onDismiss={chat.dismissDiagnosis}
                />
              </div>
            ) : null}
            <AgentComposer
              sessionId={sessionId}
              textareaRef={chat.textarea}
              draft={chat.draft}
              onDraftChange={chat.setDraft}
              onSend={(payload) => void chat.send(payload)}
              quotedText={quotedText}
              onClearQuote={() => setQuotedText("")}
              sending={chat.sending}
              disabled={chat.locked || chat.messageLoading || chat.messageError}
              onCancel={() => chat.cancelStream(sessionId)}
              documents={chat.documents}
              scope={chat.scope}
              onScopeChange={chat.setScope}
              answerMode={chat.answerMode}
              onAnswerModeChange={chat.changeMode}
              responseStyle={chat.responseStyle}
              onResponseStyleChange={chat.changeResponseStyle}
              thoughtDetail={chat.thoughtDetail}
              onThoughtDetailChange={chat.changeThoughtDetail}
              webMode={chat.webMode}
              onWebModeChange={chat.changeWebMode}
              usage={chat.usage}
              exhausted={chat.exhausted}
              unlimitedUsage={chat.unlimitedUsage}
            />
          </motion.div>
          {empty && (
            <div className="mx-auto grid w-full max-w-4xl gap-2 px-3 pb-5 sm:grid-cols-3 sm:gap-3 sm:px-6">
              {STARTER_PROMPTS.map(({ title, prompt, Icon }) => (
                <button
                  key={prompt}
                  type="button"
                  onClick={() => {
                    chat.setDraft(prompt);
                    chat.textarea.current?.focus();
                  }}
                  className="editorial-card-hover editorial-press flex min-w-0 items-start gap-2.5 rounded-panel bg-surface/70 px-3 py-2.5 text-left hover:bg-surface sm:p-4"
                >
                  <Icon size={16} className="mt-0.5 shrink-0 text-accent" aria-hidden="true" />
                  <span className="min-w-0 flex-1">
                    <span className="block text-[13px] font-medium leading-tight text-text">{title}</span>
                    <span className="mt-0.5 block text-[13px] leading-snug text-muted">{prompt}</span>
                  </span>
                  <ArrowUpRight size={14} className="shrink-0 self-center text-muted" aria-hidden="true" />
                </button>
              ))}
            </div>
          )}
        </div>

        <AnimatePresence initial={false}>
        {sourceMessage && (
          <motion.aside key="sources" aria-label="回答来源" className="agent-source-pane flex min-w-0 flex-col bg-ground !animate-none"
            initial={{ opacity: 0, x: reduceMotion ? 0 : 12 }} animate={{ opacity: 1, x: 0 }}
            exit={{ opacity: 0, x: reduceMotion ? 0 : 12, pointerEvents: "none" }} transition={uiSpring}
            onKeyDown={(event) => { if (event.key === "Escape") closeSource(); }}>
            <header className="flex items-center justify-between gap-2 px-4 py-3">
              <h2 className="font-display text-xl text-text">{selectedCitation ? "原文溯源" : "网页来源"}</h2>
              <button ref={sourceClose} type="button" aria-label="关闭来源分屏" onClick={closeSource}
                className="editorial-press flex h-10 w-10 items-center justify-center rounded-control text-muted hover:bg-surface">
                <X size={18} aria-hidden="true" />
              </button>
            </header>
            <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 pb-5 [overflow-wrap:anywhere]">
              {selectedCitation ? <>
                <h3 className="font-medium text-text">{selectedCitation.document_title}</h3>
                {selectedCitation.locator && <p className="mt-1 text-[13px] text-muted">{selectedCitation.locator}</p>}
                <blockquote className="mt-4 whitespace-pre-wrap border-l border-line pl-3 text-sm leading-relaxed text-text">
                  {selectedCitation.quote || "这条引用没有可显示的原文摘录。"}
                </blockquote>
              </> : <WebSources expanded citations={sourceMessage.web_citations} onImported={chat.documentImported} />}
            </div>
          </motion.aside>
        )}
        {(rightSidebar || hasSubagents) && !sourceMessage && effectiveRightOpen && (
          <motion.aside key="overview"
            aria-label={hasSubagents ? "协作与学习概览" : "今日学习概览"}
            initial={{ opacity: 0, x: reduceMotion ? 0 : 12 }} animate={{ opacity: 1, x: 0 }}
            exit={{ opacity: 0, x: reduceMotion ? 0 : 12, pointerEvents: "none" }} transition={uiSpring}
            className="hidden h-full w-[310px] shrink-0 overflow-hidden bg-canvas md:block"
          >
            <div className="h-full space-y-4 overflow-y-auto overscroll-contain px-4 pb-5 pt-1">
              {hasSubagents && <SubagentWorkbenchPanel tasks={subagentTasks} />}
              {rightSidebar}
            </div>
          </motion.aside>
        )}
        </AnimatePresence>
      </div>

      {selectionQuote && (
        <button
          type="button"
          style={{ top: `${selectionQuote.top}px`, left: `${selectionQuote.left}px` }}
          onMouseDown={(e) => e.preventDefault()}
          onClick={() => {
            setQuotedText(selectionQuote.text);
            setSelectionQuote(null);
            window.getSelection()?.removeAllRanges();
            chat.textarea.current?.focus();
          }}
          className="fixed z-40 inline-flex items-center gap-1.5 rounded-full border border-line bg-card px-3 py-1 text-xs font-medium text-text shadow-md transition-colors hover:border-accent hover:text-accent"
        >
          <Quote size={12} className="text-accent" />
          引用提问
        </button>
      )}

      {chat.pendingDelete && (
        <ConfirmActionDialog
          title="删除会话"
          description={`确定删除会话「${chat.pendingDelete.title}」吗？删除后无法恢复。`}
          confirmLabel="删除"
          onConfirm={() => chat.confirmRemove()}
          onClose={chat.cancelRemove}
        />
      )}
    </div>
  );
}
