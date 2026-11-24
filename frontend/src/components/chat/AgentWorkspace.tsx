import { useEffect, useState, type ReactNode } from "react";
import { ArrowDown, Bookmark, ChevronDown, Compass, Download, GitCompare, MessageSquare, PanelRightClose, PanelRightOpen, Pencil, Plus, Quote, RefreshCw, Sparkles, Trash2, X } from "lucide-react";
import { api } from "../../api/client";
import type { QuoteCategoryFilter, TodayQuote } from "../../api/types";
import { Button } from "../Button";
import { ChatMessageItem } from "../ChatMessageItem";
import { ConfirmActionDialog } from "../ConfirmActionDialog";
import { Skeleton } from "../Skeleton";
import { Spinner } from "../Spinner";
import { useToast } from "../Toast";
import { AgentComposer } from "./AgentComposer";
import { DiagnosisProgressRail } from "./DiagnosisProgressRail";
import { MicroCheckCard } from "./MicroCheckCard";
import { SessionActionBar } from "./SessionActionBar";
import { previousUserContent, useAgentChat } from "./useAgentChat";

const STARTER_PROMPTS = [
  { prompt: "梳理我最近资料里的核心概念框架", Icon: Compass },
  { prompt: "结合我的薄弱点出 2 道针对性练习题", Icon: Sparkles },
  { prompt: "帮我对比容易混淆的知识点", Icon: GitCompare },
];

interface AgentWorkspaceProps {
  embedded?: boolean;
  rightSidebar?: ReactNode;
  rightOpen?: boolean;
  rightSummary?: string;
  onToggleRight?: () => void;
}

/**
 * Antigravity 风格主工作区：外层浅底顶栏 + 左侧/底端圆角纯白内嵌画布 + 右侧可滑出检查栏。
 */
export function AgentWorkspace({
  rightSidebar,
  rightOpen = false,
  rightSummary,
  onToggleRight,
}: AgentWorkspaceProps) {
  const chat = useAgentChat();
  const toast = useToast();
  const [renaming, setRenaming] = useState(false);
  const [quoteEnabled, setQuoteEnabled] = useState(true);
  const [quoteCategory, setQuoteCategory] = useState<QuoteCategoryFilter | undefined>(undefined);
  const [todayQuote, setTodayQuote] = useState<TodayQuote | null>(null);
  const [quoteLoading, setQuoteLoading] = useState(false);
  const [quotedText, setQuotedText] = useState("");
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
    <div className="flex h-full min-h-0 min-w-0 flex-1 flex-col overflow-hidden bg-canvas">
      {/* 外层一体顶栏：无下割线，直接悬在纯白内嵌画布上方 */}
      <header className="relative flex h-11 shrink-0 items-center justify-between gap-2 px-4">
        <div className="flex min-w-0 items-center gap-1.5">
          <span className="hidden text-xs text-muted sm:inline">学习工作台</span>
          <span className="hidden text-xs text-muted/60 sm:inline">/</span>
          <button
            type="button"
            aria-expanded={chat.sessionsOpen}
            onClick={() => chat.setSessionsOpen((v) => !v)}
            className="inline-flex min-w-0 max-w-[260px] items-center gap-1.5 rounded-control px-2 py-1 text-sm font-medium text-text hover:bg-ground/80"
          >
            <MessageSquare size={14} className="shrink-0 text-accent" aria-hidden="true" />
            <span className="truncate">{chat.current?.title ?? "新对话"}</span>
            <ChevronDown size={13} className={`shrink-0 text-muted transition-transform ${chat.sessionsOpen ? "rotate-180" : ""}`} />
          </button>

          {chat.current && (
            <button
              type="button"
              title="重命名当前会话"
              onClick={() => setRenaming((v) => !v)}
              className="hidden h-7 w-7 items-center justify-center rounded-control text-muted hover:bg-ground/80 hover:text-text sm:inline-flex"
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
              className="hidden h-8 w-8 items-center justify-center rounded-control text-muted hover:bg-ground/80 hover:text-text sm:inline-flex"
            >
              <Download size={15} />
            </button>
          )}
          <Button
            variant="ghost"
            className="!min-h-8 !px-2.5 !py-1 text-xs hover:!bg-ground/80"
            disabled={chat.locked}
            onClick={() => void chat.create()}
          >
            <Plus size={14} aria-hidden="true" />
            新对话
          </Button>
          {onToggleRight && (
            <button
              type="button"
              aria-label={rightOpen ? "收起右侧学习栏" : "展开右侧学习栏"}
              title={rightOpen ? "收起学习概览" : "展开学习概览"}
              aria-expanded={rightOpen}
              onClick={onToggleRight}
              className={`inline-flex h-8 items-center gap-1.5 rounded-control px-2 text-xs transition-colors ${
                rightOpen ? "bg-ground text-text shadow-xs" : "text-muted hover:bg-ground/80 hover:text-text"
              }`}
            >
              {!rightOpen && rightSummary && (
                <span className="hidden rounded bg-ground/90 px-1.5 py-0.5 text-[11px] font-medium text-accent sm:inline">
                  {rightSummary}
                </span>
              )}
              {rightOpen ? <PanelRightClose size={15} /> : <PanelRightOpen size={15} />}
            </button>
          )}
        </div>

        {/* 轻量悬浮会话列表 */}
        {chat.sessionsOpen && (
          <div className="animate-popover-down absolute left-4 top-10 z-20 w-72 rounded-panel border border-line bg-ground p-2 shadow-float">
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
                      disabled={chat.locked || chat.messageLoading}
                      onClick={() => void chat.choose(session)}
                      className="min-w-0 flex-1 truncate px-2.5 py-2 text-left text-xs"
                    >
                      {session.title}
                    </button>
                    <button
                      type="button"
                      disabled={chat.locked}
                      aria-label={`删除会话 ${session.title}`}
                      onClick={() => chat.requestRemove(session)}
                      className="flex h-7 w-7 shrink-0 items-center justify-center rounded-row text-muted hover:text-negative"
                    >
                      <Trash2 size={13} />
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </header>

      {/* 按需展开的标题重命名条 */}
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

      {/* 主区域：圆角纯白内嵌对话画布 + 右侧滑出学习栏 */}
      <div className="flex min-h-0 min-w-0 flex-1 overflow-hidden">
        <div
          className={`flex min-h-0 min-w-0 flex-1 flex-col border-l border-t border-line/60 bg-ground transition-[border-radius] duration-300 ${
            rightOpen && rightSidebar ? "rounded-t-2xl border-r" : "rounded-tl-2xl"
          }`}
        >
          {/* 智慧库降级范围提示条：极轻、不抢占主画布 */}
          {chat.activeWisdom?.degraded && (
            <div
              role="status"
              className="flex shrink-0 items-center justify-between gap-2 border-b border-line/60 bg-surface/50 px-4 py-1.5 text-xs text-muted"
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

          {/* S2-C 会话上方 Codex 风格工作台建议条（仅作视觉便利入口） */}
          <SessionActionBar items={chat.topActions} onDismiss={chat.dismissActions} />

          {/* 居中对话流（移除 tabIndex={0}，消除点击空白出的绿色聚焦边框） */}
          <div className="relative flex min-h-0 flex-1 flex-col">
            <div
              ref={chat.scrollRef}
              onScroll={() => {
                chat.handleScroll();
                if (selectionQuote) setSelectionQuote(null);
              }}
              onMouseUp={updateSelectionQuote}
              aria-label="对话消息"
              className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 py-6 sm:px-6"
            >
              <div className="mx-auto max-w-3xl space-y-5">
                {chat.messageLoading ? (
                  <Skeleton rowClassName="h-20" />
                ) : chat.messageError ? (
                  <div role="alert" className="flex items-center gap-3 py-4 text-sm text-negative">
                    消息加载失败
                    <Button variant="secondary" onClick={() => chat.current && void chat.choose(chat.current)}>重试</Button>
                  </div>
                ) : !chat.messages.length && !chat.stream ? (
                  <div className="mx-auto max-w-xl py-20 text-center">
                    <img src="/icon.svg" alt="" aria-hidden="true" width={36} height={36} className="mx-auto mb-3 rounded-[10px]" />
                    <h2 className="text-xl font-semibold tracking-tight text-text">今天想学点什么？</h2>

                    {/* 今日名言：替换 AI 说明书式副标题 */}
                    {quoteEnabled && todayQuote?.quote && (
                      <div className="group/quote mt-4 inline-flex flex-col items-center">
                        <p className="max-w-lg text-sm leading-relaxed text-muted">
                          “{todayQuote.quote.text}”
                        </p>
                        <div className="mt-1.5 flex items-center gap-2 text-xs text-muted/75">
                          <span>— {todayQuote.quote.author}</span>
                          <button
                            type="button"
                            onClick={() => void toggleQuoteFavorite()}
                            title={todayQuote.favorite ? "取消收藏名言" : "收藏名言"}
                            className={`inline-flex items-center gap-0.5 rounded px-1.5 py-0.5 transition-colors hover:bg-surface ${
                              todayQuote.favorite ? "text-accent" : "opacity-60 hover:opacity-100"
                            }`}
                          >
                            <Bookmark size={11} fill={todayQuote.favorite ? "currentColor" : "none"} />
                          </button>
                          <button
                            type="button"
                            onClick={switchQuoteCategory}
                            disabled={quoteLoading}
                            title="换一句名言"
                            className="inline-flex items-center rounded px-1 py-0.5 opacity-60 transition-opacity hover:bg-surface hover:opacity-100"
                          >
                            <RefreshCw size={11} className={quoteLoading ? "animate-spin" : ""} />
                          </button>
                        </div>
                      </div>
                    )}
                  </div>
                ) : (
                  chat.messages.map((message, index) => (
                    <ChatMessageItem
                      key={message.id}
                      message={message}
                      defaultSubjectId={chat.current?.document_ids.map((id) => chat.documents.find((doc) => doc.id === id)?.subject_id).find((id): id is string => !!id)}
                      question={message.role === "assistant" ? previousUserContent(chat.messages, index) : undefined}
                      actionsDisabled={chat.locked}
                      onImported={chat.documentImported}
                      onAskVariant={chat.askVariant}
                      onSendPrompt={(prompt) => void chat.send({ content: prompt })}
                      onRecallMessage={(m) => void chat.recallMessage(m)}
                      onEditMessage={(m, next) => void chat.editMessage(m, next)}
                    />
                  ))
                )}

                {chat.stream && (
                  <>
                    <ChatMessageItem message={chat.stream.user} onImported={chat.documentImported} />
                    <ChatMessageItem
                      message={chat.stream.assistant}
                      streaming
                      activeStage={chat.stream.activeStage}
                      question={chat.stream.user.content}
                      actionsDisabled={chat.locked}
                      onImported={chat.documentImported}
                      onAskVariant={chat.askVariant}
                    />
                  </>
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

          {/* 底部一体化输入区：同一张纯白画布，无横线切割 */}
          <div className="shrink-0 px-4 pb-5 pt-2 sm:px-6">
            {chat.activeWisdom?.micro_check ? (
              <div className="mx-auto mb-2.5 w-full max-w-3xl">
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
              <div className="mx-auto mb-2.5 w-full max-w-3xl">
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
            {!chat.messages.length && !chat.stream && !chat.messageLoading && !chat.messageError && (
              <div className="mx-auto mb-2.5 w-full max-w-3xl space-y-0.5">
                {STARTER_PROMPTS.map(({ prompt, Icon }) => (
                  <button
                    key={prompt}
                    type="button"
                    onClick={() => {
                      chat.setDraft(prompt);
                      chat.textarea.current?.focus();
                    }}
                    className="flex w-full items-center gap-2.5 rounded-row px-2.5 py-2 text-left text-[13px] text-muted transition-colors hover:bg-surface/80 hover:text-text"
                  >
                    <Icon size={15} className="shrink-0 text-muted/80" aria-hidden="true" />
                    <span className="truncate">{prompt}</span>
                  </button>
                ))}
              </div>
            )}
            <AgentComposer
              textareaRef={chat.textarea}
              draft={chat.draft}
              onDraftChange={chat.setDraft}
              onSend={(payload) => void chat.send(payload)}
              quotedText={quotedText}
              onClearQuote={() => setQuotedText("")}
              sending={chat.sending}
              disabled={chat.locked || chat.messageLoading || chat.messageError}
              stream={chat.stream}
              documents={chat.documents}
              scope={chat.scope}
              onScopeChange={chat.setScope}
              answerMode={chat.answerMode}
              onAnswerModeChange={chat.changeMode}
              webMode={chat.webMode}
              onWebModeChange={chat.changeWebMode}
              usage={chat.usage}
              exhausted={chat.exhausted}
            />
          </div>
        </div>

        {/* 右侧可滑出学习检查栏 */}
        {rightSidebar && (
          <aside
            aria-label="今日学习概览"
            aria-hidden={!rightOpen}
            className={`hidden h-full shrink-0 overflow-hidden bg-canvas transition-[width,opacity] duration-[320ms] ease-[cubic-bezier(0.32,0.72,0,1)] motion-reduce:transition-none md:block ${
              rightOpen ? "w-[310px] opacity-100" : "pointer-events-none w-0 opacity-0"
            }`}
          >
            <div
              className={`h-full w-[310px] overflow-y-auto overscroll-contain px-4 pb-5 pt-1 transition-transform duration-[320ms] ease-[cubic-bezier(0.32,0.72,0,1)] motion-reduce:transition-none ${
                rightOpen ? "translate-x-0" : "translate-x-6"
              }`}
            >
              {rightSidebar}
            </div>
          </aside>
        )}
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
