import { startTransition, useCallback, useEffect, useLayoutEffect, useRef, useState, type SetStateAction } from "react";
import { useLocation, useSearchParams } from "react-router-dom";
import { api, ApiError } from "../../api/client";
import type {
  ChatMessage,
  ChatSession,
  Document,
  ResearchMeta,
  ResearchMode,
  ResponseStyle,
  ThoughtDetail,
  WisdomDiagnosisSummary,
  WisdomMicroCheckSubmitResponse,
  WisdomStreamEvent,
  WorkspaceAction,
} from "../../api/types";
import { QUICK_ASK_TITLE } from "../quickAsk/QuickAskContext";
import { useToast } from "../Toast";
import { triggerSessionAutoExtract } from "../../utils/sessionAutoExtract";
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
  notifySessionsChanged,
  patchDiagnosisFromCheck,
  previousUserContent,
  readPreference,
  savePreference,
  toActiveDiagnosisSummary,
  toRestoredDiagnosisWisdom,
  type StreamView,
} from "./agentChatHelpers";
import { useAgentChatStream } from "./useAgentChatStream";

export { previousUserContent, type StreamView };

const EMPTY_MESSAGES: ChatMessage[] = [];
const SCROLL_BOTTOM_THRESHOLD = 240;

export function useAgentChat() {
  const toast = useToast();
  const [sessions, setSessions] = useState<ChatSession[]>([]);
  const [current, setCurrent] = useState<ChatSession | null>(null);
  const [messageHistory, setMessageHistory] = useState<Record<string, ChatMessage[]>>({});
  const historyRef = useRef(messageHistory);
  useLayoutEffect(() => { historyRef.current = messageHistory; }, [messageHistory]);
  const currentIdRef = useRef<string | null>(null);
  const messages = current ? messageHistory[current.id] ?? EMPTY_MESSAGES : EMPTY_MESSAGES;
  const setSessionMessages = useCallback((id: string, update: SetStateAction<ChatMessage[]>) => {
    setMessageHistory((old) => {
      const next = typeof update === "function" ? update(old[id] ?? EMPTY_MESSAGES) : update;
      return next === old[id] ? old : { ...old, [id]: next };
    });
  }, []);
  const [documents, setDocuments] = useState<Document[]>([]);
  const [scope, setScope] = useState<string[]>([]);
  const [answerMode, setAnswerMode] = useState<ResearchMode>(() => readChatMode());
  const [webMode, setWebMode] = useState<ChatWebMode>(() => readChatWebMode());
  const [usage, setUsage] = useState<WebUsage>(() => readWebUsage());
  const [title, setTitle] = useState("");
  const draftsRef = useRef(new Map<string, string>());
  const [drafts, setDrafts] = useState<ReadonlyMap<string, string>>(draftsRef.current);
  const draft = (current && drafts.get(current.id)) ?? "";
  const setSessionDraft = useCallback((id: string, update: SetStateAction<string>) => {
    const next = new Map(draftsRef.current);
    next.set(id, typeof update === "function" ? update(next.get(id) ?? "") : update);
    draftsRef.current = next;
    setDrafts(next);
  }, []);
  const setDraft = (text: string) => { if (current) setSessionDraft(current.id, text); };
  const [responseStyle, setResponseStyle] = useState<ResponseStyle>(() =>
    readPreference("chat_response_style", ["auto", "concise", "detailed", "visual"], "auto"));
  const [thoughtDetail, setThoughtDetail] = useState<ThoughtDetail>(() =>
    readPreference("chat_thought_detail", ["minimal", "standard", "full"], "standard"));
  const [unlimitedUsage, setUnlimitedUsage] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [messageLoading, setMessageLoading] = useState(false);
  const [messageError, setMessageError] = useState(false);
  const [initError, setInitError] = useState(false);
  const [activeWisdom, setActiveWisdom] = useState<WisdomStreamEvent | null>(null);
  const [activeDiagnosis, setActiveDiagnosis] = useState<WisdomDiagnosisSummary | null>(null);
  const [topActions, setTopActions] = useState<WorkspaceAction[]>([]);
  const [exitingDiagnosis, setExitingDiagnosis] = useState(false);
  const [showScrollBottom, setShowScrollBottom] = useState(false);
  const [sessionsOpen, setSessionsOpen] = useState(false);
  const [pendingDelete, setPendingDelete] = useState<ChatSession | null>(null);
  const followRef = useRef(true);
  const distanceFromBottom = useRef(0);
  const scrollRef = useRef<HTMLDivElement>(null);
  const scrollContentRef = useRef<HTMLDivElement>(null);
  const textarea = useRef<HTMLTextAreaElement>(null);
  const switching = useRef(0);
  const messageEditLock = useRef(false);

  const measureDistanceFromBottom = useCallback((element: HTMLDivElement) => {
    const wasFar = distanceFromBottom.current > SCROLL_BOTTOM_THRESHOLD;
    const distance = Math.max(0, element.scrollHeight - element.scrollTop - element.clientHeight);
    distanceFromBottom.current = distance;
    const isFar = distance > SCROLL_BOTTOM_THRESHOLD;
    if (wasFar !== isFar) setShowScrollBottom(isFar);
    return distance;
  }, []);

  useEffect(() => {
    const element = scrollRef.current;
    const content = scrollContentRef.current;
    if (!element || !content) return;
    const observer = new ResizeObserver(() => measureDistanceFromBottom(element));
    observer.observe(element);
    observer.observe(content);
    return () => observer.disconnect();
  }, [measureDistanceFromBottom]);

  const scrollToBottom = useCallback((behavior: ScrollBehavior = "auto") => {
    const element = scrollRef.current;
    if (element) {
      element.scrollTo({ top: element.scrollHeight, behavior });
      measureDistanceFromBottom(element);
    }
  }, [measureDistanceFromBottom]);

  const usageRequest = useRef(0);
  const updateUsage = useCallback((meta: ResearchMeta) => {
    if (typeof meta.usage_today !== "number" && typeof meta.usage_limit !== "number") return;
    const previous = readWebUsage();
    setUsage(saveWebUsage(meta.usage_today ?? previous.used, meta.usage_limit ?? previous.limit));
  }, []);

  const refreshUsage = useCallback(async () => {
    const request = ++usageRequest.current;
    try {
      const result = await api.webUsage();
      if (request !== usageRequest.current) return;
      setUnlimitedUsage(result.usage_limit === null);
      updateUsage({ usage_today: result.usage_today, usage_limit: result.usage_limit ?? undefined });
    } catch {
      if (request === usageRequest.current) setUsage(readWebUsage());
    }
  }, [updateUsage]);

  const { sending, stream, activeSessionIds, send, retryTurn, reconcileTurns, forgetTurns, cancelStream, consumeUnmountedTurn } = useAgentChatStream({
    current, scope, answerMode, webMode, responseStyle, draft, busy, messageLoading, messageError,
    followRef, textarea, setCurrent, setSessions, setSessionMessages, setSessionDraft, currentIdRef,
    setActiveWisdom, setActiveDiagnosis, setTopActions,
    scrollToBottom, notifySessionsChanged, updateUsage, refreshUsage, toast,
  });

  const changeWebMode = (next: ChatWebMode) => { setWebMode(next); saveChatWebMode(next); };
  const changeMode = (next: ResearchMode) => { setAnswerMode(next); saveChatMode(next); };
  const changeScope = useCallback((nextIds: string[]) => {
    const unique = [...new Set(nextIds)];
    const scopeMode = unique.length > 0 ? "selected" : "off";
    setScope(unique);
    const activeId = currentIdRef.current;
    if (!activeId) return;
    setCurrent((old) => (old?.id === activeId ? { ...old, document_ids: unique, scope_mode: scopeMode } : old));
    setSessions((list) => list.map((item) => (
      item.id === activeId ? { ...item, document_ids: unique, scope_mode: scopeMode } : item
    )));
    void api.updateSessionScope(activeId, {
      document_ids: unique,
      scope_mode: scopeMode,
      ...(current?.excluded_ids?.length ? { excluded_ids: current.excluded_ids } : {}),
    })
      .then((updated) => {
        setCurrent((old) => (old?.id === updated.id ? updated : old));
        setSessions((list) => list.map((item) => (item.id === updated.id ? updated : item)));
      })
      .catch((error) => {
        if (error instanceof ApiError && [404, 405, 501].includes(error.status)) return;
        toast(error);
      });
  }, [current?.excluded_ids, toast]);

  const excludeDocumentInSession = useCallback((documentId: string, docTitle: string) => {
    const activeId = currentIdRef.current;
    if (!activeId) return;
    const prevExcluded = current?.excluded_ids ?? [];
    if (prevExcluded.includes(documentId)) { toast(`「${docTitle}」已在当前会话排除列表中`); return; }
    const nextExcluded = [...prevExcluded, documentId];
    const nextDocIds = scope.filter((id) => id !== documentId);
    const nextMode = current?.scope_mode ?? (nextDocIds.length > 0 ? "selected" : "auto");
    setScope(nextDocIds);
    setCurrent((old) => (old?.id === activeId ? { ...old, document_ids: nextDocIds, excluded_ids: nextExcluded } : old));
    setSessions((list) => list.map((item) => (item.id === activeId ? { ...item, document_ids: nextDocIds, excluded_ids: nextExcluded } : item)));
    void api.updateSessionScope(activeId, { document_ids: nextDocIds, scope_mode: nextMode, excluded_ids: nextExcluded })
      .then((updated) => {
        setCurrent((old) => (old?.id === updated.id ? updated : old));
        setSessions((list) => list.map((item) => (item.id === updated.id ? updated : item)));
        toast(`已从当前会话排除「${docTitle}」`, "success");
      })
      .catch((error) => toast(error));
  }, [current?.excluded_ids, current?.scope_mode, scope, toast]);

  const excludeAndRetry = useCallback((documentId: string | number, question: string) => {
    const trimmed = question.trim();
    if (!trimmed) return;
    const normalizedId = typeof documentId === "number" ? documentId : /^\d+$/.test(documentId) ? Number(documentId) : documentId;
    void send({ content: trimmed, excludeDocumentIds: [normalizedId] });
  }, [send]);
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

  useEffect(() => () => {
    const activeId = currentIdRef.current;
    if (activeId) triggerSessionAutoExtract(activeId, historyRef.current[activeId], "session_end");
  }, []);

  const choose = useCallback(async (session: ChatSession) => {
    const prevId = currentIdRef.current;
    if (prevId && prevId !== session.id) {
      triggerSessionAutoExtract(prevId, historyRef.current[prevId], "session_switch");
    }
    const cached = historyRef.current[session.id];
    currentIdRef.current = session.id;
    setActiveWisdom(null);
    setActiveDiagnosis(null);
    const sequence = ++switching.current;
    setCurrent(session);
    setSessionsOpen(false);
    setTitle(session.title);
    setScope(session.document_ids);
    setTopActions([]);
    setMessageLoading(cached === undefined);
    setMessageError(false);
    followRef.current = true;
    distanceFromBottom.current = 0;
    setShowScrollBottom(false);
    try {
      const [data, diag] = await Promise.all([
        api.messages(session.id),
        api.activeWisdomDiagnosis(session.id).catch(() => null),
      ]);
      if (sequence === switching.current) {
        const saved = data.filter(Boolean).map(normalizeMessage);
        reconcileTurns(session.id, saved);
        const unmountedTurn = consumeUnmountedTurn(session.id);
        const applyRefresh = () => {
          setSessionMessages(session.id, (old) => {
            // A send or edit after this request started takes precedence over the snapshot.
            if (sequence !== switching.current || (cached && old !== cached)) return old;
            const key = (item: ChatMessage) => item.client_turn_id ? item.role + ":" + item.client_turn_id : item.id;
            const savedIds = new Set(saved.map(key));
            const localById = new Map(old.map((item) => [key(item), item]));
            if (unmountedTurn) {
              localById.set(key(unmountedTurn.user), unmountedTurn.user);
              localById.set(key(unmountedTurn.assistant), unmountedTurn.assistant);
            }
            const next = [
              ...saved.map((item) => {
                const local = localById.get(key(item));
                if (!local) return item;
                const merged = { ...item, stages: local.stages ?? item.stages, trace_elapsed_ms: local.trace_elapsed_ms };
                const keys = Object.keys({ ...local, ...merged }) as (keyof ChatMessage)[];
                return keys.every((key) => JSON.stringify(local[key]) === JSON.stringify(merged[key])) ? local : merged;
              }),
              ...old.filter((item) => !savedIds.has(key(item)) && /^(user|assistant)-\d+-/.test(item.id)),
              ...(unmountedTurn && unmountedTurn.hasError && !savedIds.has(key(unmountedTurn.assistant))
                ? [unmountedTurn.user, unmountedTurn.assistant]
                : []),
            ];
            return next.length === old.length && next.every((item, index) => item === old[index]) ? old : next;
          });
          const summary = toActiveDiagnosisSummary(diag);
          setActiveDiagnosis((old) => sequence === switching.current ? old ?? summary : old);
          const restored = toRestoredDiagnosisWisdom(diag, summary);
          if (restored) setActiveWisdom((old) => sequence === switching.current ? old ?? restored : old);
        };
        if (cached) startTransition(applyRefresh);
        else applyRefresh();
      }
    } catch (error) {
      if (!cached && sequence === switching.current) { toast(error); setMessageError(true); }
    } finally {
      if (!cached && sequence === switching.current) setMessageLoading(false);
    }
  }, [consumeUnmountedTurn, reconcileTurns, setSessionMessages, toast]);

  const [searchParams] = useSearchParams();
  const { key: locationKey } = useLocation();
  const deepLinkSession = searchParams.get("session");
  const deepLinkPrompt = searchParams.get("prompt");
  const deepLinkChosen = useRef<string | null>(null);
  const deepLinkPromptApplied = useRef<string | null>(null);

  useEffect(() => {
    if (!deepLinkSession || deepLinkChosen.current === locationKey) return;
    const target = sessions.find((item) => item.id === deepLinkSession);
    if (!target) return;
    deepLinkChosen.current = locationKey;
    if (current?.id !== target.id) void choose(target);
  }, [deepLinkSession, locationKey, sessions, current?.id, choose]);

  useEffect(() => {
    if (!deepLinkPrompt || !current?.id || deepLinkPromptApplied.current === locationKey) return;
    deepLinkPromptApplied.current = locationKey;
    setSessionDraft(current.id, deepLinkPrompt);
  }, [deepLinkPrompt, current?.id, locationKey, setSessionDraft]);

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

  const activeSessionKey = JSON.stringify(sessions
    .filter((session) => activeSessionIds.includes(session.id)
      && sessions.filter((item) => item.title === session.title).length === 1)
    .map((session) => session.title));

  useEffect(() => {
    window.dispatchEvent(new CustomEvent("mindnook:streaming-titles", { detail: JSON.parse(activeSessionKey) }));
  }, [activeSessionKey]);

  useEffect(() => { void refreshUsage(); }, [refreshUsage]);

  useEffect(() => {
    followRef.current = true;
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
    followRef.current = measureDistanceFromBottom(element) < 80;
  }

  function resumeFollow() {
    followRef.current = true;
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
      setCurrent((old) => old?.id === session.id ? session : old);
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
      cancelStream(session.id, false);
      await api.deleteSession(session.id);
      forgetTurns(session.id);
      draftsRef.current.delete(session.id);
      setMessageHistory(({ [session.id]: _removed, ...rest }) => rest);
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
      toast(`已删除会话「${session.title}」`, "success", {
        durationMs: 5000,
        actionLabel: "撤销",
        onAction: async () => {
          try {
            await api.restoreSession(session.id);
            const refreshed = (await api.sessions()).filter((item) => item.title !== QUICK_ASK_TITLE);
            setSessions(refreshed);
            const restored = refreshed.find((item) => item.id === session.id);
            if (restored) await choose(restored);
            notifySessionsChanged();
            toast(`已恢复会话「${session.title}」`, "success");
          } catch (restoreError) {
            if (restoreError instanceof ApiError && [404, 405, 501].includes(restoreError.status)) {
              toast("当前服务暂未启用会话恢复接口", "error");
            } else {
              toast(restoreError);
            }
          }
        },
      });
    } catch (error) {
      toast(error);
    } finally {
      setBusy(false);
    }
  }

  function askVariant(question: string, answer: string) {
    void send({ content: buildVariantPrompt(question, answer), mode: "tutor" });
  }

  async function truncateFromMessage(message: ChatMessage, sessionId: string): Promise<boolean> {
    const targetIndex = messages.findIndex((item) => item.id === message.id);
    if (targetIndex < 0) return false;
    messageEditLock.current = true;
    try {
      if (!message.id.startsWith("user-")) {
        const result = await api.deleteChatMessage(sessionId, message.id);
        setSessions((old) => old.map((session) => session.id === sessionId
          ? { ...session, message_count: Math.max(0, session.message_count - result.deleted_count) }
          : session));
      }
      forgetTurns(sessionId, messages.slice(targetIndex));
      setSessionMessages(sessionId, (old) => old.slice(0, targetIndex));
      if (currentIdRef.current === sessionId) {
        setActiveWisdom(null);
        setTopActions([]);
      }
      notifySessionsChanged();
      return true;
    } catch (error) {
      toast(error);
      return false;
    } finally {
      messageEditLock.current = false;
    }
  }

  async function recallMessage(messageId: string) {
    if (!current || busy || messageLoading || messageEditLock.current) return;
    const sessionId = current.id;
    const pending = stream?.user.id === messageId ? stream.user : null;
    const message = pending ?? messages.find((item) => item.id === messageId && item.role === "user");
    if (!message) return;
    cancelStream(sessionId, false);
    if (!pending && !(await truncateFromMessage(message, sessionId))) return;
    setSessionDraft(sessionId, message.content);
    toast("已撤回到输入框", "success");
    if (currentIdRef.current === sessionId) textarea.current?.focus();
  }

  async function editMessage(message: ChatMessage, nextContent: string) {
    const trimmed = nextContent.trim();
    if (!current || !trimmed || busy || sending || messageLoading || messageEditLock.current) return;
    if (!messages.some((item) => item.id === message.id && item.role === "user")) return;
    toast("编辑后的文字将作为新一轮发送，原消息和后续对话都会保留。", "success");
    await send({ content: trimmed, edited: true });
  }

  const locked = busy || loading;
  const exhausted = !unlimitedUsage && usage.used >= usage.limit;

  return {
    sessions, current, documents, scope, setScope, changeScope,
    messages: stream ? messages.filter((item) => item.client_turn_id !== stream.user.client_turn_id) : messages,
    answerMode, changeMode, webMode, changeWebMode, usage, exhausted, unlimitedUsage,
    responseStyle, thoughtDetail,
    changeResponseStyle: (value: ResponseStyle) => { setResponseStyle(value); savePreference("chat_response_style", value); },
    changeThoughtDetail: (value: ThoughtDetail) => { setThoughtDetail(value); savePreference("chat_thought_detail", value); },
    title, setTitle, draft, setDraft, loading, busy, sending,
    messageLoading, messageError, initError, stream, activeSessionIds, cancelStream, activeWisdom, setActiveWisdom,
    activeDiagnosis, exitingDiagnosis, syncDiagnosisFromCheck, exitDiagnosis, dismissDiagnosis,
    clearActiveWisdom, dismissMicroCheck, dismissWisdomDegraded, topActions, dismissActions, showScrollBottom,
    sessionsOpen, setSessionsOpen, locked, pendingDelete,
    scrollRef, scrollContentRef, textarea,
    initialize, choose, create, rename, requestRemove, confirmRemove, cancelRemove, send, askVariant,
    excludeDocumentInSession, excludeAndRetry,
    recallMessage, editMessage, retryTurn,
    documentImported, handleScroll, resumeFollow,
  };
}
