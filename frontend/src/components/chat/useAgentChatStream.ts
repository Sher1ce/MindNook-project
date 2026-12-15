import { useCallback, useRef, useState, type Dispatch, type MutableRefObject, type RefObject, type SetStateAction } from "react";
import { api, ApiError, normalizeWisdomEvent, streamMessage, StreamUnsupportedError } from "../../api/client";
import type {
  ChatMessage,
  ChatSession,
  InChatDrill,
  ResearchMeta,
  ResearchMode,
  ResponseStyle,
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

interface SendOptions {
  content?: string;
  mode?: ResearchMode;
  images?: string[];
  quote?: string;
  edited?: boolean;
  onCommitted?: () => void;
}

interface PendingTurn {
  id: string;
  sessionId: string;
  content: string;
  images: string[];
  documentIds: string[];
  webSearch: ReturnType<typeof webSearchValue>;
  selectedMode: ResearchMode;
  style: ResponseStyle;
  draftText?: string;
  onCommitted?: () => void;
}

interface AgentChatStreamOptions {
  current: ChatSession | null;
  scope: string[];
  answerMode: ResearchMode;
  webMode: ChatWebMode;
  responseStyle: ResponseStyle;
  draft: string;
  busy: boolean;
  messageLoading: boolean;
  messageError: boolean;
  followRef: MutableRefObject<boolean>;
  textarea: RefObject<HTMLTextAreaElement>;
  setCurrent: Dispatch<SetStateAction<ChatSession | null>>;
  setSessions: Dispatch<SetStateAction<ChatSession[]>>;
  setSessionMessages: (id: string, update: SetStateAction<ChatMessage[]>) => void;
  setSessionDraft: (id: string, update: SetStateAction<string>) => void;
  currentIdRef: MutableRefObject<string | null>;
  setActiveWisdom: Dispatch<SetStateAction<WisdomStreamEvent | null>>;
  setActiveDiagnosis: Dispatch<SetStateAction<WisdomDiagnosisSummary | null>>;
  setTopActions: Dispatch<SetStateAction<WorkspaceAction[]>>;
  scrollToBottom: () => void;
  notifySessionsChanged: () => void;
  updateUsage: (meta: ResearchMeta) => void;
  refreshUsage: () => Promise<void>;
  toast: ReturnType<typeof useToast>;
}

export function useAgentChatStream({
  current, scope, answerMode, webMode, responseStyle, draft, busy, messageLoading, messageError,
  followRef, textarea, setCurrent, setSessions, setSessionMessages, setSessionDraft, currentIdRef,
  setActiveWisdom, setActiveDiagnosis, setTopActions,
  scrollToBottom, notifySessionsChanged, updateUsage, refreshUsage, toast,
}: AgentChatStreamOptions) {
  const [views, setViews] = useState<ReadonlyMap<string, StreamView>>(() => new Map());
  const activeRef = useRef(new Map<string, { controller: AbortController; view: StreamView; frame: number | null }>());
  const pending = useRef(new Map<string, PendingTurn>());
  const acknowledge = useCallback((turn: PendingTurn) => {
    if (!pending.current.delete(turn.id)) return;
    if (turn.draftText !== undefined) {
      setSessionDraft(turn.sessionId, (old) => old === turn.draftText ? "" : old);
    }
    turn.onCommitted?.();
  }, [setSessionDraft]);

  const reconcileTurns = useCallback((id: string, saved: ChatMessage[]) => {
    for (const item of saved) {
      const turn = item.client_turn_id && pending.current.get(item.client_turn_id);
      if (turn && turn.sessionId === id && item.role === "assistant") acknowledge(turn);
    }
  }, [acknowledge]);

  const forgetTurns = useCallback((id: string, removed?: ChatMessage[]) => {
    const ids = removed && new Set(removed.map((message) => message.client_turn_id));
    for (const [key, turn] of pending.current) {
      if (turn.sessionId === id && (!ids || ids.has(key))) pending.current.delete(key);
    }
  }, []);

  const publish = useCallback((sessionId: string, view: StreamView | null) => {
    setViews((old) => {
      const next = new Map(old);
      if (view) next.set(sessionId, view);
      else next.delete(sessionId);
      return next;
    });
  }, []);

  const remove = useCallback((sessionId: string) => {
    const active = activeRef.current.get(sessionId);
    if (active?.frame != null) cancelAnimationFrame(active.frame);
    activeRef.current.delete(sessionId);
    publish(sessionId, null);
  }, [publish]);

  const cancelStream = useCallback((sessionId: string, preserve = true) => {
    const active = activeRef.current.get(sessionId);
    if (!active) return;
    if (!preserve && active.view.user.client_turn_id) pending.current.delete(active.view.user.client_turn_id);
    active.controller.abort();
    remove(sessionId);
    const { user, assistant } = active.view;
    if (preserve && pending.current.has(user.client_turn_id!)) {
      setSessionMessages(sessionId, (old) => [
        ...old.filter((item) => item.client_turn_id !== user.client_turn_id),
        user, { ...assistant, stream_error: "已停止生成" },
      ]);
    }
  }, [remove, setSessionMessages]);

  const disposeStream = useCallback(() => {
    for (const active of activeRef.current.values()) {
      active.controller.abort();
      if (active.frame !== null) cancelAnimationFrame(active.frame);
    }
    activeRef.current.clear();
  }, []);

  const sessionId = current?.id ?? "";
  const stream = views.get(sessionId) ?? null;
  const sending = views.has(sessionId);

  function retryTurn(id: string) {
    const turn = pending.current.get(id);
    if (turn && current?.id === turn.sessionId) void send({}, turn);
  }

  async function send(options: SendOptions = {}, retry?: PendingTurn) {
    if (!current || busy || messageLoading || messageError || activeRef.current.has(current.id)) return;
    const sessionId = current.id;
    const images = retry?.images ?? (options.images ?? []).filter(Boolean);
    const content = retry?.content ?? formatOutgoingChatContent(
      (options.content ?? draft).trim(), (options.quote ?? "").trim(), images.length,
    );
    if (!content) return;
    const previous = retry ?? [...pending.current.values()].find((item) =>
      item.sessionId === sessionId && item.content === content && item.images.length === images.length &&
      item.style === responseStyle && item.selectedMode === (options.mode ?? answerMode) &&
      item.webSearch === webSearchValue(webMode) && item.documentIds.length === scope.length &&
      item.documentIds.every((id, i) => id === scope[i]) &&
      item.images.every((image, i) => image === images[i]));
    const turn: PendingTurn = previous ? {
      ...previous,
      ...(options.onCommitted ? { onCommitted: options.onCommitted, draftText: draft } : {}),
    } : {
      id: Array.from(crypto.getRandomValues(new Uint8Array(16)), (n) => n.toString(16).padStart(2, "0")).join(""),
      sessionId, images, content, documentIds: scope, webSearch: webSearchValue(webMode),
      selectedMode: options.mode ?? answerMode, style: responseStyle,
      draftText: options.content === undefined ? draft : options.edited && !draft ? content : undefined,
      onCommitted: options.onCommitted,
    };
    pending.current.set(turn.id, turn);
    const { documentIds, webSearch, selectedMode, style } = turn;
    const usedMode = effectiveChatMode(selectedMode, documentIds.length);
    const { user, assistant } = buildPendingTurn(sessionId, content, usedMode, images);
    user.client_turn_id = assistant.client_turn_id = turn.id;
    setActiveWisdom(null);
    setTopActions([]);
    if (options.edited && !draft) setSessionDraft(sessionId, content);
    followRef.current = true;
    const controller = new AbortController();
    const started = performance.now();
    const view: StreamView = { sessionId, user, assistant, activeStage: null, phase: "connecting" };
    const active = { controller, view, frame: null as number | null };
    activeRef.current.set(sessionId, active);
    publish(sessionId, view);
    if (!retry) {
      if (turn.draftText !== undefined) {
        const sentDraft = turn.draftText;
        setSessionDraft(sessionId, (old) => (old === sentDraft ? "" : old));
        turn.draftText = undefined;
      }
      turn.onCommitted?.();
      turn.onCommitted = undefined;
    }

    const isVisible = () => currentIdRef.current === sessionId;
    function updateStream(update: (view: StreamView) => StreamView) {
      if (controller.signal.aborted) return;
      active.view = update(active.view);
      if (active.frame === null) {
        active.frame = requestAnimationFrame(() => {
          active.frame = null;
          publish(sessionId, active.view);
        });
      }
    }

    function finalizeStream(currentView: StreamView, options: { messageId?: string | null; userMessageId?: string | null; error?: string }) {
      const user = { ...currentView.user, id: options.userMessageId || currentView.user.id };
      const assistant = {
        ...currentView.assistant,
        id: options.messageId || currentView.assistant.id,
        trace_elapsed_ms: Math.round(performance.now() - started),
        ...(options.error ? { stream_error: options.error } : {}),
      };
      setSessionMessages(sessionId, (old) => [
        ...old.filter((item) => item.client_turn_id !== turn.id && item.id !== user.id && item.id !== assistant.id), user, assistant,
      ]);
      if (!options.error) {
        acknowledge(turn);
        setSessions((old) => old.map((session) => (
          session.id === sessionId ? { ...session, message_count: session.message_count + 2 } : session
        )));
      }
    }

    try {
      const result = await streamMessage(sessionId, {
        content,
        document_ids: documentIds,
        web_search: webSearch,
        mode: selectedMode,
        response_style: style,
        client_turn_id: turn.id,
        ...(images.length > 0 ? { images } : {}),
      }, {
        onStage(event) {
          const stage = { ...event, at: performance.now() - started };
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
              : appendStage(stages, { stage: "generate", detail: "正在整理答案…", at: performance.now() - started });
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
          if (controller.signal.aborted || !isVisible()) return;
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
          const navItems = items.filter((item) => item.kind !== "prompt" && item.kind !== "confirm_course_spec" && item.route);
          if (navItems.length > 0 && isVisible() && !controller.signal.aborted) setTopActions(navItems);
          updateStream((currentView) => currentView ? {
            ...currentView,
            assistant: {
              ...currentView.assistant,
              agent_actions_json: { message_id: data.message_id || currentView.assistant.id, items },
            },
          } : currentView);
        },
        onConfirmationRequired(confirmation) {
          updateStream((currentView) => currentView ? {
            ...currentView,
            assistant: { ...currentView.assistant, confirmation_required: confirmation },
          } : currentView);
        },
      }, controller.signal);

      const currentView = active.view;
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
      } else {
        throw new ApiError("流式连接中断，请重试本轮。", 200);
      }
    } catch (error) {
      if (controller.signal.aborted) return;
      let failure = error;
      if (error instanceof StreamUnsupportedError) {
        updateStream((currentView) => currentView ? {
          ...currentView,
          phase: "fallback",
          activeStage: { stage: "generate", detail: "当前环境不支持流式，正在生成回答…" },
        } : currentView);
        try {
          const result = await api.send(sessionId, content, documentIds, webSearch === "off" ? "off" : "fallback", selectedMode, undefined, controller.signal, style, images, turn.id);
          if (controller.signal.aborted) return;
          acknowledge(turn);
          const assistantMessage = normalizeFallbackAssistant(result, usedMode);
          const userMessage = normalizeMessage(result.user_message);
          setSessionMessages(sessionId, (old) => [
            ...old.filter((item) => item.client_turn_id !== turn.id && item.id !== userMessage.id && item.id !== assistantMessage.id), userMessage, assistantMessage,
          ]);
          if (isVisible() && result.wisdom && typeof result.wisdom === "object") {
            const normalized = normalizeWisdomEvent(result.wisdom as unknown as Record<string, unknown>);
            setActiveWisdom(normalized);
            if (normalized.diagnosis) setActiveDiagnosis(normalized.diagnosis);
          }
          setSessions((old) => old.map((session) => (
            session.id === sessionId ? { ...session, message_count: session.message_count + 2 } : session
          )));
          notifySessionsChanged();
          return;
        } catch (fallbackError) {
          if (controller.signal.aborted) return;
          failure = fallbackError;
        }
      }
      if (!pending.current.has(turn.id)) return;
      const detail = failure instanceof Error ? failure.message : "回答生成失败，请稍后重试。";
      toast("发送未确认，已保留本轮内容，可点击「重试本轮」。");
      finalizeStream(active.view, { error: detail });
    } finally {
      if (activeRef.current.get(sessionId) === active) remove(sessionId);
      void refreshUsage();
      if (!controller.signal.aborted && isVisible() && followRef.current) scrollToBottom();
      if (!controller.signal.aborted && isVisible() && document.activeElement === document.body) textarea.current?.focus();
    }
  }

  return { sending, stream, activeSessionIds: [...views.keys()], send, retryTurn, reconcileTurns, forgetTurns, cancelStream, disposeStream };
}
