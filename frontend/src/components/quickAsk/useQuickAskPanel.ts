import { useCallback, useEffect, useRef, useState, type RefObject } from "react";
import { api, ApiError, streamMessage, StreamUnsupportedError } from "../../api/client";
import type { ChatContext, ChatMessage, ChatSession } from "../../api/types";
import { localId, normalizeMessage } from "../chat/agentChatHelpers";
import { useToast } from "../Toast";
import type { QuickAskState } from "./QuickAskContext";
import { errorText, type QuickAskStreamView } from "./QuickAskMessageBubble";

export function useQuickAskPanel({ open, context, outgoing, dialogRef }: {
  open: boolean;
  context: QuickAskState;
  outgoing: ChatContext | undefined;
  dialogRef: RefObject<HTMLDialogElement>;
}) {
  const toast = useToast();
  const abortRef = useRef<AbortController | null>(null);
  const streamRef = useRef<QuickAskStreamView | null>(null);
  const frameRef = useRef<number | null>(null);
  const initializingRef = useRef(false);
  const boundScopeRef = useRef<string>("");
  const quickSessionIdRef = useRef<string | null>(null);
  const followingRef = useRef(true);
  const [session, setSession] = useState<ChatSession | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [loadingSession, setLoadingSession] = useState(false);
  const [initError, setInitError] = useState("");
  const [draft, setDraft] = useState("");
  const [sending, setSending] = useState(false);
  const [streaming, setStreaming] = useState<QuickAskStreamView | null>(null);
  const [sendError, setSendError] = useState("");

  useEffect(() => () => {
    abortRef.current?.abort();
    if (frameRef.current !== null) cancelAnimationFrame(frameRef.current);
    dialogRef.current?.close();
  }, [dialogRef]);

  const cleanLabel = context.label?.trim() || "";
  const sessionTitle = cleanLabel
    ? `问 AI · ${cleanLabel.slice(0, 24)}`
    : "新对话";
  const scopeKey = cleanLabel ? sessionTitle : "__general__";

  const initialize = useCallback(async () => {
    if (initializingRef.current) return;
    initializingRef.current = true;
    boundScopeRef.current = scopeKey;
    setLoadingSession(true);
    setInitError("");
    try {
      const sessions = (await api.sessions()).filter((item) => item.title !== "快捷提问");
      const existing = cleanLabel
        ? sessions.find((item) => item.title === sessionTitle)
        : (quickSessionIdRef.current ? sessions.find((item) => item.id === quickSessionIdRef.current) : undefined)
          ?? sessions.find((item) => item.title === "新对话");
      const quickSession = existing ?? await api.createSession([], sessionTitle);
      quickSessionIdRef.current = quickSession.id;
      if (!existing) {
        window.dispatchEvent(new CustomEvent("ai-learner:sessions-changed", { detail: { source: "quick-ask" } }));
      }
      const history = await api.messages(quickSession.id);
      setMessages(history.filter(Boolean).map(normalizeMessage));
      setSession(quickSession);
    } catch (error) {
      const message = errorText(error, "快捷会话准备失败，请重试。");
      setInitError(message);
      toast(message);
    } finally {
      initializingRef.current = false;
      setLoadingSession(false);
    }
  }, [cleanLabel, scopeKey, sessionTitle, toast]);

  useEffect(() => {
    if (!open || loadingSession || initError) return;
    if (!session || boundScopeRef.current !== scopeKey) {
      abortRef.current?.abort();
      abortRef.current = null;
      streamRef.current = null;
      setStreaming(null);
      setSendError("");
      void initialize();
    }
  }, [open, session, loadingSession, initError, scopeKey, initialize]);


  function retryInitialize() {
    setInitError("");
    void initialize();
  }

  const updateStream = useCallback((update: (view: QuickAskStreamView) => QuickAskStreamView) => {
    const active = streamRef.current;
    if (!active) return;
    streamRef.current = update(active);
    if (frameRef.current !== null) return;
    frameRef.current = requestAnimationFrame(() => {
      frameRef.current = null;
      setStreaming(streamRef.current);
    });
  }, []);

  const finishStream = useCallback((note?: string) => {
    const active = streamRef.current;
    if (!active) return;
    const assistant: ChatMessage = note
      ? { ...active.assistant, stream_error: note }
      : active.assistant;
    setMessages((old) => [...old, active.user, assistant]);
    window.dispatchEvent(new CustomEvent("ai-learner:sessions-changed", { detail: { source: "quick-ask" } }));
    streamRef.current = null;
    setStreaming(null);
    if (frameRef.current !== null) {
      cancelAnimationFrame(frameRef.current);
      frameRef.current = null;
    }
  }, []);

  function failSend(text: string, error: unknown) {
    const message = errorText(error, "回答生成失败，请稍后重试。");
    toast(message);
    if (streamRef.current?.assistant.content.trim()) {
      finishStream("回答中断，已保留已生成内容。");
    } else {
      streamRef.current = null;
      setStreaming(null);
      setDraft((old) => (old.trim() ? old : text));
    }
    setSendError(message);
  }

  async function send() {
    const text = draft.trim();
    if (!text || !session || sending || abortRef.current) return;
    followingRef.current = true;
    const createdAt = new Date().toISOString();
    const user: ChatMessage = {
      id: localId("quick-user"),
      session_id: session.id,
      role: "user",
      content: text,
      citations: [],
      web_citations: [],
      created_at: createdAt,
    };
    const assistant: ChatMessage = {
      id: localId("quick-assistant"),
      session_id: session.id,
      role: "assistant",
      content: "",
      citations: [],
      web_citations: [],
      created_at: createdAt,
    };
    setDraft("");
    setSendError("");
    setSending(true);
    const controller = new AbortController();
    abortRef.current = controller;
    const view: QuickAskStreamView = { user, assistant, activeStage: null, phase: "connecting" };
    streamRef.current = view;
    setStreaming(view);
    try {
      const result = await streamMessage(session.id, {
        content: text,
        document_ids: outgoing ? context.document_ids ?? [] : [],
        web_search: "auto",
        mode: "auto",
        ...(outgoing ? { context: outgoing } : {}),
      }, {
        onStage(stage) {
          updateStream((current) => ({
            ...current,
            activeStage: stage,
          }));
        },
        onDelta(chunk) {
          updateStream((current) => ({
            ...current,
            phase: "streaming",
            activeStage: { stage: "generate", detail: "正在整理答案…" },
            assistant: { ...current.assistant, content: current.assistant.content + chunk },
          }));
        },
        onCitations(data) {
          updateStream((current) => ({
            ...current,
            assistant: {
              ...current.assistant,
              ...(data.citations ? { citations: data.citations } : {}),
              ...(data.web_citations ? { web_citations: data.web_citations } : {}),
            },
          }));
        },
        onError(detail) {
          setSendError(detail);
        },
      }, controller.signal);

      const active = streamRef.current;
      if (!active || controller.signal.aborted) return;
      const content = active.assistant.content.trim() ? active.assistant.content : result.content;
      if (!content.trim()) throw new ApiError("回答生成失败：服务未返回内容，请重试。", 200);
      if (!active.assistant.content.trim()) {
        streamRef.current = { ...active, assistant: { ...active.assistant, content } };
      }
      if (!result.done) {
        finishStream("流式连接中断，已保留已生成内容。");
        setSendError("流式连接中断，回答可能不完整。");
        toast("流式连接中断，已保留已生成内容，请重试。");
        return;
      }
      if (result.message_id && streamRef.current) {
        streamRef.current = {
          ...streamRef.current,
          user: { ...streamRef.current.user, id: result.user_message_id || streamRef.current.user.id },
          assistant: { ...streamRef.current.assistant, id: result.message_id },
        };
      }
      if (result.session_title) {
        setSession((old) => (old ? { ...old, title: result.session_title! } : old));
      }
      finishStream();
    } catch (error) {
      if (controller.signal.aborted) {
        const active = streamRef.current;
        if (active?.assistant.content.trim()) {
          finishStream("已停止生成。");
        } else {
          streamRef.current = null;
          setStreaming(null);
          setDraft((old) => (old.trim() ? old : text));
        }
        setSendError("已停止生成。");
        return;
      }
      if (error instanceof StreamUnsupportedError) {
        updateStream((current) => ({
          ...current,
          phase: "fallback",
          assistant: { ...current.assistant },
        }));
        try {
          const result = await api.send(session.id, text, [], "fallback", "auto", outgoing, controller.signal);
          const active = streamRef.current;
          if (!active || controller.signal.aborted) return;
          const answer = normalizeMessage(result.assistant_message);
          if (!answer.content.trim()) throw new ApiError("回答生成失败：服务未返回内容，请重试。", 200);
          streamRef.current = {
            ...active,
            user: normalizeMessage(result.user_message),
            assistant: answer,
          };
          finishStream();
          return;
        } catch (fallbackError) {
          if (controller.signal.aborted) {
            const active = streamRef.current;
            if (active?.assistant.content.trim()) finishStream("已停止生成。");
            else {
              streamRef.current = null;
              setStreaming(null);
              setDraft((old) => (old.trim() ? old : text));
            }
            setSendError("已停止生成。");
            return;
          }
          failSend(text, fallbackError);
          return;
        }
      }
      failSend(text, error);
    } finally {
      if (abortRef.current === controller) abortRef.current = null;
      setSending(false);
    }
  }

  function stop() {
    abortRef.current?.abort();
  }

  return {
    session, messages, loadingSession, initError, draft, setDraft, sending, streaming, sendError,
    followingRef, retryInitialize, send, stop,
  };
}
