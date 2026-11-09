import { Link } from "react-router-dom";
import type { LearningEvent } from "../api/types";

function records(value: unknown): Record<string, unknown>[] {
  return Array.isArray(value) ? value.filter((item): item is Record<string, unknown> =>
    !!item && typeof item === "object" && !Array.isArray(item)) : [];
}

export function LearningNoteSources({ event }: { event: LearningEvent }) {
  if (event.kind !== "note") return null;
  const detail = event.detail ?? {};
  const citations = records(detail.citations);
  const web = records(detail.web_citations);
  const sessionId = typeof detail.session_id === "string" ? detail.session_id : "";
  const messageId = typeof detail.message_id === "string" ? detail.message_id : "";
  return <div className="mt-2 flex flex-wrap gap-x-4 gap-y-2 text-[13px] text-accent">
    {sessionId && <Link className="underline underline-offset-4" to={`/chat?session=${encodeURIComponent(sessionId)}&message=${encodeURIComponent(messageId)}`}>查看原对话</Link>}
    {citations.map((source, index) => typeof source.document_id === "string" && (
      <Link key={`doc-${index}`} className="max-w-full break-words underline underline-offset-4"
        to={`/library?document=${encodeURIComponent(source.document_id)}`}>
        {typeof source.document_title === "string" ? source.document_title : "来源资料"}
        {typeof source.locator === "string" && source.locator ? ` · ${source.locator}` : ""}
      </Link>
    ))}
    {web.map((source, index) => {
      if (typeof source.url !== "string") return null;
      let url: URL;
      try { url = new URL(source.url); } catch { return null; }
      if (!["http:", "https:"].includes(url.protocol)) return null;
      return <a key={`web-${index}`} className="max-w-full break-words underline underline-offset-4" href={url.href} target="_blank" rel="noopener noreferrer">
        {typeof source.title === "string" && source.title ? source.title : url.hostname}
      </a>;
    })}
  </div>;
}
