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
  if (message.role === "user") {
    return (
      <div className="flex justify-end">
        <div className="max-w-[95%] rounded-panel bg-canvas px-4 py-3">
          <p className="mb-2 text-[13px] text-muted">你</p>
          <p className="whitespace-pre-wrap break-words text-sm">{message.content}</p>
        </div>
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
