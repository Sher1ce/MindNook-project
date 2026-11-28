import { useCallback, useRef, useState, type Dispatch, type MutableRefObject, type RefObject, type SetStateAction } from "react";
import { api, ApiError, normalizeWisdomEvent, streamMessage, StreamUnsupportedError } from "../../api/client";
import type {
  ChatMessage,
  ChatSession,
  InChatDrill,
  ResearchMeta,
  ResearchMode,
  WisdomDiagnosisSummary,
  WisdomStreamEvent,
  WorkspaceAction,
} from "../../api/types";
import { effectiveChatMode, webSearchValue, type ChatWebMode } from "../../utils/research";
import type { useToast } from "../Toast";
import {
  appendStage,
  buildPendingTurn,
  formatOutgoingChatContent,
  isPendingAutoTitle,
  metaToMessage,
  normalizeFallbackAssistant,
  normalizeMessage,
  type StreamView,
} from "./agentChatHelpers";

interface AgentChatStreamOptions {
  current: ChatSession | null;
  scope: string[];
  answerMode: ResearchMode;
  webMode: ChatWebMode;
  draft: string;
  busy: boolean;
  messageLoading: boolean;
  messageError: boolean;
  followRef: MutableRefObject<boolean>;
  textarea: RefObject<HTMLTextAreaElement>;
  setCurrent: Dispatch<SetStateAction<ChatSession | null>>;
  setSessions: Dispatch<SetStateAction<ChatSession[]>>;
  setMessages: Dispatch<SetStateAction<ChatMessage[]>>;
  setDraft: Dispatch<SetStateAction<string>>;
  setFollowing: Dispatch<SetStateAction<boolean>>;
  setActiveWisdom: Dispatch<SetStateAction<WisdomStreamEvent | null>>;
  setActiveDiagnosis: Dispatch<SetStateAction<WisdomDiagnosisSummary | null>>;
  setTopActions: Dispatch<SetStateAction<WorkspaceAction[]>>;
  scrollToBottom: () => void;
  notifySessionsChanged: () => void;
  updateUsage: (meta: ResearchMeta) => void;
  toast: ReturnType<typeof useToast>;
}

export function useAgentChatStream({
  current, scope, answerMode, webMode, draft, busy, messageLoading, messageError,
  followRef, textarea, setCurrent, setSessions, setMessages, setDraft, setFollowing,
  setActiveWisdom, setActiveDiagnosis, setTopActions,
  scrollToBottom, notifySessionsChanged, updateUsage, toast,
}: AgentChatStreamOptions) {
  const [sending, setSending] = useState(false);
  const [stream, setStream] = useState<StreamView | null>(null);
  const streamRef = useRef<StreamView | null>(null);
  const frameRef = useRef<number | null>(null);
  const abortRef = useRef<AbortController | null>(null);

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

  const cancelStream = useCallback(() => {
    abortRef.current?.abort();
    abortRef.current = null;
    commitStream(null);
  }, [commitStream]);

  const disposeStream = useCallback(() => {
    abortRef.current?.abort();
    if (frameRef.current !== null) cancelAnimationFrame(frameRef.current);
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
  }, [commitStream, followRef, scrollToBottom, setMessages, setSessions]);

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

  return { sending, stream, send, cancelStream, disposeStream };
}
