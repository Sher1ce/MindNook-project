import { useEffect, useState } from "react";
import type { ChatMessage, Document, ResearchStage } from "../api/types";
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
  defaultSubjectId,
}: {
  message: ChatMessage;
  streaming?: boolean;
  activeStage?: ResearchStage | null;
  question?: string;
  actionsDisabled?: boolean;
  onImported: (document: Document) => void;
  onAskVariant?: (question: string, answer: string) => void;
  defaultSubjectId?: string;
}) {
  const [preview, setPreview] = useState<string | null>(null);
  if (message.role === "user") {
    return (
      <div className="flex justify-end">
        <div className="max-w-[95%] rounded-panel bg-canvas px-4 py-3">
          <p className="mb-2 text-[13px] text-muted">你</p>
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
          <p className="whitespace-pre-wrap break-words text-sm">{message.content}</p>
        </div>
        {preview && <ImageLightbox src={preview} onClose={() => setPreview(null)} />}
      </div>
    );
  }
  const status = webSearchStatus(message);
  const tutor = isTutorAnswer(message.content, message.mode_used);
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
        {!streaming && tutor && onAskVariant && (
          <TutorActions
            content={message.content}
            question={question}
            disabled={actionsDisabled}
            onImported={onImported}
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