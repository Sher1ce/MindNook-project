import { useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api, ApiError, streamMessage, StreamUnsupportedError } from "../../api/client";
import type { ChatMessage, ChatSession, Document, ResearchMeta, ResearchMode, ResearchStage } from "../../api/types";
import { QUICK_ASK_TITLE } from "../quickAsk/QuickAskContext";
import { useToast } from "../Toast";
import {
  effectiveChatMode,
  readChatMode,
  readChatWebMode,
  readWebUsage,
  saveChatMode,
  saveChatWebMode,
  saveWebUsage,
  webSearchValue,
  type ChatWebMode,
  type WebUsage,
} from "../../utils/research";

export interface StreamView {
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
    last && last.stage === stamped.stage && last.detail === stamped.detail
    && last.current === stamped.current && last.total === stamped.total && last.page === stamped.page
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

export function previousUserContent(messages: ChatMessage[], index: number): string | undefined {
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

function buildVariantPrompt(question: string, answer: string): string {
  const answerText = tutorAnswerExcerpt(answer);
  return [
    "请基于下面的原题与参考答案，再出 1 道同类型练习题：保留考点，改变数字或情境，并按「考查要点、解题思路、关键点、步骤N、答案、易错点」的结构给出完整解答，步骤标题用「## 步骤N：动作」连续编号，公式用 KaTeX。",
    `原题：${question.replace(/\s+/g, " ").trim().slice(0, 320)}`,
    ...(answerText ? [`参考答案：${answerText}`] : []),
  ].join("\n\n");
}

export function useAgentChat() {
  const toast = useToast();
  const [sessions, setSessions] = useState<ChatSession[]>([]);
  const [current, setCurrent] = useState<ChatSession | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [documents, setDocuments] = useState<Document[]>([]);
  const [scope, setScope] = useState<string[]>([]);
  const [answerMode, setAnswerMode] = useState<ResearchMode>(() => readChatMode());
  const [webMode, setWebMode] = useState<ChatWebMode>(() => readChatWebMode());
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
  const [pendingDelete, setPendingDelete] = useState<ChatSession | null>(null);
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
        session.id === currentView.sessionId ? { ...session, message_count: session.message_count + 2 } : session
      )));
    }
    requestAnimationFrame(() => { if (followRef.current) scrollToBottom(); });
  }, [commitStream, scrollToBottom]);

  const updateUsage = useCallback((meta: ResearchMeta) => {
    if (typeof meta.usage_today !== "number" && typeof meta.usage_limit !== "number") return;
    const previous = readWebUsage();
    setUsage(saveWebUsage(meta.usage_today ?? previous.used, meta.usage_limit ?? previous.limit));
  }, []);

  const changeWebMode = (next: ChatWebMode) => { setWebMode(next); saveChatWebMode(next); };
  const changeMode = (next: ResearchMode) => { setAnswerMode(next); saveChatMode(next); };
  const documentImported = (doc: Document) => {
    setDocuments((old) => [doc, ...old.filter((item) => item.id !== doc.id)]);
  };

  const choose = useCallback(async (session: ChatSession) => {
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
      if (sequence === switching.current) { toast(error); setMessageError(true); }
    } finally {
      if (sequence === switching.current) setMessageLoading(false);
    }
  }, [commitStream, toast]);

  const [searchParams] = useSearchParams();
  const deepLinkSession = searchParams.get("session");
  const deepLinkChosen = useRef<string | null>(null);

  useEffect(() => {
    if (!deepLinkSession || deepLinkChosen.current === deepLinkSession) return;
    const target = sessions.find((item) => item.id === deepLinkSession);
    if (!target || current?.id === target.id) return;
    deepLinkChosen.current = deepLinkSession;
    void choose(target);
  }, [deepLinkSession, sessions, current?.id, choose]);

  const initialize = useCallback(async () => {
    setLoading(true);
    setInitError(false);
    try {
      const data = (await api.sessions()).filter((session) => session.title !== QUICK_ASK_TITLE);
      const list = data.length ? data : [await api.createSession()];
      setSessions(list);
      const requested = new URLSearchParams(window.location.search).get("session");
      await choose(list.find((session) => session.id === requested) ?? list[0]);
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

  useEffect(() => {
    const onExternalChange = (event: Event) => {
      const detail = (event as CustomEvent<{ source?: string }>).detail;
      if (detail?.source === "chat") return;
      void api.sessions().then((data) => {
        const list = data.filter((session) => session.title !== QUICK_ASK_TITLE);
        setSessions(list);
        if (current && !list.some((s) => s.id === current.id) && list.length) {
          void choose(list[0]);
        }
      }).catch(() => undefined);
    };
    window.addEventListener("ai-learner:sessions-changed", onExternalChange);
    return () => window.removeEventListener("ai-learner:sessions-changed", onExternalChange);
  }, [choose, current]);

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
    const messageId = new URLSearchParams(window.location.search).get("message");
    if (messageId && !stream) {
      document.getElementById(`chat-message-${messageId}`)?.scrollIntoView({ block: "center" });
    }
  }, [messages, stream, sending, scrollToBottom]);

  useEffect(() => {
    const input = textarea.current;
    if (input) {
      input.style.height = "auto";
      input.style.height = `${Math.min(input.scrollHeight, 180)}px`;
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

  function notifySessionsChanged() {
    window.dispatchEvent(new CustomEvent("ai-learner:sessions-changed", { detail: { source: "chat" } }));
  }

  async function create() {
    setBusy(true);
    try {
      const session = await api.createSession(scope);
      setSessions((list) => [session, ...list]);
      await choose(session);
      notifySessionsChanged();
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
      notifySessionsChanged();
    } catch (error) {
      toast(error);
    } finally {
      setBusy(false);
    }
  }

  function requestRemove(session: ChatSession) {
    setPendingDelete(session);
  }

  function cancelRemove() {
    setPendingDelete(null);
  }

  async function confirmRemove() {
    const session = pendingDelete;
    if (!session) return;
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
      setPendingDelete(null);
      notifySessionsChanged();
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
    const webSearch = webSearchValue(webMode);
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
    followRef.current = true;
    setFollowing(true);
    commitStream({ sessionId, user, assistant, activeStage: null, phase: "connecting" });
    const controller = new AbortController();
    abortRef.current = controller;

    try {
      const result = await streamMessage(sessionId, {
        content,
        document_ids: documentIds,
        web_search: webSearch,
        mode: selectedMode,
      }, {
        onStage(stage) {
          updateStream((currentView) => currentView ? {
            ...currentView,
            activeStage: stage,
            assistant: { ...currentView.assistant, stages: appendStage(currentView.assistant.stages ?? [], stage) },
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
              assistant: { ...currentView.assistant, content: currentView.assistant.content + text, stages: nextStages },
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
          updateStream((currentView) => currentView ? { ...currentView, assistant: { ...currentView.assistant, ...patch } } : currentView);
        },
      }, controller.signal);

      const currentView = streamRef.current;
      if (!currentView || controller.signal.aborted) return;
      if (result.done) {
        if (!result.content.trim()) throw new ApiError("回答生成失败：服务未返回内容，请重试。", 200);
        finalizeStream(currentView, { messageId: result.message_id });
      } else if (currentView.assistant.content.trim()) {
        toast("流式连接中断，回答可能不完整。");
        finalizeStream(currentView, { messageId: result.message_id, error: "流式连接中断，回答可能不完整。" });
      } else {
        throw new ApiError("流式连接中断，未收到回答内容，请重试。", 200);
      }
    } catch (error) {
      if (controller.signal.aborted) { commitStream(null); return; }
      if (error instanceof StreamUnsupportedError) {
        updateStream((currentView) => currentView ? {
          ...currentView,
          phase: "fallback",
          activeStage: { stage: "generate", detail: "当前环境不支持流式，正在生成回答…" },
        } : currentView);
        try {
          const result = await api.send(sessionId, content, documentIds, webSearch === "off" ? "off" : "fallback", selectedMode);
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
          if (controller.signal.aborted) { commitStream(null); return; }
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

  return {
    sessions, current, messages, documents, scope, setScope,
    answerMode, changeMode, webMode, changeWebMode, usage, exhausted,
    title, setTitle, draft, setDraft, loading, busy, sending,
    messageLoading, messageError, initError, stream, following,
    sessionsOpen, setSessionsOpen, locked, pendingDelete,
    scrollRef, textarea,
    initialize, choose, create, rename, requestRemove, confirmRemove, cancelRemove, send, askVariant,
    documentImported, handleScroll, resumeFollow,
  };
}
