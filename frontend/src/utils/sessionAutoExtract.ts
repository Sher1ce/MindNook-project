import { api } from "../api/client";
import type { ChatMessage } from "../api/types";

export const AUTO_DRAFTS_CHANGED_EVENT = "mindnook:auto-drafts-changed";

const extractedSignatureBySession = new Map<string, number>();

export function notifyAutoDraftsChanged(count?: number | null): void {
  if (typeof window === "undefined") return;
  window.dispatchEvent(
    new CustomEvent(AUTO_DRAFTS_CHANGED_EVENT, {
      detail: typeof count === "number" ? { count } : undefined,
    }),
  );
}

/**
 * 场景 5 · 对话切走/结束时轻触发 `POST /api/chat/sessions/{id}/archive-note`。
 * 静默执行、按消息数去重、失败不弹红框，避免打断用户切换或关闭会话。
 */
export function triggerSessionAutoExtract(
  sessionId: string | null | undefined,
  messages: ChatMessage[] | undefined,
  reason: "session_switch" | "session_end" = "session_switch",
): void {
  if (!sessionId || !messages || messages.length < 2) return;
  const hasUser = messages.some((item) => item.role === "user" && item.content.trim().length > 0);
  const hasAssistant = messages.some((item) => item.role === "assistant" && item.content.trim().length > 0);
  if (!hasUser || !hasAssistant) return;

  const lastCount = extractedSignatureBySession.get(sessionId);
  if (lastCount === messages.length) return;
  extractedSignatureBySession.set(sessionId, messages.length);

  void api.archiveSessionNote(sessionId, { reason })
    .then((result) => {
      if (result.skip_reason === "generation_failed") extractedSignatureBySession.delete(sessionId);
      if (result.note_id || result.created || typeof result.pending_auto_draft_count === "number") {
        notifyAutoDraftsChanged(result.pending_auto_draft_count);
      }
    })
    .catch(() => {
      extractedSignatureBySession.delete(sessionId);
    });
}
