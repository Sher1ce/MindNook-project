import { Sparkles } from "lucide-react";
import type { ChatMessage, ResearchStage } from "../../api/types";
import { MarkdownAnswer } from "../MarkdownAnswer";
import { stageText } from "../ResearchTrace";
import { Spinner } from "../Spinner";

export interface QuickAskStreamView {
  user: ChatMessage;
  assistant: ChatMessage;
  activeStage: ResearchStage | null;
  phase: "connecting" | "streaming" | "fallback";
}

export function reducedMotion(): boolean {
  return typeof window !== "undefined"
    && typeof window.matchMedia === "function"
    && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

export function errorText(error: unknown, fallback: string): string {
  const detail = error instanceof Error ? error.message : typeof error === "string" ? error : "";
  return /[\u3400-\u9fff]/.test(detail) ? detail : fallback;
}

export function MessageBubble({
  message,
  streaming = false,
  activeStage = null,
}: {
  message: ChatMessage;
  streaming?: boolean;
  activeStage?: ResearchStage | null;
}) {
  if (message.role === "user") {
    return (
      <div className="editorial-enter flex min-w-0 justify-end">
        <p className="min-w-0 max-w-[88%] whitespace-pre-wrap rounded-panel border border-line bg-[color:color-mix(in_srgb,var(--surface)_90%,transparent)] px-3.5 py-2.5 text-sm leading-relaxed text-text [overflow-wrap:anywhere]">
          {message.content}
        </p>
      </div>
    );
  }
  return (
    <div className="editorial-enter w-full min-w-0 max-w-[68ch] [overflow-wrap:anywhere] [&_.markdown]:leading-[1.65]">
      <p className="mb-2 flex items-center gap-1.5 font-display text-lg leading-tight tracking-tight text-text">
        <Sparkles size={13} aria-hidden="true" className="text-accent" />
        AI
      </p>
      <MarkdownAnswer content={message.content || (streaming ? "…" : "")} citations={message.citations ?? []} />
      {streaming && (
        <p role="status" className="tabular-nums mt-1 inline-flex max-w-full items-center gap-2 rounded-control border border-line bg-[color:color-mix(in_srgb,var(--surface)_80%,transparent)] px-3 py-2 text-[13px] text-muted">
          <Spinner />
          {activeStage ? stageText(activeStage) : message.content ? "正在回答…" : "正在思考…"}
        </p>
      )}
      {message.stream_error && <p className="mt-1 text-[13px] text-warning">{message.stream_error}</p>}
    </div>
  );
}
