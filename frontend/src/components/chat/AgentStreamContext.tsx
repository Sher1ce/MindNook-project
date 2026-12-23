import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type Dispatch,
  type MutableRefObject,
  type ReactNode,
  type RefObject,
  type SetStateAction,
} from "react";
import { api, ApiError, normalizeWisdomEvent, streamMessage, StreamUnsupportedError } from "../../api/client";
import type {
  ChatMessage,
  ChatSession,
  ChatSkill,
  InChatDrill,
  ResearchMeta,
  ResearchMode,
  ResponseStyle,
  WisdomDiagnosisSummary,
  WisdomStreamEvent,
  WorkspaceAction,
} from "../../api/types";
import { effectiveChatMode, webSearchValue, type ChatWebMode } from "../../utils/research";
import { useToast } from "../Toast";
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

export interface SendStreamOptions {
  content?: string;
  mode?: ResearchMode;
  images?: string[];
  quote?: string;
  edited?: boolean;
  skill?: ChatSkill;
  skillArgs?: Record<string, unknown>;
  excludeDocumentIds?: (number | string)[];
  onCommitted?: () => void;
}

export interface PendingTurn {
  id: string;
  sessionId: string;
  content: string;
  images: string[];
  documentIds: string[];
  excludeDocumentIds?: (number | string)[];
  webSearch: ReturnType<typeof webSearchValue>;
  selectedMode: ResearchMode;
  style: ResponseStyle;
  skill?: ChatSkill;
  skillArgs?: Record<string, unknown>;
  draftText?: string;
  onCommitted?: () => void;
}

export interface AgentStreamViewHooks {
  currentIdRef: MutableRefObject<string | null>;
  followRef: MutableRefObject<boolean>;
  textarea: RefObject<HTMLTextAreaElement>;
  setCurrent: Dispatch<SetStateAction<ChatSession | null>>;
  setSessions: Dispatch<SetStateAction<ChatSession[]>>;
  setSessionMessages: (id: string, update: SetStateAction<ChatMessage[]>) => void;
  setSessionDraft: (id: string, update: SetStateAction<string>) => void;
  setActiveWisdom: Dispatch<SetStateAction<WisdomStreamEvent | null>>;
  setActiveDiagnosis: Dispatch<SetStateAction<WisdomDiagnosisSummary | null>>;
  setTopActions: Dispatch<SetStateAction<WorkspaceAction[]>>;
  scrollToBottom: () => void;
  notifySessionsChanged: () => void;
  updateUsage: (meta: ResearchMeta) => void;
  refreshUsage: () => Promise<void>;
}

export interface StartStreamRequest {
  current: ChatSession;
  scope: string[];
  answerMode: ResearchMode;
  webMode: ChatWebMode;
  responseStyle: ResponseStyle;
  draft: string;
  options?: SendStreamOptions;
  retry?: PendingTurn;
}

interface ActiveStreamEntry {
  controller: AbortController;
  view: StreamView;
  frame: number | null;
  sessionTitle: string;
}

interface UnconsumedTurn {
  user: ChatMessage;
  assistant: ChatMessage;
  hasError: boolean;
}

interface AgentStreamContextValue {
  views: ReadonlyMap<string, StreamView>;
  registerHooks: (hooks: AgentStreamViewHooks) => () => void;
  startStream: (req: StartStreamRequest) => Promise<void>;
  retryTurn: (turnId: string, current: ChatSession | null, ctx: Omit<StartStreamRequest, "current" | "options" | "retry">) => void;
  reconcileTurns: (sessionId: string, saved: ChatMessage[]) => void;
  forgetTurns: (sessionId: string, removed?: ChatMessage[]) => void;
  cancelStream: (sessionId: string, preserve?: boolean) => void;
  consumeUnmountedTurn: (sessionId: string) => UnconsumedTurn | null;
}

const AgentStreamContext = createContext<AgentStreamContextValue | null>(null);

function dispatchSessionsChanged() {
  window.dispatchEvent(new CustomEvent("ai-learner:sessions-changed", { detail: { source: "chat" } }));
}

export function AgentStreamProvider({ children }: { children: ReactNode }) {
  const toast = useToast();
  const [views, setViews] = useState<ReadonlyMap<string, StreamView>>(() => new Map());
  const activeRef = useRef(new Map<string, ActiveStreamEntry>());
  const pendingRef = useRef(new Map<string, PendingTurn>());
  const unconsumedRef = useRef(new Map<string, UnconsumedTurn>());
  const hooksRef = useRef<AgentStreamViewHooks | null>(null);

  const registerHooks = useCallback((hooks: AgentStreamViewHooks) => {
    hooksRef.current = hooks;
    return () => {
      if (hooksRef.current === hooks) hooksRef.current = null;
    };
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

  const acknowledge = useCallback((turn: PendingTurn) => {
    if (!pendingRef.current.delete(turn.id)) return;
    if (turn.draftText !== undefined) {
      hooksRef.current?.setSessionDraft(turn.sessionId, (old) => (old === turn.draftText ? "" : old));
    }
    turn.onCommitted?.();
  }, []);

  const reconcileTurns = useCallback((sessionId: string, saved: ChatMessage[]) => {
    for (const item of saved) {
      const turn = item.client_turn_id && pendingRef.current.get(item.client_turn_id);
      if (turn && turn.sessionId === sessionId && item.role === "assistant") acknowledge(turn);
    }
  }, [acknowledge]);

  const forgetTurns = useCallback((sessionId: string, removed?: ChatMessage[]) => {
    const ids = removed && new Set(removed.map((message) => message.client_turn_id));
    for (const [key, turn] of pendingRef.current) {
      if (turn.sessionId === sessionId && (!ids || ids.has(key))) pendingRef.current.delete(key);
    }
    if (!removed) unconsumedRef.current.delete(sessionId);
  }, []);

  const consumeUnmountedTurn = useCallback((sessionId: string) => {
    const turn = unconsumedRef.current.get(sessionId) ?? null;
    if (turn) unconsumedRef.current.delete(sessionId);
    return turn;
  }, []);

  const cancelStream = useCallback((sessionId: string, preserve = true) => {
    const active = activeRef.current.get(sessionId);
    if (!active) return;
    if (!preserve && active.view.user.client_turn_id) pendingRef.current.delete(active.view.user.client_turn_id);
    active.controller.abort();
    remove(sessionId);
    const { user, assistant } = active.view;
    if (preserve && pendingRef.current.has(user.client_turn_id!)) {
      const stopped = { ...assistant, stream_error: "已停止生成" };
      if (hooksRef.current) {
        hooksRef.current.setSessionMessages(sessionId, (old) => [
          ...old.filter((item) => item.client_turn_id !== user.client_turn_id),
          user,
          stopped,
        ]);
      } else {
        unconsumedRef.current.set(sessionId, { user, assistant: stopped, hasError: true });
      }
    }
  }, [remove]);

  // 仅在 Provider 卸载（退出登录或切换账号）时中止全部活跃流
  useEffect(() => () => {
    for (const active of activeRef.current.values()) {
      active.controller.abort();
      if (active.frame !== null) cancelAnimationFrame(active.frame);
    }
    activeRef.current.clear();
  }, []);

  const startStream = useCallback(async ({
    current, scope, answerMode, webMode, responseStyle, draft, options = {}, retry,
  }: StartStreamRequest) => {
    const sessionId = current.id;
    if (activeRef.current.has(sessionId)) return;
    const images = retry?.images ?? (options.images ?? []).filter(Boolean);
    const content = retry?.content ?? formatOutgoingChatContent(
      (options.content ?? draft).trim(), (options.quote ?? "").trim(), images.length,
    );
    if (!content) return;
    const previous = retry ?? [...pendingRef.current.values()].find((item) =>
      item.sessionId === sessionId && item.content === content && item.images.length === images.length &&
      item.style === responseStyle && item.selectedMode === (options.mode ?? answerMode) &&
      item.skill === options.skill &&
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
      ...(options.excludeDocumentIds?.length ? { excludeDocumentIds: options.excludeDocumentIds } : {}),
      ...(options.skill ? { skill: options.skill } : {}),
      ...(options.skill && options.skillArgs ? { skillArgs: options.skillArgs } : {}),
      draftText: options.content === undefined ? draft : options.edited && !draft ? content : undefined,
      onCommitted: options.onCommitted,
    };
    pendingRef.current.set(turn.id, turn);
    unconsumedRef.current.delete(sessionId);

    const { documentIds, webSearch, selectedMode, style } = turn;
    const usedMode = effectiveChatMode(selectedMode, documentIds.length);
    const { user, assistant } = buildPendingTurn(sessionId, content, usedMode, images);
    user.client_turn_id = assistant.client_turn_id = turn.id;
    hooksRef.current?.setActiveWisdom(null);
    hooksRef.current?.setTopActions([]);
    if (options.edited && !draft) hooksRef.current?.setSessionDraft(sessionId, content);
    if (hooksRef.current) hooksRef.current.followRef.current = true;

    const controller = new AbortController();
    const started = performance.now();
    const startedAt = Date.now();
    const view: StreamView = { sessionId, user, assistant, activeStage: null, phase: "connecting", startedAt };
    const active: ActiveStreamEntry = { controller, view, frame: null, sessionTitle: current.title };
    activeRef.current.set(sessionId, active);
    publish(sessionId, view);

    if (!retry) {
      if (turn.draftText !== undefined) {
        const sentDraft = turn.draftText;
        hooksRef.current?.setSessionDraft(sessionId, (old) => (old === sentDraft ? "" : old));
        turn.draftText = undefined;
      }
      turn.onCommitted?.();
      turn.onCommitted = undefined;
    }

    const isVisible = () => hooksRef.current?.currentIdRef.current === sessionId;
    function updateStream(update: (currentView: StreamView) => StreamView) {
      if (controller.signal.aborted) return;
      active.view = update(active.view);
      if (active.frame === null) {
        active.frame = requestAnimationFrame(() => {
          active.frame = null;
          publish(sessionId, active.view);
        });
      }
    }

    function finalizeStream(currentView: StreamView, opts: { messageId?: string | null; userMessageId?: string | null; error?: string }) {
      const nextUser = { ...currentView.user, id: opts.userMessageId || currentView.user.id };
      const nextAssistant = {
        ...currentView.assistant,
        id: opts.messageId || currentView.assistant.id,
        trace_elapsed_ms: Math.round(performance.now() - started),
        ...(opts.error ? { stream_error: opts.error } : {}),
      };
      if (hooksRef.current) {
        hooksRef.current.setSessionMessages(sessionId, (old) => [
          ...old.filter((item) => item.client_turn_id !== turn.id && item.id !== nextUser.id && item.id !== nextAssistant.id),
          nextUser,
          nextAssistant,
        ]);
      } else {
        unconsumedRef.current.set(sessionId, { user: nextUser, assistant: nextAssistant, hasError: Boolean(opts.error) });
      }
      if (!opts.error) {
        acknowledge(turn);
        hooksRef.current?.setSessions((old) => old.map((session) => (
          session.id === sessionId ? { ...session, message_count: session.message_count + 2 } : session
        )));
      }
    }

    try {
      const result = await streamMessage(sessionId, {
        content,
        document_ids: documentIds,
        ...(turn.excludeDocumentIds?.length ? { exclude_document_ids: turn.excludeDocumentIds } : {}),
        web_search: webSearch,
        mode: selectedMode,
        response_style: style,
        client_turn_id: turn.id,
        ...(images.length > 0 ? { images } : {}),
        ...(turn.skill ? { skill: turn.skill } : {}),
        ...(turn.skill && turn.skillArgs ? { skill_args: turn.skillArgs } : {}),
      }, {
        onStage(event) {
          const stage = { ...event, at: performance.now() - started };
          updateStream((currentView) => ({
            ...currentView,
            activeStage: stage,
            assistant: { ...currentView.assistant, stages: appendStage(currentView.assistant.stages ?? [], stage) },
          }));
        },
        onDelta(text) {
          updateStream((currentView) => {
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
        onSnapshot(snap) {
          updateStream((currentView) => ({
            ...currentView,
            phase: "streaming",
            assistant: {
              ...currentView.assistant,
              content: snap.text,
              ...(snap.message_id ? { id: snap.message_id } : {}),
            },
          }));
        },
        onCitations(data) {
          updateStream((currentView) => ({
            ...currentView,
            assistant: {
              ...currentView.assistant,
              ...(data.citations ? { citations: data.citations } : {}),
              ...(data.web_citations ? { web_citations: data.web_citations } : {}),
            },
          }));
        },
        onMeta(meta) {
          hooksRef.current?.updateUsage(meta);
          const patch = metaToMessage(meta);
          updateStream((currentView) => ({ ...currentView, assistant: { ...currentView.assistant, ...patch } }));
        },
        onRetrievalSnapshot(snapshot) {
          updateStream((currentView) => ({
            ...currentView,
            assistant: { ...currentView.assistant, retrieval_snapshot: snapshot },
          }));
        },
        onWisdom(wisdom) {
          if (controller.signal.aborted || !isVisible()) return;
          hooksRef.current?.setActiveWisdom(wisdom);
          if (wisdom.diagnosis) hooksRef.current?.setActiveDiagnosis(wisdom.diagnosis);
        },
        onDrills(data) {
          const items = data.items as InChatDrill[];
          updateStream((currentView) => ({
            ...currentView,
            assistant: { ...currentView.assistant, agent_drills_json: items },
          }));
        },
        onActions(data) {
          const items = data.items as WorkspaceAction[];
          const navItems = items.filter((item) => item.kind !== "prompt" && item.kind !== "confirm_course_spec" && item.route);
          if (navItems.length > 0 && isVisible() && !controller.signal.aborted) hooksRef.current?.setTopActions(navItems);
          updateStream((currentView) => ({
            ...currentView,
            assistant: {
              ...currentView.assistant,
              agent_actions_json: { message_id: data.message_id || currentView.assistant.id, items },
            },
          }));
        },
        onConfirmationRequired(confirmation) {
          updateStream((currentView) => ({
            ...currentView,
            assistant: { ...currentView.assistant, confirmation_required: confirmation },
          }));
        },
        onTurnProgress({ turnId, seq }) {
          updateStream((currentView) => ({
            ...currentView,
            ...(turnId ? { turnId } : {}),
            lastSeq: seq,
          }));
        },
      }, controller.signal);

      const currentView = active.view;
      if (!currentView || controller.signal.aborted) return;
      if (result.done) {
        if (!result.content.trim()) throw new ApiError("回答生成失败：服务未返回内容，请重试。", 200);
        finalizeStream({
          ...currentView,
          assistant: { ...currentView.assistant, micro_lesson_proposal: result.micro_lesson_proposal },
        }, { messageId: result.message_id, userMessageId: result.user_message_id });
        const pendingAutoTitle = isPendingAutoTitle(current.title);
        if (result.session_title && (pendingAutoTitle || result.session_title !== current.title)) {
          const nextTitle = result.session_title;
          hooksRef.current?.setCurrent((old) => (old?.id === sessionId ? { ...old, title: nextTitle } : old));
          hooksRef.current?.setSessions((old) => old.map((s) => (s.id === sessionId ? { ...s, title: nextTitle } : s)));
          dispatchSessionsChanged();
        } else if (pendingAutoTitle) {
          void api.session(sessionId).then((fresh) => {
            hooksRef.current?.setCurrent((old) => (old?.id === fresh.id ? fresh : old));
            hooksRef.current?.setSessions((old) => old.map((s) => (s.id === fresh.id ? fresh : s)));
            dispatchSessionsChanged();
          }).catch(() => undefined);
        } else {
          dispatchSessionsChanged();
        }
      } else {
        throw new ApiError("流式连接中断，请重试本轮。", 200);
      }
    } catch (error) {
      if (controller.signal.aborted) return;
      let failure = error;
      if (error instanceof StreamUnsupportedError) {
        updateStream((currentView) => ({
          ...currentView,
          phase: "fallback",
          activeStage: { stage: "generate", detail: "当前环境不支持流式，正在生成回答…" },
        }));
        try {
          const result = await api.send(sessionId, content, documentIds, webSearch === "off" ? "off" : "fallback", selectedMode, undefined, controller.signal, style, images, turn.id, turn.skill, turn.skillArgs, turn.excludeDocumentIds);
          if (controller.signal.aborted) return;
          acknowledge(turn);
          const assistantMessage = normalizeFallbackAssistant(result, usedMode);
          const userMessage = normalizeMessage(result.user_message);
          if (hooksRef.current) {
            hooksRef.current.setSessionMessages(sessionId, (old) => [
              ...old.filter((item) => item.client_turn_id !== turn.id && item.id !== userMessage.id && item.id !== assistantMessage.id),
              userMessage,
              assistantMessage,
            ]);
          } else {
            unconsumedRef.current.set(sessionId, { user: userMessage, assistant: assistantMessage, hasError: false });
          }
          if (isVisible() && result.wisdom && typeof result.wisdom === "object") {
            const normalized = normalizeWisdomEvent(result.wisdom as unknown as Record<string, unknown>);
            hooksRef.current?.setActiveWisdom(normalized);
            if (normalized.diagnosis) hooksRef.current?.setActiveDiagnosis(normalized.diagnosis);
          }
          hooksRef.current?.setSessions((old) => old.map((session) => (
            session.id === sessionId ? { ...session, message_count: session.message_count + 2 } : session
          )));
          dispatchSessionsChanged();
          return;
        } catch (fallbackError) {
          if (controller.signal.aborted) return;
          failure = fallbackError;
        }
      }
      if (!pendingRef.current.has(turn.id)) return;
      const detail = failure instanceof Error ? failure.message : "回答生成失败，请稍后重试。";
      toast("发送未确认，已保留本轮内容，可点击「重试本轮」。");
      finalizeStream(active.view, { error: detail });
    } finally {
      if (activeRef.current.get(sessionId) === active) remove(sessionId);
      void hooksRef.current?.refreshUsage();
      if (!controller.signal.aborted && isVisible() && hooksRef.current?.followRef.current) {
        hooksRef.current.scrollToBottom();
      }
      if (!controller.signal.aborted && isVisible() && document.activeElement === document.body) {
        hooksRef.current?.textarea.current?.focus();
      }
    }
  }, [acknowledge, publish, remove, toast]);

  const retryTurn = useCallback((
    turnId: string,
    current: ChatSession | null,
    ctx: Omit<StartStreamRequest, "current" | "options" | "retry">,
  ) => {
    const turn = pendingRef.current.get(turnId);
    if (turn && current?.id === turn.sessionId) {
      void startStream({ ...ctx, current, retry: turn });
    }
  }, [startStream]);

  const value = useMemo<AgentStreamContextValue>(() => ({
    views,
    registerHooks,
    startStream,
    retryTurn,
    reconcileTurns,
    forgetTurns,
    cancelStream,
    consumeUnmountedTurn,
  }), [views, registerHooks, startStream, retryTurn, reconcileTurns, forgetTurns, cancelStream, consumeUnmountedTurn]);

  return <AgentStreamContext.Provider value={value}>{children}</AgentStreamContext.Provider>;
}

export function useAgentStream(): AgentStreamContextValue {
  const ctx = useContext(AgentStreamContext);
  if (!ctx) throw new Error("useAgentStream must be used within AgentStreamProvider");
  return ctx;
}
