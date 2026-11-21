import { useState, type ReactNode } from "react";
import { ArrowDown, ChevronDown, Download, MessageSquare, PanelRightClose, PanelRightOpen, Pencil, Plus, Trash2 } from "lucide-react";
import { Button } from "../Button";
import { ChatMessageItem } from "../ChatMessageItem";
import { Skeleton } from "../Skeleton";
import { Spinner } from "../Spinner";
import { AgentComposer } from "./AgentComposer";
import { previousUserContent, useAgentChat } from "./useAgentChat";

const STARTER_PROMPTS = [
  "梳理我最近资料里的核心概念框架",
  "结合我的薄弱点出 2 道针对性练习题",
  "帮我对比容易混淆的知识点",
];

interface AgentWorkspaceProps {
  embedded?: boolean;
  rightSidebar?: ReactNode;
  rightOpen?: boolean;
  rightSummary?: string;
  onToggleRight?: () => void;
}

/**
 * Antigravity 风格全屏画布对话工作区：左侧贴紧导航栏、右侧支持可折叠侧栏，不再嵌套悬浮卡片边框。
 */
export function AgentWorkspace({
  rightSidebar,
  rightOpen = false,
  rightSummary,
  onToggleRight,
}: AgentWorkspaceProps) {
  const chat = useAgentChat();
  const [renaming, setRenaming] = useState(false);

  return (
    <div className="flex h-full min-h-0 min-w-0 flex-1 overflow-hidden bg-ground">
      {/* 中间主画布：铺满可用高度与宽度 */}
      <div className="flex min-h-0 min-w-0 flex-1 flex-col">
        <header className="relative flex h-12 shrink-0 items-center justify-between gap-2 border-b border-line/70 px-4">
          <div className="flex min-w-0 items-center gap-1.5">
            <span className="hidden text-xs text-muted sm:inline">学习工作台</span>
            <span className="hidden text-xs text-muted/60 sm:inline">/</span>
            <button
              type="button"
              aria-expanded={chat.sessionsOpen}
              onClick={() => chat.setSessionsOpen((v) => !v)}
              className="inline-flex min-w-0 max-w-[260px] items-center gap-1.5 rounded-control px-2 py-1 text-sm font-medium text-text hover:bg-surface"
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
                className="hidden h-7 w-7 items-center justify-center rounded-control text-muted hover:bg-surface hover:text-text sm:inline-flex"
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
                  const url = URL.createObjectURL(new Blob([md], { type: "text/markdown;charset=utf-8" }));
                  const link = document.createElement("a");
                  link.href = url;
                  link.download = `${chat.current.title}.md`;
                  link.click();
                  URL.revokeObjectURL(url);
                }}
                className="hidden h-8 w-8 items-center justify-center rounded-control text-muted hover:bg-surface hover:text-text sm:inline-flex"
              >
                <Download size={15} />
              </button>
            )}
            <Button
              variant="ghost"
              className="!min-h-8 !px-2.5 !py-1 text-xs"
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
                  rightOpen ? "bg-surface text-text" : "text-muted hover:bg-surface hover:text-text"
                }`}
              >
                {!rightOpen && rightSummary && (
                  <span className="hidden rounded bg-surface px-1.5 py-0.5 text-[11px] font-medium text-accent sm:inline">
                    {rightSummary}
                  </span>
                )}
                {rightOpen ? <PanelRightClose size={15} /> : <PanelRightOpen size={15} />}
              </button>
            )}
          </div>

          {/* 轻量悬浮会话列表 */}
          {chat.sessionsOpen && (
            <div className="animate-popover-down absolute left-4 top-11 z-20 w-72 rounded-panel border border-line bg-ground p-2 shadow-float">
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
                        onClick={() => void chat.remove(session)}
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
          <div className="flex shrink-0 items-center gap-2 border-b border-line bg-surface/50 px-4 py-2">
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

        {/* 居中对话流 */}
        <div className="relative flex min-h-0 flex-1 flex-col">
          <div
            ref={chat.scrollRef}
            onScroll={chat.handleScroll}
            tabIndex={0}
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
                  <h2 className="text-xl font-semibold tracking-tight text-text">今天想学点什么？</h2>
                  <p className="mt-2 text-sm text-muted">直接提问、围绕资料答疑，或让我为你出题检验掌握度</p>
                  <div className="mt-6 flex flex-wrap justify-center gap-2">
                    {STARTER_PROMPTS.map((prompt) => (
                      <button
                        key={prompt}
                        type="button"
                        onClick={() => {
                          chat.setDraft(prompt);
                          chat.textarea.current?.focus();
                        }}
                        className="rounded-control bg-surface/75 px-3.5 py-2 text-xs text-muted transition-colors hover:bg-surface hover:text-text"
                      >
                        {prompt}
                      </button>
                    ))}
                  </div>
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

        {/* 底部一体化输入区 */}
        <div className="shrink-0 px-4 pb-5 pt-2 sm:px-6">
          <AgentComposer
            textareaRef={chat.textarea}
            draft={chat.draft}
            onDraftChange={chat.setDraft}
            onSend={() => void chat.send()}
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

      {/* 可折叠的右侧贴边栏 */}
      {rightSidebar && (
        <aside
          aria-label="今日学习概览"
          aria-hidden={!rightOpen}
          className={`hidden h-full shrink-0 overflow-hidden bg-surface/35 transition-[width,border-color] duration-[240ms] ease-[cubic-bezier(0.32,0.72,0,1)] motion-reduce:transition-none md:block ${
            rightOpen ? "w-[300px] border-l border-line" : "pointer-events-none w-0 border-l-0"
          }`}
        >
          <div
            className={`h-full w-[300px] overflow-y-auto overscroll-contain p-4 transition-[transform,opacity] duration-[200ms] ease-[cubic-bezier(0.23,1,0.32,1)] motion-reduce:transition-none ${
              rightOpen ? "translate-x-0 opacity-100" : "translate-x-4 opacity-0"
            }`}
          >
            {rightSidebar}
          </div>
        </aside>
      )}
    </div>
  );
}
