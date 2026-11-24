import { useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api, ApiError, normalizeWisdomEvent, streamMessage, StreamUnsupportedError } from "../../api/client";
import type {
  ChatMessage,
  ChatSession,
  Document,
  InChatDrill,
  ResearchMeta,
  ResearchMode,
  WisdomDiagnosisSummary,
  WisdomMicroCheckSubmitResponse,
  WisdomStreamEvent,
  WorkspaceAction,
} from "../../api/types";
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
import {
  appendStage,
  buildPendingTurn,
  buildVariantPrompt,
  formatOutgoingChatContent,
  isPendingAutoTitle,
  metaToMessage,
  normalizeFallbackAssistant,
  normalizeMessage,
  patchDiagnosisFromCheck,
  previousUserContent,
  toActiveDiagnosisSummary,
  toRestoredDiagnosisWisdom,
  type StreamView,
} from "./agentChatHelpers";

export { previousUserContent, type StreamView };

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
  const [activeWisdom, setActiveWisdom] = useState<WisdomStreamEvent | null>(null);
  const [activeDiagnosis, setActiveDiagnosis] = useState<WisdomDiagnosisSummary | null>(null);
  const [topActions, setTopActions] = useState<WorkspaceAction[]>([]);
  const [exitingDiagnosis, setExitingDiagnosis] = useState(false);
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
  const messageEditLock = useRef(false);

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

  const finalizeStream = useCallback((currentView: StreamView, options: { messageId?: string | null; userMessageId?: string | null; error?: string } = {}) => {
    const user: ChatMessage = {
      ...currentView.user,
      id: options.userMessageId || currentView.user.id,
    };
    const assistant: ChatMessage = {
      ...currentView.assistant,
      id: options.messageId || currentView.assistant.id,
      stages: currentView.assistant.stages ?? [],
      ...(options.error ? { stream_error: options.error } : {}),
    };
    setMessages((old) => [...old, user, assistant]);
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

  const clearActiveWisdom = useCallback(() => {
    setActiveWisdom(null);
  }, []);

  const dismissMicroCheck = useCallback(() => {
    setActiveWisdom((prev) => (prev ? { ...prev, micro_check: null } : null));
  }, []);

  const dismissWisdomDegraded = useCallback(() => {
    setActiveWisdom((prev) => (prev ? { ...prev, degraded: false, degraded_reason: null } : null));
  }, []);

  const dismissActions = useCallback(() => {
    setTopActions([]);
  }, []);

  const syncDiagnosisFromCheck = useCallback((res: WisdomMicroCheckSubmitResponse) => {
    setActiveDiagnosis((prev) => patchDiagnosisFromCheck(prev, res));
  }, []);

  const exitDiagnosis = useCallback(async () => {
    if (!activeDiagnosis || activeDiagnosis.phase === "closure" || exitingDiagnosis) return;
    setExitingDiagnosis(true);
    try {
      const res = await api.exitWisdomDiagnosis(activeDiagnosis.id);
      setActiveDiagnosis((prev) => (prev ? { ...prev, phase: "closure", version: res.version, closure_status: res.closure_status } : null));
      setActiveWisdom((prev) => (prev ? { ...prev, micro_check: null } : null));
      toast("已退出诊断，已切换为直接讲解模式", "success");
    } catch (error) {
      toast(error);
    } finally {
      setExitingDiagnosis(false);
    }
  }, [activeDiagnosis, exitingDiagnosis, toast]);

  const dismissDiagnosis = useCallback(() => { setActiveDiagnosis(null); }, []);

  const choose = useCallback(async (session: ChatSession) => {
    abortRef.current?.abort();
    abortRef.current = null;
    commitStream(null);
    setActiveWisdom(null);
    setActiveDiagnosis(null);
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
      const [data, diag] = await Promise.all([
        api.messages(session.id),
        api.activeWisdomDiagnosis(session.id).catch(() => null),
      ]);
      if (sequence === switching.current) {
        setMessages(data.filter(Boolean).map(normalizeMessage));
        const summary = toActiveDiagnosisSummary(diag);
        setActiveDiagnosis(summary);
        const restored = toRestoredDiagnosisWisdom(diag, summary);
        if (restored) setActiveWisdom(restored);
      }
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

  async function send(options: { content?: string; mode?: ResearchMode; images?: string[]; quote?: string } = {}) {
    const images = (options.images ?? []).filter(Boolean);
    const content = formatOutgoingChatContent((options.content ?? draft).trim(), (options.quote ?? "").trim(), images.length);
    if (!current || !content || sending || busy || messageLoading || messageError) return;
    if (abortRef.current) return;
    const sessionId = current.id;
    const documentIds = scope;
    const webSearch = webSearchValue(webMode);
    const selectedMode = options.mode ?? answerMode;
    const usedMode = effectiveChatMode(selectedMode, documentIds.length);
    const fromDraft = options.content === undefined;
    const { user, assistant } = buildPendingTurn(sessionId, content, usedMode, images);
    setSending(true);
    setActiveWisdom(null);
    setTopActions([]);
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
        ...(images.length > 0 ? { images } : {}),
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
        onWisdom(wisdom) {
          setActiveWisdom(wisdom);
          if (wisdom.diagnosis) setActiveDiagnosis(wisdom.diagnosis);
        },
        onDrills(data) {
          const items = data.items as InChatDrill[];
          updateStream((currentView) => currentView ? {
            ...currentView,
            assistant: { ...currentView.assistant, agent_drills_json: items },
          } : currentView);
        },
        onActions(data) {
          const items = data.items as WorkspaceAction[];
          const navItems = items.filter((item) => item.kind !== "prompt");
          if (navItems.length > 0) setTopActions(navItems);
          updateStream((currentView) => currentView ? {
            ...currentView,
            assistant: {
              ...currentView.assistant,
              agent_actions_json: { message_id: data.message_id || currentView.assistant.id, items },
            },
          } : currentView);
        },
      }, controller.signal);

      const currentView = streamRef.current;
      if (!currentView || controller.signal.aborted) return;
      if (result.done) {
        if (!result.content.trim()) throw new ApiError("回答生成失败：服务未返回内容，请重试。", 200);
        finalizeStream(currentView, { messageId: result.message_id, userMessageId: result.user_message_id });
        const pendingAutoTitle = isPendingAutoTitle(current.title);
        if (result.session_title && (pendingAutoTitle || result.session_title !== current.title)) {
          const nextTitle = result.session_title;
          setCurrent((old) => (old?.id === sessionId ? { ...old, title: nextTitle } : old));
          setSessions((old) => old.map((s) => (s.id === sessionId ? { ...s, title: nextTitle } : s)));
          notifySessionsChanged();
        } else if (pendingAutoTitle) {
          void api.session(sessionId).then((fresh) => {
            setCurrent((old) => (old?.id === fresh.id ? fresh : old));
            setSessions((old) => old.map((s) => (s.id === fresh.id ? fresh : s)));
            notifySessionsChanged();
          }).catch(() => undefined);
        } else {
          notifySessionsChanged();
        }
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
          const assistantMessage = normalizeFallbackAssistant(result, usedMode);
          setMessages((old) => [...old, normalizeMessage(result.user_message), assistantMessage]);
          if (result.wisdom && typeof result.wisdom === "object") {
            const normalized = normalizeWisdomEvent(result.wisdom as unknown as Record<string, unknown>);
            setActiveWisdom(normalized);
            if (normalized.diagnosis) setActiveDiagnosis(normalized.diagnosis);
          }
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

  async function truncateFromMessage(message: ChatMessage): Promise<boolean> {
    if (!current || busy || sending || loading || messageLoading || messageEditLock.current) return false;
    const targetIndex = messages.findIndex((item) => item.id === message.id);
    if (targetIndex < 0) return false;
    messageEditLock.current = true;
    try {
      const res = await api.deleteChatMessage(current.id, message.id, true);
      const removed = res.deleted_count || (messages.length - targetIndex);
      setMessages((old) => old.slice(0, targetIndex));
      setSessions((old) => old.map((s) => (
        s.id === current.id ? { ...s, message_count: Math.max(0, s.message_count - removed) } : s
      )));
      setActiveWisdom(null);
      setTopActions([]);
      notifySessionsChanged();
      return true;
    } catch (error) {
      toast(error);
      return false;
    } finally {
      messageEditLock.current = false;
    }
  }

  async function recallMessage(message: ChatMessage) {
    if (!(await truncateFromMessage(message))) return;
    setDraft(message.content);
    toast("已撤回到输入框", "success");
    requestAnimationFrame(() => textarea.current?.focus());
  }

  async function editMessage(message: ChatMessage, nextContent: string) {
    const trimmed = nextContent.trim();
    if (!trimmed || !(await truncateFromMessage(message))) return;
    await send({ content: trimmed });
  }

  const locked = busy || sending || loading;
  const exhausted = usage.used >= usage.limit;

  return {
    sessions, current, messages, documents, scope, setScope,
    answerMode, changeMode, webMode, changeWebMode, usage, exhausted,
    title, setTitle, draft, setDraft, loading, busy, sending,
    messageLoading, messageError, initError, stream, activeWisdom, setActiveWisdom,
    activeDiagnosis, exitingDiagnosis, syncDiagnosisFromCheck, exitDiagnosis, dismissDiagnosis,
    clearActiveWisdom, dismissMicroCheck, dismissWisdomDegraded, topActions, dismissActions, following,
    sessionsOpen, setSessionsOpen, locked, pendingDelete,
    scrollRef, textarea,
    initialize, choose, create, rename, requestRemove, confirmRemove, cancelRemove, send, askVariant,
    recallMessage, editMessage,
    documentImported, handleScroll, resumeFollow,
  };
}
