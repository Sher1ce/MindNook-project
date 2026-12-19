import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { AnimatePresence, motion } from "motion/react";
import { ArrowDown, Quote, X } from "lucide-react";
import type { Citation } from "../../api/types";
import { Button } from "../Button";
import { ConfirmActionDialog } from "../ConfirmActionDialog";
import { Skeleton } from "../Skeleton";
import { AgentComposer } from "./AgentComposer";
import { AgentStarterPrompts, AgentWelcomeHero, type AgentStarterSuggestions } from "./AgentEmptyWelcome";
import { AgentRightPane, type RightCanvasTab } from "./AgentRightPane";
import { AgentWorkspaceHeader } from "./AgentWorkspaceHeader";
import { ChatMessageItem, useTurnActions } from "./ChatMessageItem";
import { ChatMessageMinimap } from "./ChatMessageMinimap";
import { DiagnosisProgressRail } from "./DiagnosisProgressRail";
import { MicroCheckCard } from "./MicroCheckCard";
import { SessionActionBar } from "./SessionActionBar";
import { extractSubagentTasks } from "./SubagentWorkbenchPanel";
import { previousUserContent, useAgentChat } from "./useAgentChat";

const RIGHT_PANE_PREF_KEY = "ai_learner_right_pane_open_v1";
const WIDE_DESKTOP_QUERY = "(min-width: 1200px)";

function readInitialRightOpen(): boolean {
  if (typeof window === "undefined") return false;
  if (!window.matchMedia(WIDE_DESKTOP_QUERY).matches) return false;
  try {
    const saved = localStorage.getItem(RIGHT_PANE_PREF_KEY);
    if (saved === "0") return false;
    if (saved === "1") return true;
  } catch {
    /* ignore */
  }
  return true;
}

function useMediaQuery(query: string): boolean {
  const [matches, setMatches] = useState(() => typeof window !== "undefined" && window.matchMedia(query).matches);
  useEffect(() => {
    const media = window.matchMedia(query);
    const sync = () => setMatches(media.matches);
    sync();
    media.addEventListener("change", sync);
    return () => media.removeEventListener("change", sync);
  }, [query]);
  return matches;
}

interface AgentWorkspaceProps {
  topContent?: ReactNode;
  embedded?: boolean;
  rightSidebar?: ReactNode;
  rightOpen?: boolean;
  continueLearningHref?: string;
  starterSuggestions?: AgentStarterSuggestions;
  onToggleRight?: () => void;
}

export function AgentWorkspace({
  topContent,
  rightSidebar,
  rightOpen = false,
  continueLearningHref,
  starterSuggestions,
  onToggleRight,
}: AgentWorkspaceProps) {
  const chat = useAgentChat();
  const isWideDesktop = useMediaQuery(WIDE_DESKTOP_QUERY);
  const isDesktop = useMediaQuery("(min-width: 1024px)");
  const reducedMotion = useMediaQuery("(prefers-reduced-motion: reduce)");
  const sessionId = chat.current?.id ?? "";
  const [quotes, setQuotes] = useState<Record<string, string>>({});
  const quotedText = quotes[sessionId] ?? "";
  const setQuotedText = (text: string) => setQuotes((old) => ({ ...old, [sessionId]: text }));
  const [source, setSource] = useState<{ sessionId: string; messageIndex: number; selectedCitation?: Citation } | null>(null);
  const [dismissedProposalSessions, setDismissedProposalSessions] = useState<Record<string, boolean>>({});
  const [localRightOpen, setLocalRightOpen] = useState<boolean>(readInitialRightOpen);
  const [canvasTab, setCanvasTab] = useState<RightCanvasTab>(() => (rightSidebar ? "overview" : "sources"));

  const displayedMessages = chat.stream ? [...chat.messages, chat.stream.user, chat.stream.assistant] : chat.messages;
  const activeProposalIndex = !sessionId || dismissedProposalSessions[sessionId]
    ? -1
    : displayedMessages.reduce(
        (found, msg, idx) => (
          msg.role === "assistant" && msg.micro_lesson_proposal && msg.micro_lesson_proposal.status !== "dismissed"
            ? idx
            : found
        ),
        -1,
      );
  const subagentTasks = extractSubagentTasks(displayedMessages, Boolean(chat.stream));
  const effectiveRightOpen = onToggleRight ? rightOpen : localRightOpen;
  const handleToggleRight = onToggleRight ?? (() => {
    setLocalRightOpen((prev) => {
      const next = !prev;
      if (typeof window !== "undefined" && window.matchMedia(WIDE_DESKTOP_QUERY).matches) {
        try { localStorage.setItem(RIGHT_PANE_PREF_KEY, next ? "1" : "0"); } catch { /* ignore */ }
      }
      return next;
    });
  });

  const sourceMessage = source?.sessionId === sessionId ? displayedMessages[source.messageIndex] : undefined;
  const selectedCitation = sourceMessage ? source?.selectedCitation : undefined;
  const sourceTrigger = useRef<HTMLElement | null>(null);
  const canvasClose = useRef<HTMLButtonElement>(null);
  const dockRef = useRef<HTMLDivElement>(null);
  const empty = Boolean(sessionId) && !chat.loading && !chat.messageLoading && !chat.messageError && !displayedMessages.length && !chat.sending;
  const latestUser = [...displayedMessages].reverse().find((message) => message.role === "user");
  const defaultSubjectId = chat.current?.document_ids
    .map((id) => chat.documents.find((doc) => doc.id === id)?.subject_id)
    .find((id): id is string => !!id);
  const boundDocIds = [...new Set([
    ...chat.scope,
    ...(selectedCitation?.document_id ? [selectedCitation.document_id] : []),
  ])];
  const boundDocuments = boundDocIds
    .map((id) => chat.documents.find((doc) => doc.id === id))
    .filter((doc): doc is NonNullable<typeof doc> => Boolean(doc));

  function openCanvasOn(tab: RightCanvasTab) {
    setCanvasTab(tab);
    if (!effectiveRightOpen) handleToggleRight();
  }

  function openSource(messageIndex: number, citation?: Citation) {
    sourceTrigger.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    setSource({ sessionId, messageIndex, selectedCitation: citation });
    openCanvasOn("sources");
  }

  function closeCanvas() {
    if (effectiveRightOpen) handleToggleRight();
    if (canvasTab === "sources") {
      requestAnimationFrame(() => {
        const trigger = sourceTrigger.current;
        if (trigger?.isConnected) trigger.focus({ preventScroll: true });
      });
    }
  }

  const turnActions = useTurnActions({
    openSource,
    onImported: chat.documentImported,
    onAskVariant: chat.askVariant,
    onSendPrompt: (prompt) => void chat.send({ content: prompt }),
    onRecall: (id) => { setSource(null); void chat.recallMessage(id); },
    onEditMessage: (message, next) => { setSource(null); void chat.editMessage(message, next); },
    onExcludeAndRetry: chat.excludeAndRetry,
    onExcludeInSession: chat.excludeDocumentInSession,
  });

  useEffect(() => {
    if (effectiveRightOpen && canvasTab === "sources" && source?.sessionId === sessionId) {
      canvasClose.current?.focus({ preventScroll: true });
    }
  }, [effectiveRightOpen, canvasTab, source, sessionId]);

  const { scrollRef } = chat;
  useLayoutEffect(() => {
    const scroll = scrollRef.current;
    const dock = dockRef.current;
    if (!scroll || !dock) return;
    const syncDockGutter = () => {
      const gutter = (scroll.offsetWidth - scroll.clientWidth) / 2;
      dock.style.setProperty("--agent-scroll-gutter", `${gutter}px`);
    };
    syncDockGutter();
    const observer = new ResizeObserver(syncDockGutter);
    observer.observe(scroll);
    return () => observer.disconnect();
  }, [scrollRef]);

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

  return (
    <div className="editorial-ui flex h-full min-h-0 min-w-0 flex-1 flex-col overflow-hidden bg-canvas">
      <AgentWorkspaceHeader
        current={chat.current}
        messages={chat.messages}
        documents={chat.documents}
        scope={chat.scope}
        scopeCount={chat.scope.length}
        isStreaming={Boolean(chat.stream)}
        initError={chat.initError}
        messageLoading={chat.messageLoading}
        locked={chat.locked}
        title={chat.title}
        setTitle={chat.setTitle}
        onInitialize={chat.initialize}
        onRename={chat.rename}
        onRequestRemove={chat.requestRemove}
        effectiveRightOpen={effectiveRightOpen}
        onToggleRight={handleToggleRight}
        onOpenTraceTab={() => openCanvasOn("trace")}
        continueLearningHref={continueLearningHref}
        subagentTasks={subagentTasks}
      />

      <div className="agent-split relative flex min-h-0 min-w-0 flex-1 overflow-hidden">
        <div className="agent-workbench flex min-h-0 min-w-0 flex-1 flex-col">
          {topContent}
          {chat.activeWisdom?.degraded && (
            <div role="status" className="shrink-0 border-b border-rule/80 bg-surface/50 px-3 py-1.5 sm:px-6">
              <div className="mx-auto flex w-full max-w-[70ch] items-center justify-between gap-2 text-xs text-muted">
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
            </div>
          )}

          <SessionActionBar items={chat.topActions} onDismiss={chat.dismissActions} />

          <div className={"flex min-h-0 min-w-0 flex-1 flex-col" + (empty ? " agent-workbench-empty" : "")}>

          <div className="agent-conversation agent-canvas-fade relative flex min-h-0 flex-1 flex-col">
            <div
              ref={chat.scrollRef}
              onScroll={() => {
                chat.handleScroll();
                if (selectionQuote) setSelectionQuote(null);
              }}
              onMouseUp={updateSelectionQuote}
              aria-label="对话消息"
              tabIndex={-1}
              className="agent-message-scroll min-h-0 min-w-0 flex-1 overflow-y-auto overscroll-contain px-3 py-5 sm:px-6 sm:py-8"
            >
              <div ref={chat.scrollContentRef} className="mx-auto w-full min-w-0 max-w-[70ch] space-y-5 [overflow-wrap:anywhere]">
                {chat.loading || chat.messageLoading ? (
                  <Skeleton rowClassName="h-20" />
                ) : chat.messageError ? (
                  <div role="alert" className="flex items-center gap-3 py-4 text-sm text-cinnabar">
                    消息加载失败
                    <Button variant="secondary" onClick={() => chat.current && void chat.choose(chat.current)}>重试</Button>
                  </div>
                ) : empty ? (
                  <AgentWelcomeHero />
                ) : (
                  displayedMessages.map((message, index) => (
                    <ChatMessageItem
                      key={message.role === "assistant" ? `${sessionId}:${index}:${message.created_at}` : message.id}
                      message={message}
                      streaming={message === chat.stream?.assistant}
                      streamStartedAt={message === chat.stream?.assistant ? chat.stream.startedAt : undefined}
                      activeStage={message === chat.stream?.assistant ? chat.stream.activeStage : null}
                      defaultSubjectId={defaultSubjectId}
                      question={message.role === "assistant" ? previousUserContent(displayedMessages, index) : undefined}
                      actionsDisabled={chat.locked || chat.sending}
                      onRetry={message.stream_error ? chat.retryTurn : undefined}
                      actions={turnActions}
                      index={index}
                      canRecall={!chat.locked && latestUser === message && (!chat.stream || message === chat.stream.user)}
                      thoughtDetail={chat.thoughtDetail}
                      canEdit={!chat.sending}
                      excludedIds={chat.current?.excluded_ids}
                      showMicroLessonProposal={index === activeProposalIndex}
                      onDismissMicroLessonProposal={() => {
                        if (sessionId) setDismissedProposalSessions((old) => ({ ...old, [sessionId]: true }));
                      }}
                    />
                  ))
                )}

                {chat.sending && !chat.stream && (
                  <p role="status" data-shimmer="思考中…" className="agent-thinking-live w-fit text-[13px] text-muted">思考中…</p>
                )}
              </div>
            </div>

            {isDesktop && !effectiveRightOpen && !chat.loading && !chat.messageLoading && !chat.messageError && (
              <ChatMessageMinimap key={sessionId} messages={chat.messages} pendingUser={chat.stream?.user} scrollRef={chat.scrollRef} />
            )}
            <div className="pointer-events-none absolute inset-x-0 bottom-1 z-[3] flex justify-center">
              <AnimatePresence initial={false}>
                {chat.showScrollBottom && !empty && !chat.loading && !chat.messageLoading && !chat.messageError && (
                  <motion.button
                    type="button"
                    onClick={(event) => {
                      if (event.detail === 0) chat.scrollRef.current?.focus({ preventScroll: true });
                      chat.resumeFollow();
                    }}
                    initial={{ opacity: 0, transform: reducedMotion ? "none" : "translateY(6px)" }}
                    animate={{ opacity: 1, transform: "none" }}
                    exit={{ opacity: 0, transform: reducedMotion ? "none" : "translateY(6px)" }}
                    transition={{ duration: 0.18, ease: [0.23, 1, 0.32, 1] }}
                    className="agent-scroll-bottom pointer-events-auto inline-flex h-8 items-center gap-1.5 rounded-full border border-line px-3 text-[13px] text-text shadow-float hover:text-accent"
                  >
                    <ArrowDown size={14} aria-hidden="true" />{chat.stream ? "有新内容" : "回到底部"}
                  </motion.button>
                )}
              </AnimatePresence>
            </div>
          </div>

          <div ref={dockRef} className="agent-dock relative z-[2] min-w-0 shrink-0 px-[calc(0.75rem+var(--agent-scroll-gutter,0px))] pb-[max(0.75rem,env(safe-area-inset-bottom))] pt-2 sm:px-[calc(1.5rem+var(--agent-scroll-gutter,0px))]">
            {empty && (
              <AgentStarterPrompts suggestions={starterSuggestions} onPick={(prompt) => {
                chat.setDraft(prompt);
                chat.textarea.current?.focus();
              }} />
            )}
            {chat.activeWisdom?.micro_check ? (
              <div className="mx-auto mb-2.5 w-full max-w-[70ch]">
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
              <div className="mx-auto mb-2.5 w-full max-w-[70ch]">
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
              onClearQuote={() => setQuotes((old) => old[sessionId] === quotedText ? { ...old, [sessionId]: "" } : old)}
              sending={chat.sending}
              disabled={chat.locked || chat.messageLoading || chat.messageError}
              onCancel={() => chat.cancelStream(sessionId)}
              documents={chat.documents}
              scope={chat.scope}
              onScopeChange={chat.changeScope}
              thoughtDetail={chat.thoughtDetail}
              onThoughtDetailChange={chat.changeThoughtDetail}
              webMode={chat.webMode}
              onWebModeChange={chat.changeWebMode}
              usage={chat.usage}
              exhausted={chat.exhausted}
              unlimitedUsage={chat.unlimitedUsage}
            />
          </div>
          </div>
        </div>

        <AnimatePresence initial={false}>
          {effectiveRightOpen && (
            <AgentRightPane
              activeTab={canvasTab}
              onTabChange={setCanvasTab}
              subagentTasks={subagentTasks}
              rightSidebar={rightSidebar}
              sessionId={sessionId}
              messages={displayedMessages}
              sourceMessage={sourceMessage}
              selectedCitation={selectedCitation}
              boundDocuments={boundDocuments}
              onImported={chat.documentImported}
              onSelectCitation={(citation) => {
                if (source) setSource({ ...source, selectedCitation: citation });
              }}
              onQuoteCitation={(citation) => {
                const header = [citation.document_title, citation.locator].filter(Boolean).join(" · ");
                const snippet = (citation.quote || "").trim();
                const text = snippet ? `${header ? `【${header}】\n` : ""}${snippet.slice(0, 360)}` : header;
                if (text) setQuotedText(text);
                if (!isWideDesktop) closeCanvas();
                chat.textarea.current?.focus();
              }}
              closeRef={canvasClose}
              isWideDesktop={isWideDesktop}
              onClose={closeCanvas}
            />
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
          className="fixed z-40 inline-flex items-center gap-1.5 rounded-full border border-line bg-ground px-3 py-1 text-xs font-medium text-text shadow-float transition-colors hover:border-accent hover:text-accent"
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
