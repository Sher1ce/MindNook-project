import { useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "../../api/client";
import type {
  ChatMessage,
  ChatSession,
  Document,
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
  readChatMode,
  readChatWebMode,
  readWebUsage,
  saveChatMode,
  saveChatWebMode,
  saveWebUsage,
  type ChatWebMode,
  type WebUsage,
} from "../../utils/research";
import {
  buildVariantPrompt,
  normalizeMessage,
  patchDiagnosisFromCheck,
  previousUserContent,
  toActiveDiagnosisSummary,
  toRestoredDiagnosisWisdom,
  type StreamView,
} from "./agentChatHelpers";
import { useAgentChatStream } from "./useAgentChatStream";

export { previousUserContent, type StreamView };

function notifySessionsChanged() {
  window.dispatchEvent(new CustomEvent("ai-learner:sessions-changed", { detail: { source: "chat" } }));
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
  const [messageLoading, setMessageLoading] = useState(false);
  const [messageError, setMessageError] = useState(false);
  const [initError, setInitError] = useState(false);
  const [activeWisdom, setActiveWisdom] = useState<WisdomStreamEvent | null>(null);
  const [activeDiagnosis, setActiveDiagnosis] = useState<WisdomDiagnosisSummary | null>(null);
  const [topActions, setTopActions] = useState<WorkspaceAction[]>([]);
  const [exitingDiagnosis, setExitingDiagnosis] = useState(false);
  const [following, setFollowing] = useState(true);
  const [sessionsOpen, setSessionsOpen] = useState(false);
  const [pendingDelete, setPendingDelete] = useState<ChatSession | null>(null);
  const followRef = useRef(true);
  const scrollRef = useRef<HTMLDivElement>(null);
  const textarea = useRef<HTMLTextAreaElement>(null);
  const switching = useRef(0);
  const messageEditLock = useRef(false);

  const scrollToBottom = useCallback((behavior: ScrollBehavior = "auto") => {
    const element = scrollRef.current;
    if (element) element.scrollTo({ top: element.scrollHeight, behavior });
  }, []);

  const updateUsage = useCallback((meta: ResearchMeta) => {
    if (typeof meta.usage_today !== "number" && typeof meta.usage_limit !== "number") return;
    const previous = readWebUsage();
    setUsage(saveWebUsage(meta.usage_today ?? previous.used, meta.usage_limit ?? previous.limit));
  }, []);

  const { sending, stream, send, cancelStream, disposeStream } = useAgentChatStream({
    current, scope, answerMode, webMode, draft, busy, messageLoading, messageError,
    followRef, textarea, setCurrent, setSessions, setMessages, setDraft, setFollowing,
    setActiveWisdom, setActiveDiagnosis, setTopActions,
    scrollToBottom, notifySessionsChanged, updateUsage, toast,
  });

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
    cancelStream();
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
  }, [cancelStream, toast]);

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

  useEffect(() => disposeStream, [disposeStream]);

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
