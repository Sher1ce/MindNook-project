import { useCallback, useEffect, useMemo, type Dispatch, type MutableRefObject, type RefObject, type SetStateAction } from "react";
import type {
  ChatMessage,
  ChatSession,
  ResearchMeta,
  ResearchMode,
  ResponseStyle,
  WisdomDiagnosisSummary,
  WisdomStreamEvent,
  WorkspaceAction,
} from "../../api/types";
import type { ChatWebMode } from "../../utils/research";
import type { useToast } from "../Toast";
import { useAgentStream, type SendStreamOptions } from "./AgentStreamContext";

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
  scrollToBottom, notifySessionsChanged, updateUsage, refreshUsage,
}: AgentChatStreamOptions) {
  const pool = useAgentStream();

  const hooks = useMemo(() => ({
    currentIdRef,
    followRef,
    textarea,
    setCurrent,
    setSessions,
    setSessionMessages,
    setSessionDraft,
    setActiveWisdom,
    setActiveDiagnosis,
    setTopActions,
    scrollToBottom,
    notifySessionsChanged,
    updateUsage,
    refreshUsage,
  }), [
    currentIdRef, followRef, textarea, setCurrent, setSessions, setSessionMessages,
    setSessionDraft, setActiveWisdom, setActiveDiagnosis, setTopActions,
    scrollToBottom, notifySessionsChanged, updateUsage, refreshUsage,
  ]);

  // 仅挂载/卸载视图订阅，切页时不中止活跃 SSE 流
  useEffect(() => pool.registerHooks(hooks), [pool, hooks]);

  const sessionId = current?.id ?? "";
  const stream = pool.views.get(sessionId) ?? null;
  const sending = pool.views.has(sessionId);

  const send = useCallback(async (options: SendStreamOptions = {}) => {
    if (!current || busy || messageLoading || messageError || pool.views.has(current.id)) return;
    await pool.startStream({
      current,
      scope,
      answerMode,
      webMode,
      responseStyle,
      draft,
      options,
    });
  }, [pool, current, busy, messageLoading, messageError, scope, answerMode, webMode, responseStyle, draft]);

  const retryTurn = useCallback((turnId: string) => {
    pool.retryTurn(turnId, current, { scope, answerMode, webMode, responseStyle, draft });
  }, [pool, current, scope, answerMode, webMode, responseStyle, draft]);

  return {
    sending,
    stream,
    activeSessionIds: [...pool.views.keys()],
    send,
    retryTurn,
    reconcileTurns: pool.reconcileTurns,
    forgetTurns: pool.forgetTurns,
    cancelStream: pool.cancelStream,
    consumeUnmountedTurn: pool.consumeUnmountedTurn,
  };
}
