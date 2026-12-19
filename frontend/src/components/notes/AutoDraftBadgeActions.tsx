import { useState, type MouseEvent } from "react";
import { Link } from "react-router-dom";
import { Check, MessageSquare, Sparkles, Trash2 } from "lucide-react";
import { api } from "../../api/client";
import type { Note } from "../../api/types";
import { notifyAutoDraftsChanged } from "../../utils/sessionAutoExtract";
import { useToast } from "../Toast";

interface AutoDraftBadgeActionsProps {
  note: Note;
  compact?: boolean;
  onConfirmed?: (saved: Note) => void;
  onDeleted?: (noteId: string) => void;
}

/**
 * 场景 5 · AI 自动提炼笔记草稿徽章、来源会话跳转与一键「转正」/「删除」操作。
 */
export function AutoDraftBadgeActions({
  note,
  compact = false,
  onConfirmed,
  onDeleted,
}: AutoDraftBadgeActionsProps) {
  const toast = useToast();
  const [busy, setBusy] = useState<"confirm" | "delete" | null>(null);

  const isAiDraft = note.origin === "ai_draft" && note.status === "draft";
  const hasSourceSession = Boolean(note.source_session_id);
  if (!isAiDraft && !hasSourceSession) return null;

  async function handleConfirm(event: MouseEvent) {
    event.preventDefault();
    event.stopPropagation();
    if (busy || note.status !== "draft") return;
    setBusy("confirm");
    try {
      const saved = await api.confirmNote(note.id);
      toast("已转正为正式笔记", "success");
      notifyAutoDraftsChanged();
      onConfirmed?.(saved);
    } catch (error) {
      toast(error);
    } finally {
      setBusy(null);
    }
  }

  async function handleDelete(event: MouseEvent) {
    event.preventDefault();
    event.stopPropagation();
    if (busy) return;
    setBusy("delete");
    try {
      await api.deleteNote(note.id);
      toast("草稿已删除", "success");
      notifyAutoDraftsChanged();
      onDeleted?.(note.id);
    } catch (error) {
      toast(error);
    } finally {
      setBusy(null);
    }
  }

  const sessionHref = note.source_session_id
    ? `/chat?session=${encodeURIComponent(note.source_session_id)}`
    : null;

  if (compact) {
    return (
      <div className="flex shrink-0 flex-wrap items-center gap-1.5" onClick={(event) => event.stopPropagation()}>
        {isAiDraft && (
          <span className="inline-flex items-center gap-1 rounded-full bg-accent-soft px-2 py-0.5 text-[11px] font-medium text-accent">
            <Sparkles size={10} aria-hidden="true" />
            AI 自动提炼草稿
          </span>
        )}
        {sessionHref && (
          <Link
            to={sessionHref}
            onClick={(event) => event.stopPropagation()}
            title={note.source_session_title || "查看来源会话"}
            className="inline-flex h-6 items-center gap-1 rounded-control border border-line bg-ground px-1.5 text-[11px] text-muted transition-colors hover:border-accent/40 hover:text-accent"
          >
            <MessageSquare size={10} aria-hidden="true" />
            <span className="max-w-[110px] truncate">{note.source_session_title || "来源会话"}</span>
          </Link>
        )}
        {isAiDraft && note.status === "draft" && (
          <button
            type="button"
            disabled={busy !== null}
            onClick={(event) => void handleConfirm(event)}
            className="inline-flex h-6 items-center gap-1 rounded-control bg-jade-soft px-2 text-[11px] font-medium text-jade transition-colors hover:bg-jade hover:text-jade-ink disabled:opacity-50"
          >
            <Check size={11} aria-hidden="true" />
            {busy === "confirm" ? "转正中…" : "转正"}
          </button>
        )}
        {isAiDraft && note.status === "draft" && (
          <button
            type="button"
            disabled={busy !== null}
            onClick={(event) => void handleDelete(event)}
            aria-label={`删除草稿 ${note.title}`}
            className="inline-flex h-6 items-center gap-0.5 rounded-control px-1.5 text-[11px] text-muted transition-colors hover:bg-cinnabar-soft hover:text-cinnabar disabled:opacity-50"
          >
            <Trash2 size={11} aria-hidden="true" />
            <span>{busy === "delete" ? "…" : "删除"}</span>
          </button>
        )}
      </div>
    );
  }

  return (
    <div className="flex flex-wrap items-center justify-between gap-2 rounded-row border border-dashed border-accent/35 bg-accent-soft/40 px-3.5 py-2.5 text-[13px]">
      <div className="flex min-w-0 flex-wrap items-center gap-2">
        {isAiDraft && (
          <span className="inline-flex items-center gap-1 rounded-full bg-accent-soft px-2.5 py-0.5 text-[12px] font-medium text-accent">
            <Sparkles size={12} aria-hidden="true" />
            AI 自动提炼草稿
          </span>
        )}
        {sessionHref && (
          <Link
            to={sessionHref}
            className="inline-flex items-center gap-1 text-[12px] text-muted underline-offset-2 hover:text-accent hover:underline"
          >
            <MessageSquare size={12} aria-hidden="true" />
            <span>来源会话：{note.source_session_title || "查看原对话"}</span>
          </Link>
        )}
      </div>

      {isAiDraft && note.status === "draft" && (
        <div className="flex shrink-0 items-center gap-2">
          <button
            type="button"
            disabled={busy !== null}
            onClick={(event) => void handleConfirm(event)}
            className="inline-flex h-7 items-center gap-1 rounded-control bg-jade px-2.5 text-[12px] font-medium text-jade-ink transition-opacity hover:opacity-90 disabled:opacity-50"
          >
            <Check size={12} aria-hidden="true" />
            {busy === "confirm" ? "转正中…" : "转正"}
          </button>
          <button
            type="button"
            disabled={busy !== null}
            onClick={(event) => void handleDelete(event)}
            className="inline-flex h-7 items-center gap-1 rounded-control border border-line bg-ground px-2.5 text-[12px] text-cinnabar transition-colors hover:bg-cinnabar-soft disabled:opacity-50"
          >
            <Trash2 size={12} aria-hidden="true" />
            {busy === "delete" ? "删除中…" : "删除"}
          </button>
        </div>
      )}
    </div>
  );
}
