import { useEffect, useState } from "react";
import { Pencil, RotateCcw, Sparkles } from "lucide-react";
import type { ChatMessage, Document, ResearchStage } from "../api/types";
import { Button } from "./Button";
import { IngestSuggestions } from "./IngestSuggestions";
import { MarkdownAnswer } from "./MarkdownAnswer";
import { ResearchTrace, stageText } from "./ResearchTrace";
import { Spinner } from "./Spinner";
import { TutorActions, isTutorAnswer } from "./TutorActions";
import { WebSources, webSearchStatus } from "./WebSources";
import { ChatSaveActions } from "./ChatSaveActions";
import { InChatDrillCard } from "./chat/InChatDrillCard";

export function ChatMessageItem({
  message,
  streaming = false,
  activeStage = null,
  question,
  actionsDisabled = false,
  onImported,
  onAskVariant,
  onSendPrompt,
  onRecallMessage,
  onEditMessage,
  defaultSubjectId,
}: {
  message: ChatMessage;
  streaming?: boolean;
  activeStage?: ResearchStage | null;
  question?: string;
  actionsDisabled?: boolean;
  onImported: (document: Document) => void;
  onAskVariant?: (question: string, answer: string) => void;
  onSendPrompt?: (prompt: string) => void;
  onRecallMessage?: (message: ChatMessage) => void;
  onEditMessage?: (message: ChatMessage, nextContent: string) => void;
  defaultSubjectId?: string;
}) {
  const [preview, setPreview] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const [editDraft, setEditDraft] = useState(message.content);
  const isTempUser = message.id.startsWith("user-") || message.id.startsWith("quick-user-");

  if (message.role === "user") {
    return (
      <div className="group/user-msg flex justify-end">
        <div className={`rounded-panel bg-canvas px-4 py-3 ${editing ? "w-full max-w-[95%]" : "max-w-[95%]"}`}>
          <div className="mb-1.5 flex items-center justify-between gap-4">
            <p className="text-[13px] text-muted">你</p>
            {!editing && !streaming && !isTempUser && !actionsDisabled && (onEditMessage || onRecallMessage) && (
              <div className="flex items-center gap-1 opacity-0 transition-opacity duration-150 group-hover/user-msg:opacity-100 focus-within:opacity-100">
                {onEditMessage && (
                  <button
                    type="button"
                    aria-label="编辑并重发"
                    title="编辑并重发"
                    onClick={() => {
                      setEditDraft(message.content);
                      setEditing(true);
                    }}
                    className="inline-flex h-6 items-center gap-1 rounded px-1.5 text-[11px] text-muted transition-colors hover:bg-ground hover:text-text"
                  >
                    <Pencil size={11} aria-hidden="true" />
                    <span>编辑</span>
                  </button>
                )}
                {onRecallMessage && (
                  <button
                    type="button"
                    aria-label="撤回消息"
                    title="撤回消息并退回输入框"
                    onClick={() => onRecallMessage(message)}
                    className="inline-flex h-6 items-center gap-1 rounded px-1.5 text-[11px] text-muted transition-colors hover:bg-ground hover:text-negative"
                  >
                    <RotateCcw size={11} aria-hidden="true" />
                    <span>撤回</span>
                  </button>
                )}
              </div>
            )}
          </div>
          {message.images && message.images.length > 0 && (
            <div className="mb-2 flex flex-wrap justify-end gap-2">
              {message.images.map((src, i) => (
                <img
                  key={i}
                  src={src}
                  alt={`附图 ${i + 1}`}
                  className="h-20 w-20 cursor-zoom-in rounded-lg border border-line object-cover"
                  onClick={() => setPreview(src)}
                />
              ))}
            </div>
          )}
          {editing ? (
            <div className="space-y-2">
              <textarea
                aria-label="编辑消息内容"
                rows={3}
                value={editDraft}
                autoFocus
                onChange={(e) => setEditDraft(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && editDraft.trim()) {
                    e.preventDefault();
                    setEditing(false);
                    onEditMessage?.(message, editDraft.trim());
                  } else if (e.key === "Escape") {
                    setEditing(false);
                  }
                }}
                className="w-full resize-y rounded-control border border-accent bg-ground px-3 py-2 text-sm text-text focus:outline-none"
              />
              <div className="flex justify-end gap-1.5">
                <Button variant="ghost" className="!h-7 !min-h-7 !px-2.5 text-xs" onClick={() => setEditing(false)}>
                  取消
                </Button>
                <Button
                  className="!h-7 !min-h-7 !px-3 text-xs"
                  disabled={!editDraft.trim()}
                  onClick={() => {
                    const next = editDraft.trim();
                    if (!next) return;
                    setEditing(false);
                    onEditMessage?.(message, next);
                  }}
                >
                  保存并重发
                </Button>
              </div>
            </div>
          ) : (
            <p className="whitespace-pre-wrap break-words text-sm">{message.content}</p>
          )}
        </div>
        {preview && <ImageLightbox src={preview} onClose={() => setPreview(null)} />}
      </div>
    );
  }
  const status = webSearchStatus(message);
  const tutor = isTutorAnswer(message.content, message.mode_used);
  const promptSuggestions = (message.agent_actions_json?.items ?? []).filter((item) => item.kind === "prompt");
  return (
    <div className="chat-message flex justify-start" id={`chat-message-${message.id}`}>
      <div className="w-full bg-white py-3">
        <p className="mb-2 text-[13px] text-muted">AI-learner</p>
        {!streaming && <ResearchTrace stages={message.stages} meta={message} />}
        {streaming && !message.content ? (
          <p role="status" className="flex items-center gap-2 text-sm text-muted">
            <Spinner />
            <span className="min-w-0 break-words">{activeStage ? stageText(activeStage) : "正在准备回答…"}</span>
          </p>
        ) : message.content ? (
          <MarkdownAnswer content={message.content} citations={message.citations} variant={tutor ? "tutor" : "default"} />
        ) : null}
        {!streaming && (message.agent_drills_json ?? []).map((drill) => (
          <InChatDrillCard key={drill.drill_id} drill={drill} />
        ))}
        {!streaming && promptSuggestions.length > 0 && onSendPrompt && (
          <div className="mt-3 flex flex-wrap gap-2" aria-label="Agent 主动建议">
            {promptSuggestions.map((item) => (
              <button
                key={`${item.label}:${item.prompt ?? ""}`}
                type="button"
                disabled={actionsDisabled}
                onClick={() => onSendPrompt(item.prompt || item.label)}
                className="inline-flex max-w-full items-center gap-1.5 rounded-full border border-accent/35 bg-surface px-3 py-1.5 text-left text-xs font-medium text-text transition-colors hover:border-accent hover:bg-accent/10 hover:text-accent disabled:opacity-50"
              >
                <Sparkles size={13} className="shrink-0 text-accent" aria-hidden="true" />
                <span className="truncate">{item.label}</span>
              </button>
            ))}
          </div>
        )}
        {!streaming && tutor && onAskVariant && (
          <TutorActions
            content={message.content}
            question={question}
            disabled={actionsDisabled}
            onAskVariant={onAskVariant}
          />
        )}
        {message.stream_error && (
          <p role="alert" className="mt-3 rounded-row bg-canvas px-3 py-2 text-[13px] text-negative">
            回答中断：{message.stream_error}（已保留上面的内容）
          </p>
        )}
        <WebSources citations={message.web_citations} onImported={onImported} />
        {status && <p role="status" className="mt-3 text-[13px] text-muted">{status}</p>}
        <IngestSuggestions suggestions={message.suggest_ingest} onImported={onImported} />
        {!streaming && !message.stream_error && message.content.trim() && (
          <ChatSaveActions message={message} defaultSubjectId={defaultSubjectId} disabled={actionsDisabled} />
        )}
      </div>
    </div>
  );
}


function ImageLightbox({ src, onClose }: { src: string; onClose: () => void }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div role="dialog" aria-modal="true" aria-label="图片预览" className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4" onClick={onClose}>
      <button type="button" aria-label="关闭预览" className="absolute right-4 top-4 rounded-full bg-white/90 px-3 py-1 text-sm" onClick={onClose}>关闭</button>
      <img src={src} alt="大图预览" className="max-h-full max-w-full rounded-lg object-contain" onClick={(e) => e.stopPropagation()} />
    </div>
  );
}