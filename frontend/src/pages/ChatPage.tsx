import { PageHeader } from "../components/PageHeader";
import { QUICK_ASK_TITLE } from "../components/quickAsk/QuickAskContext";
import { useCallback, useEffect, useRef, useState } from "react";
import { ArrowDown, ChevronDown, Plus, Save, Send, Trash2 } from "lucide-react";
import { api, ApiError, streamMessage, StreamUnsupportedError } from "../api/client";
import type { ChatMessage, ChatSession, Document, ResearchMeta, ResearchMode, ResearchStage, WebSearchMode } from "../api/types";
import { Button } from "../components/Button";
import { Skeleton } from "../components/Skeleton";
import { Spinner } from "../components/Spinner";
import { EmptyState } from "../components/EmptyState";
import { DocumentSelect } from "../components/DocumentSelect";
import { ChatMessageItem } from "../components/ChatMessageItem";
import { AnswerModeSelect } from "../components/AnswerModeSelect";
import { stageKey, stageText } from "../components/ResearchTrace";
import { useToast } from "../components/Toast";
import { effectiveChatMode, readChatMode, readWebUsage, saveChatMode, saveWebUsage, type WebUsage } from "../utils/research";

interface StreamView {
  sessionId: string;
  user: ChatMessage;
  assistant: ChatMessage;
  activeStage: ResearchStage | null;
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
    stages: Array.isArray(message.stages) ? message.stages : [],
    suggest_ingest: Array.isArray(message.suggest_ingest)
      ? message.suggest_ingest.filter((item) => item && typeof item.url === "string")
      : [],
  };
}

function appendStage(stages: ResearchStage[], stage: ResearchStage): ResearchStage[] {
  const stamped = { ...stage, at: stage.at ?? Date.now() };
  const last = stages[stages.length - 1];
  if (
    last
    && last.stage === stamped.stage
    && last.detail === stamped.detail
    && last.current === stamped.current
    && last.total === stamped.total
    && last.page === stamped.page
  ) {
    return [...stages.slice(0, -1), stamped];
  }
  return [...stages, stamped];
}

function metaToMessage(meta: ResearchMeta): Partial<ChatMessage> {
  return {
    ...(meta.web_search_used !== undefined ? { web_search_used: meta.web_search_used } : {}),
    ...(meta.web_searches !== undefined ? { web_searches: meta.web_searches } : {}),
    ...(meta.pages_read !== undefined ? { pages_read: meta.pages_read } : {}),
    ...(meta.coverage !== undefined ? { coverage: meta.coverage } : {}),
    ...(meta.skip_reason !== undefined ? { web_search_skipped_reason: meta.skip_reason } : {}),
    ...(meta.usage_today !== undefined ? { usage_today: meta.usage_today } : {}),
    ...(meta.usage_limit !== undefined ? { usage_limit: meta.usage_limit } : {}),
    ...(meta.suggest_ingest !== undefined ? { suggest_ingest: meta.suggest_ingest } : {}),
    ...(meta.mode_used !== undefined ? { mode_used: meta.mode_used } : {}),
  };
}

function previousUserContent(messages: ChatMessage[], index: number): string | undefined {
  for (let cursor = index - 1; cursor >= 0; cursor -= 1) {
    if (messages[cursor].role === "user") return messages[cursor].content;
  }
  return undefined;
}

function tutorAnswerExcerpt(content: string): string {
  const heading = /^#{1,4}[ \t]*答案[ \t]*\r?\n/m.exec(content);
  if (!heading) return "";
  const rest = content.slice(heading.index + heading[0].length);
  const next = /^#{1,4}[ \t]+\S/m.exec(rest);
  const section = next ? rest.slice(0, next.index) : rest;
  return section.replace(/\s+/g, " ").trim().slice(0, 280);
}

/** 变式题沿用当前题面与答案要点；完整上下文仍通过会话历史传给后端。 */
function buildVariantPrompt(question: string, answer: string): string {
  const answerText = tutorAnswerExcerpt(answer);
  return [
    "请基于下面的原题与参考答案，再出 1 道同类型练习题：保留考点，改变数字或情境，并按「考查要点、解题思路、关键点、步骤N、答案、易错点」的结构给出完整解答，步骤标题用「## 步骤N：动作」连续编号，公式用 KaTeX。",
    `原题：${question.replace(/\s+/g, " ").trim().slice(0, 320)}`,
    ...(answerText ? [`参考答案：${answerText}`] : []),
  ].join("\n\n");
}

export function ChatPage() {
  const toast = useToast();
  const [sessions, setSessions] = useState<ChatSession[]>([]);
  const [current, setCurrent] = useState<ChatSession | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [documents, setDocuments] = useState<Document[]>([]);
  const [scope, setScope] = useState<string[]>([]);
  const [answerMode, setAnswerMode] = useState<ResearchMode>(() => readChatMode());
  const [researchOn, setResearchOn] = useState(() => {
    try {
      return localStorage.getItem("chat_research_web") !== "off";
    } catch {
      return true;
    }
  });
  const [localOnly, setLocalOnly] = useState(false);
  const [usage, setUsage] = useState<WebUsage>(() => readWebUsage());
  const [title, setTitle] = useState("");
  const [draft, setDraft] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [sending, setSending] = useState(false);
  const [messageLoading, setMessageLoading] = useState(false);
  const [messageError, setMessageError] = useState(false);
  const [initError, setInitError] = useState(false);
  const [stream, setStream] = useState<StreamView | null>(null);
  const [following, setFollowing] = useState(true);
  const [sessionsOpen, setSessionsOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(() => window.matchMedia("(min-width: 768px)").matches);
  const streamRef = useRef<StreamView | null>(null);
  const frameRef = useRef<number | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const followRef = useRef(true);
  const scrollRef = useRef<HTMLDivElement>(null);
  const textarea = useRef<HTMLTextAreaElement>(null);
  const switching = useRef(0);

  const commitStream = useCallback((next: StreamView | null) => {
    if (frameRef.current !== null) {
      cancelAnimationFrame(frameRef.current);
      frameRef.current = null;
    }
    streamRef.current = next;
    setStream(next);
  }, []);

  const updateStream = useCallback((update: (currentView: StreamView) => StreamView) => {
    if (!streamRef.current) return;
    streamRef.current = update(streamRef.current);
    if (frameRef.current === null) {
      frameRef.current = requestAnimationFrame(() => {
        frameRef.current = null;
        setStream(streamRef.current);
      });
    }
  }, []);

  const scrollToBottom = useCallback((behavior: ScrollBehavior = "auto") => {
    const element = scrollRef.current;
    if (element) element.scrollTo({ top: element.scrollHeight, behavior });
  }, []);

  const finalizeStream = useCallback((currentView: StreamView, options: { messageId?: string | null; error?: string } = {}) => {
    const assistant: ChatMessage = {
      ...currentView.assistant,
      id: options.messageId || currentView.assistant.id,
      stages: currentView.assistant.stages ?? [],
      ...(options.error ? { stream_error: options.error } : {}),
    };
    setMessages((old) => [...old, currentView.user, assistant]);
    commitStream(null);
    if (!options.error) {
      setSessions((old) => old.map((session) => (
        session.id === currentView.sessionId
          ? { ...session, message_count: session.message_count + 2 }
          : session
      )));
    }
    requestAnimationFrame(() => {
      if (followRef.current) scrollToBottom();
    });
  }, [commitStream, scrollToBottom]);

  const updateUsage = useCallback((meta: ResearchMeta) => {
    if (typeof meta.usage_today !== "number" && typeof meta.usage_limit !== "number") return;
    const previous = readWebUsage();
    setUsage(saveWebUsage(meta.usage_today ?? previous.used, meta.usage_limit ?? previous.limit));
  }, []);

  function toggleResearch() {
    const next = !researchOn;
    setResearchOn(next);
    if (!next) setLocalOnly(false);
    try {
      localStorage.setItem("chat_research_web", next ? "on" : "off");
    } catch {
      // Storage may be unavailable; keep the current page usable.
    }
  }

  function changeMode(next: ResearchMode) {
    setAnswerMode(next);
    saveChatMode(next);
  }

  function documentImported(document: Document) {
    setDocuments((old) => [document, ...old.filter((item) => item.id !== document.id)]);
  }

  const choose = useCallback(
    async (session: ChatSession) => {
      abortRef.current?.abort();
      abortRef.current = null;
      commitStream(null);
      const sequence = ++switching.current;
      setCurrent(session);
      setSessionsOpen(false);
      setTitle(session.title);
      setScope(session.document_ids);
      setMessages([]);
      setMessageLoading(true);
      setMessageError(false);
      followRef.current = true;
      setFollowing(true);
      try {
        const data = await api.messages(session.id);
        if (sequence === switching.current) setMessages(data.filter(Boolean).map(normalizeMessage));
      } catch (error) {
        if (sequence === switching.current) {
          toast(error);
          setMessageError(true);
        }
      } finally {
        if (sequence === switching.current) setMessageLoading(false);
      }
    },
    [commitStream, toast],
  );
  const initialize = useCallback(async () => {
    setLoading(true);
    setInitError(false);
    try {
      const data = (await api.sessions()).filter((session) => session.title !== QUICK_ASK_TITLE);
      const list = data.length ? data : [await api.createSession()];
      setSessions(list);
      await choose(list[0]);
    } catch (error) {
      toast(error);
      setInitError(true);
    } finally {
      setLoading(false);
    }
  }, [choose, toast]);
  useEffect(() => {
    void initialize();
    api.documents().then(setDocuments).catch(toast);
  }, [initialize, toast]);
  useEffect(() => () => {
    abortRef.current?.abort();
    if (frameRef.current !== null) cancelAnimationFrame(frameRef.current);
  }, []);
  useEffect(() => {
    followRef.current = true;
    setFollowing(true);
    const frame = requestAnimationFrame(() => scrollToBottom());
    return () => cancelAnimationFrame(frame);
  }, [current?.id, scrollToBottom]);
  useEffect(() => {
    if (followRef.current) scrollToBottom();
  }, [messages, stream, sending, scrollToBottom]);
  useEffect(() => {
    const input = textarea.current;
    if (input) {
      input.style.height = "auto";
      input.style.height = `${Math.min(input.scrollHeight, 220)}px`;
    }
  }, [draft]);

  function handleScroll() {
    const element = scrollRef.current;
    if (!element) return;
    const nearBottom = element.scrollHeight - element.scrollTop - element.clientHeight < 80;
    if (followRef.current !== nearBottom) {
      followRef.current = nearBottom;
      setFollowing(nearBottom);
    }
  }

  function resumeFollow() {
    followRef.current = true;
    setFollowing(true);
    scrollToBottom();
  }

  async function create() {
    setBusy(true);
    try {
      const session = await api.createSession(scope);
      setSessions((list) => [session, ...list]);
      await choose(session);
    } catch (error) {
      toast(error);
    } finally {
      setBusy(false);
    }
  }
  async function rename() {
    if (!current || !title.trim()) return;
    setBusy(true);
    try {
      const session = await api.renameSession(current.id, title.trim());
      setCurrent(session);
      setSessions((list) => list.map((item) => (item.id === session.id ? session : item)));
    } catch (error) {
      toast(error);
    } finally {
      setBusy(false);
    }
  }
  async function remove(session: ChatSession) {
    if (!window.confirm(`确定删除会话“${session.title}”？`)) return;
    setBusy(true);
    try {
      await api.deleteSession(session.id);
      const list = sessions.filter((item) => item.id !== session.id);
      setSessions(list);
      if (current?.id === session.id) {
        if (list.length) await choose(list[0]);
        else {
          const fresh = await api.createSession();
          setSessions([fresh]);
          await choose(fresh);
        }
      }
    } catch (error) {
      toast(error);
    } finally {
      setBusy(false);
    }
  }

  async function send(options: { content?: string; mode?: ResearchMode } = {}) {
    const content = (options.content ?? draft).trim();
    if (!current || !content || sending || busy || messageLoading || messageError) return;
    if (abortRef.current) return;
    const sessionId = current.id;
    const documentIds = scope;
    const webMode: WebSearchMode = researchOn && !localOnly ? "auto" : "off";
    const selectedMode = options.mode ?? answerMode;
    const usedMode = effectiveChatMode(selectedMode, documentIds.length);
    const fromDraft = options.content === undefined;
    const createdAt = new Date().toISOString();
    const user: ChatMessage = {
      id: localId("user"),
      session_id: sessionId,
      role: "user",
      content,
      citations: [],
      web_citations: [],
      created_at: createdAt,
    };
    const assistant: ChatMessage = {
      id: localId("assistant"),
      session_id: sessionId,
      role: "assistant",
      content: "",
      citations: [],
      web_citations: [],
      stages: [],
      mode_used: usedMode,
      created_at: createdAt,
    };
    setSending(true);
    if (fromDraft) setDraft("");
    setLocalOnly(false);
    followRef.current = true;
    setFollowing(true);
    commitStream({ sessionId, user, assistant, activeStage: null, phase: "connecting" });
    const controller = new AbortController();
    abortRef.current = controller;

    try {
      const result = await streamMessage(sessionId, {
        content,
        document_ids: documentIds,
        web_search: webMode,
        mode: selectedMode,
      }, {
        onStage(stage) {
          updateStream((currentView) => currentView ? {
            ...currentView,
            activeStage: stage,
            assistant: {
              ...currentView.assistant,
              stages: appendStage(currentView.assistant.stages ?? [], stage),
            },
          } : currentView);
        },
        onDelta(text) {
          updateStream((currentView) => {
            if (!currentView) return currentView;
            const stages = currentView.assistant.stages ?? [];
            const nextStages = stages.some((item) => item.stage === "generate")
              ? stages
              : appendStage(stages, { stage: "generate", detail: "正在整理答案…" });
            return {
              ...currentView,
              phase: "streaming",
              activeStage: { stage: "generate", detail: "正在整理答案…" },
              assistant: {
                ...currentView.assistant,
                content: currentView.assistant.content + text,
                stages: nextStages,
              },
            };
          });
        },
        onCitations(data) {
          updateStream((currentView) => currentView ? {
            ...currentView,
            assistant: {
              ...currentView.assistant,
              ...(data.citations ? { citations: data.citations } : {}),
              ...(data.web_citations ? { web_citations: data.web_citations } : {}),
            },
          } : currentView);
        },
        onMeta(meta) {
          updateUsage(meta);
          const patch = metaToMessage(meta);
          updateStream((currentView) => currentView ? {
            ...currentView,
            assistant: { ...currentView.assistant, ...patch },
          } : currentView);
        },
      }, controller.signal);

      const currentView = streamRef.current;
      if (!currentView || controller.signal.aborted) return;
      if (result.done) {
        if (!result.content.trim()) {
          throw new ApiError("回答生成失败：服务未返回内容，请重试。", 200);
        }
        finalizeStream(currentView, { messageId: result.message_id });
      } else if (currentView.assistant.content.trim()) {
        toast("流式连接中断，回答可能不完整。");
        finalizeStream(currentView, { messageId: result.message_id, error: "流式连接中断，回答可能不完整。" });
      } else {
        throw new ApiError("流式连接中断，未收到回答内容，请重试。", 200);
      }
    } catch (error) {
      if (controller.signal.aborted) {
        commitStream(null);
        return;
      }
      if (error instanceof StreamUnsupportedError) {
        updateStream((currentView) => currentView ? {
          ...currentView,
          phase: "fallback",
          activeStage: { stage: "generate", detail: "当前环境不支持流式，正在生成回答…" },
        } : currentView);
        try {
          const result = await api.send(sessionId, content, documentIds, webMode === "auto" ? "fallback" : "off", selectedMode);
          const assistantMessage = normalizeMessage({
            ...result.assistant_message,
            mode_used: result.assistant_message.mode_used ?? usedMode,
            web_search_used: result.web_search_used ?? result.assistant_message.web_search_used,
            web_search_skipped_reason: result.web_search_skipped_reason !== undefined
              ? result.web_search_skipped_reason
              : result.assistant_message.web_search_skipped_reason,
          });
          setMessages((old) => [...old, normalizeMessage(result.user_message), assistantMessage]);
          setSessions((old) => old.map((session) => (
            session.id === sessionId ? { ...session, message_count: session.message_count + 2 } : session
          )));
          commitStream(null);
          return;
        } catch (fallbackError) {
          if (controller.signal.aborted) {
            commitStream(null);
            return;
          }
          commitStream(null);
          if (fromDraft) setDraft((old) => (old.trim() ? old : content));
          toast(fallbackError);
          return;
        }
      }
      const detail = error instanceof Error ? error.message : "回答生成失败，请稍后重试。";
      toast(error);
      const currentView = streamRef.current;
      if (currentView && (currentView.assistant.content.trim() || (currentView.assistant.citations?.length ?? 0) > 0)) {
        finalizeStream(currentView, { error: detail });
      } else {
        commitStream(null);
        if (fromDraft) setDraft((old) => (old.trim() ? old : content));
      }
    } finally {
      if (abortRef.current === controller) abortRef.current = null;
      setSending(false);
      requestAnimationFrame(() => textarea.current?.focus());
    }
  }
  function askVariant(question: string, answer: string) {
    void send({ content: buildVariantPrompt(question, answer), mode: "tutor" });
  }

  const locked = busy || sending || loading;
  const exhausted = usage.used >= usage.limit;
  return (
    <div className="chat-page flex h-[calc(100dvh-96px)] min-h-0 flex-col md:h-auto">
      <PageHeader title="对话" description="自动 / 资料答疑 / 解题辅导三种模式；资料不足时自动联网，并分开标注资料与网页来源" />
      <div className="relative flex min-h-0 flex-1 flex-col overflow-hidden rounded-panel border border-line bg-white md:min-h-[650px] md:flex-row">
        <div className="flex shrink-0 items-center gap-2 border-b border-line p-2 md:hidden">
          <Button variant="secondary" className="min-w-0 flex-1" aria-expanded={sessionsOpen} aria-controls="chat-sessions" onClick={() => setSessionsOpen(!sessionsOpen)}>
            <span className="truncate">{current?.title ?? "会话列表"}</span><ChevronDown size={16} className="shrink-0" />
          </Button>
          <Button variant="secondary" disabled={locked} onClick={() => void create()}><Plus size={16} />新建</Button>
        </div>
        <aside id="chat-sessions" className={`${sessionsOpen || initError ? "block" : "hidden"} absolute inset-x-0 top-16 z-10 max-h-[60%] w-full overflow-y-auto border-b border-line bg-white p-3 md:static md:block md:max-h-none md:w-60 md:shrink-0 md:border-b-0 md:border-r`}>
          <Button variant="secondary" className="mb-4 w-full" disabled={locked} onClick={() => void create()}>
            <Plus size={16} />
            新建会话
          </Button>
          {loading ? (
            <Skeleton rowClassName="h-12" />
          ) : initError ? (
            <EmptyState title="会话加载失败" action={<Button variant="secondary" onClick={() => void initialize()}>重试</Button>} />
          ) : (
            <div className="stagger-list max-h-48 space-y-2 overflow-y-auto md:max-h-[70vh]">
              {sessions.map((session) => (
                <div
                  key={session.id}
                  className={`flex items-center rounded-lg ${current?.id === session.id ? "bg-active text-text" : "hover:bg-surface"}`}
                >
                  <button
                    disabled={locked || messageLoading}
                    onClick={() => void choose(session)}
                    className="min-w-0 flex-1 truncate p-3 text-left text-sm transition-[transform,background-color,border-color,color,opacity] duration-150 ease-out active:scale-[0.98] disabled:active:scale-100"
                  >
                    {session.title}
                  </button>
                  <button
                    disabled={locked}
                    aria-label={`删除会话 ${session.title}`}
                  className="mr-2 p-1 text-muted transition-[transform,background-color,border-color,color,opacity] duration-150 ease-out hover:text-text active:scale-[0.98] disabled:opacity-40 disabled:active:scale-100"
                    onClick={() => void remove(session)}
                  >
                    <Trash2 size={14} />
                  </button>
                </div>
              ))}
            </div>
          )}
        </aside>
        <section className="flex min-h-0 min-w-0 flex-1 flex-col">
          {current && (
            <>
              <details open={settingsOpen} onToggle={(event) => setSettingsOpen(event.currentTarget.open)} className="shrink-0 border-b border-line p-3 md:p-4">
                <summary className="cursor-pointer text-sm text-muted">会话设置</summary>
                <div className="max-h-[25dvh] space-y-3 overflow-y-auto pt-3 md:max-h-none">
                <div className="flex gap-2">
                  <input
                    aria-label="会话标题"
                    className="min-w-0 flex-1 font-medium"
                    value={title}
                    disabled={locked}
                    onChange={(event) => setTitle(event.target.value)}
                    onKeyDown={(event) => {
                      if (event.key === "Enter") void rename();
                    }}
                  />
                  <Button
                    variant="secondary"
                    disabled={locked || !title.trim() || title.trim() === current.title}
                    onClick={() => void rename()}
                  >
                    <Save size={15} />
                    保存标题
                  </Button>
                </div>
                <details>
                  <summary className="num cursor-pointer text-sm text-muted">
                    资料范围：{scope.length ? `已选 ${scope.length} 份` : "全库"}
                  </summary>
                  <div className="pt-2">
                    <DocumentSelect documents={documents} value={scope} onChange={setScope} disabled={locked} />
                  </div>
                </details>
                <div className="flex flex-wrap items-center gap-x-3 gap-y-2 text-sm">
                  <span id="chat-research-label">研究助理（自动联网）</span>
                  <button
                    type="button"
                    role="switch"
                    aria-checked={researchOn}
                    aria-labelledby="chat-research-label"
                    disabled={locked}
                    onClick={toggleResearch}
                    className={`relative inline-flex h-7 min-h-0 w-12 shrink-0 items-center rounded-control border transition-colors duration-150 ease-out disabled:cursor-not-allowed disabled:opacity-50 ${researchOn ? "border-accent bg-accent" : "border-control bg-control"}`}
                  >
                    <span
                      aria-hidden="true"
                      className={`inline-block h-5 w-5 rounded-full bg-white transition-transform duration-150 ease-out ${researchOn ? "translate-x-[22px]" : "translate-x-1"}`}
                    />
                  </button>
                  <span className="text-[13px] text-muted">{researchOn ? "开" : "关"}</span>
                  <p className="min-w-0 text-[13px] text-muted">
                    {researchOn ? "资料不足时自动检索网页，并标注网页来源" : "仅使用资料库回答，不联网"}
                  </p>
                </div>
                </div>
              </details>
              <div className="relative flex min-h-0 flex-1 flex-col">
                <div
                  ref={scrollRef}
                  onScroll={handleScroll}
                  tabIndex={0}
                  aria-label="对话消息"
                  className="min-h-0 flex-1 space-y-5 overflow-y-auto overscroll-contain p-4 md:max-h-[60vh] md:min-h-64 md:p-5"
                >
                  {messageLoading ? (
                    <Skeleton rowClassName="h-24" />
                  ) : messageError ? (
                    <EmptyState title="消息加载失败" action={<Button variant="secondary" onClick={() => void choose(current)}>重试</Button>} />
                  ) : !messages.length && !stream ? (
                    <EmptyState
                      title="开始一段学习对话"
                      description="例如：这份资料的核心概念是什么？"
                      action={
                        <Button
                          variant="secondary"
                          onClick={() => {
                            setDraft("请总结资料中的核心概念");
                            textarea.current?.focus();
                          }}
                        >
                          试试这个问题
                        </Button>
                      }
                    />
                  ) : (
                    messages.map((message, index) => (
                      <ChatMessageItem
                        key={message.id}
                        message={message}
                        question={message.role === "assistant" ? previousUserContent(messages, index) : undefined}
                        actionsDisabled={locked}
                        onImported={documentImported}
                        onAskVariant={askVariant}
                      />
                    ))
                  )}
                  {stream && (
                    <>
                      <ChatMessageItem message={stream.user} onImported={documentImported} />
                      <ChatMessageItem
                        message={stream.assistant}
                        streaming
                        activeStage={stream.activeStage}
                        question={stream.user.content}
                        actionsDisabled={locked}
                        onImported={documentImported}
                        onAskVariant={askVariant}
                      />
                    </>
                  )}
                  {sending && !stream && (
                    <p role="status" className="text-sm text-muted">
                      <Spinner /> 研究中…
                    </p>
                  )}
                </div>
                {stream && !following && (
                  <div className="pointer-events-none absolute bottom-4 right-4">
                    <Button variant="secondary" className="pointer-events-auto min-h-0" onClick={resumeFollow}>
                      <ArrowDown size={15} />
                      回到底部
                    </Button>
                  </div>
                )}
              </div>
              <div className="shrink-0 border-t border-line bg-white p-3 pb-[max(12px,env(safe-area-inset-bottom))] md:p-4">
                {stream && (
                  <div
                    role="status"
                    aria-live="polite"
                    className="mb-3 flex flex-wrap items-center gap-2 rounded-row bg-surface px-3 py-2 text-[13px] text-muted"
                  >
                    <Spinner />
                    <span key={`${stageKey(stream.activeStage)}-${stream.phase}`} className="min-w-0 break-words animate-fade-in">
                      {stream.phase === "fallback"
                        ? "当前环境不支持流式，正在生成回答…"
                        : stream.activeStage
                          ? stageText(stream.activeStage)
                          : "正在准备研究…"}
                    </span>
                    <span className="ml-auto shrink-0">研究助理</span>
                  </div>
                )}
                <div className="mb-3">
                  <AnswerModeSelect
                    value={answerMode}
                    scopeCount={scope.length}
                    onChange={changeMode}
                    disabled={locked || messageLoading || messageError}
                  />
                </div>
                <textarea
                  ref={textarea}
                  aria-label="输入问题"
                  className="max-h-56 min-h-20 w-full resize-none border-control bg-white"
                  value={draft}
                  disabled={locked || messageLoading || messageError}
                  placeholder="输入问题，Enter 发送，Shift+Enter 换行"
                  onChange={(event) => setDraft(event.target.value)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
                      event.preventDefault();
                      void send();
                    }
                  }}
                />
                <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-2">
                  <span
                    className={`num text-[13px] ${exhausted ? "text-warning" : "text-muted"}`}
                    title="今日研究助理的联网额度用量；额度由后端配置"
                  >
                    今日联网 {usage.used}/{usage.limit}
                  </span>
                  {researchOn && (
                    <label className="flex items-center gap-2 text-[13px] text-muted">
                      <input
                        type="checkbox"
                        checked={localOnly}
                        disabled={locked}
                        onChange={(event) => setLocalOnly(event.target.checked)}
                      />
                      本次只用本地
                    </label>
                  )}
                  {exhausted && researchOn && <span className="text-[13px] text-warning">额度已用完，将只用本地回答</span>}
                  <div className="ml-auto flex flex-wrap items-center gap-2">
                    <Button
                      busy={sending}
                      disabled={locked || messageLoading || messageError || !draft.trim()}
                      onClick={() => void send()}
                    >
                      <Send size={16} />
                      {sending ? "研究中…" : "发送"}
                    </Button>
                  </div>
                </div>
              </div>
            </>
          )}
        </section>
      </div>
    </div>
  );
}
