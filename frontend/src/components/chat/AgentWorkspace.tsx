import { useEffect, useRef, useState, type ReactNode } from "react";
import { AnimatePresence } from "motion/react";
import { ArrowDown, Quote, X } from "lucide-react";
import type { Citation } from "../../api/types";
import { Button } from "../Button";
import { ConfirmActionDialog } from "../ConfirmActionDialog";
import { Skeleton } from "../Skeleton";
import { Spinner } from "../Spinner";
import { AgentComposer } from "./AgentComposer";
import { AgentStarterPrompts, AgentWelcomeHero } from "./AgentEmptyWelcome";
import { AgentRightPane } from "./AgentRightPane";
import { AgentSourcePane } from "./AgentSourcePane";
import { AgentWorkspaceHeader } from "./AgentWorkspaceHeader";
import { ChatMessageItem, useTurnActions } from "./ChatMessageItem";
import { DiagnosisProgressRail } from "./DiagnosisProgressRail";
import { MicroCheckCard } from "./MicroCheckCard";
import { SessionActionBar } from "./SessionActionBar";
import { extractSubagentTasks } from "./SubagentWorkbenchPanel";
import { previousUserContent, useAgentChat } from "./useAgentChat";

function useMinWidth(query: string): boolean {
  const [matches, setMatches] = useState(() => (typeof window !== "undefined" ? window.matchMedia(query).matches : true));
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
  const isWideDesktop = useMinWidth("(min-width: 1280px)");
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
  const defaultSubjectId = chat.current?.document_ids
    .map((id) => chat.documents.find((doc) => doc.id === id)?.subject_id)
    .find((id): id is string => !!id);

  const turnActions = useTurnActions({
    openSource,
    onImported: chat.documentImported,
    onAskVariant: chat.askVariant,
    onSendPrompt: (prompt) => void chat.send({ content: prompt }),
    onRecall: (id) => { setSource(null); void chat.recallMessage(id); },
    onEditMessage: (message, next) => { setSource(null); void chat.editMessage(message, next); },
  });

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

  return (
    <div className="editorial-ui flex h-full min-h-0 min-w-0 flex-1 flex-col overflow-hidden bg-canvas">
      <AgentWorkspaceHeader
        current={chat.current}
        sessions={chat.sessions}
        activeSessionIds={chat.activeSessionIds}
        messages={chat.messages}
        loading={chat.loading}
        initError={chat.initError}
        messageLoading={chat.messageLoading}
        locked={chat.locked}
        sessionsOpen={chat.sessionsOpen}
        setSessionsOpen={chat.setSessionsOpen}
        title={chat.title}
        setTitle={chat.setTitle}
        onInitialize={chat.initialize}
        onChooseSession={async (session) => { setSource(null); await chat.choose(session); }}
        onRename={chat.rename}
        onRequestRemove={chat.requestRemove}
        hasRightToggle={Boolean(onToggleRight || hasSubagents)}
        effectiveRightOpen={effectiveRightOpen}
        onToggleRight={handleToggleRight}
        rightSummary={rightSummary}
        subagentTasks={subagentTasks}
      />

      {topContent}

      <div className="agent-split relative flex min-h-0 min-w-0 flex-1 overflow-hidden">
        <div className={"agent-workbench flex min-h-0 min-w-0 flex-1 flex-col" + (empty ? " agent-workbench-empty" : "")}>
          {chat.activeWisdom?.degraded && (
            <div role="status" className="flex shrink-0 items-center justify-between gap-2 bg-surface/50 px-4 py-1.5 text-xs text-muted">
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
                  <AgentWelcomeHero />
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

          <div className="agent-dock relative z-[2] min-w-0 shrink-0 px-3 pb-[max(0.75rem,env(safe-area-inset-bottom))] pt-2 sm:px-6">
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
          </div>

          {empty && (
            <AgentStarterPrompts
              onPick={(prompt) => {
                chat.setDraft(prompt);
                chat.textarea.current?.focus();
              }}
            />
          )}
        </div>

        <AnimatePresence initial={false}>
          {sourceMessage && (
            <AgentSourcePane
              sourceMessage={sourceMessage}
              selectedCitation={selectedCitation}
              closeRef={sourceClose}
              onClose={closeSource}
              onImported={chat.documentImported}
            />
          )}
          {(rightSidebar || hasSubagents) && !sourceMessage && effectiveRightOpen && (
            <AgentRightPane
              subagentTasks={subagentTasks}
              rightSidebar={rightSidebar}
              isWideDesktop={isWideDesktop}
              onClose={handleToggleRight}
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
