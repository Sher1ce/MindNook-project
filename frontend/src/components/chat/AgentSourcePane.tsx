import { Link } from "react-router-dom";
import { ExternalLink, FileText, Quote } from "lucide-react";
import type { ChatMessage, Citation, Document } from "../../api/types";
import { WebSources } from "../WebSources";

export interface AgentSourceContentProps {
  sourceMessage?: ChatMessage;
  selectedCitation?: Citation;
  onImported: (doc: Document) => void;
  onSelectCitation?: (citation: Citation) => void;
  onQuoteCitation?: (citation: Citation) => void;
}

function buildCitationDocumentUrl(citation: Citation): string | null {
  if (!citation.document_id) return null;
  const locator = citation.locator ?? "";
  const pageMatch = locator.match(/第\s*(\d+)\s*页|(?:^|\b)(?:page|p\.?)\s*(\d+)/i);
  const chunkMatch = locator.match(/(?:chunk|片段|段落)\s*#?\s*(\d+)/i);
  const page = pageMatch?.[1] || pageMatch?.[2];
  const chunk = chunkMatch?.[1];
  const query = page ? `?page=${encodeURIComponent(page)}` : "";
  const hash = chunk ? `#chunk=${encodeURIComponent(chunk)}` : "";
  return `/library/document/${encodeURIComponent(citation.document_id)}${query}${hash}`;
}

/** 溯源原文内容区：嵌入统一右侧 Canvas 槽位的「溯源」Tab，不再独立抢占抽屉。 */
export function AgentSourceContent({
  sourceMessage,
  selectedCitation,
  onImported,
  onSelectCitation,
  onQuoteCitation,
}: AgentSourceContentProps) {
  if (!sourceMessage) {
    return (
      <div className="py-10 text-center text-xs text-muted">
        点击任意回答中的引用角标或网页来源，即可在此对照原文。
      </div>
    );
  }

  const citations = sourceMessage.citations ?? [];
  const docUrl = selectedCitation ? buildCitationDocumentUrl(selectedCitation) : null;

  if (!selectedCitation) {
    return <WebSources expanded citations={sourceMessage.web_citations} onImported={onImported} />;
  }

  return (
    <div className="prose-reading [overflow-wrap:anywhere]">
      <h3 className="font-medium text-text">{selectedCitation.document_title}</h3>
      {selectedCitation.locator && <p className="mt-1 text-[13px] text-muted">{selectedCitation.locator}</p>}

      <div className="mt-3 flex flex-wrap items-center gap-2">
        {docUrl && (
          <Link
            to={docUrl}
            className="editorial-press inline-flex min-h-8 items-center gap-1.5 rounded-control border border-line bg-surface px-2.5 py-1 text-xs font-medium text-text transition-colors hover:border-accent hover:text-accent"
          >
            <ExternalLink size={12} aria-hidden="true" />
            打开原资料
          </Link>
        )}
        {onQuoteCitation && (
          <button
            type="button"
            onClick={() => onQuoteCitation(selectedCitation)}
            className="editorial-press inline-flex min-h-8 items-center gap-1.5 rounded-control border border-line bg-ground px-2.5 py-1 text-xs font-medium text-text transition-colors hover:border-accent hover:text-accent"
          >
            <Quote size={12} className="text-accent" aria-hidden="true" />
            引用此段追问
          </button>
        )}
      </div>

      <blockquote className="mt-4 whitespace-pre-wrap border-l-2 border-accent/60 pl-3 text-sm leading-relaxed text-text">
        {selectedCitation.quote || "这条引用没有可显示的原文摘录。"}
      </blockquote>

      {citations.length > 1 && onSelectCitation && (
        <div className="mt-5 border-t border-rule pt-4">
          <p className="mb-2 text-xs font-medium text-muted">
            本条回答的全部引用（<span className="num">{citations.length}</span>）
          </p>
          <ul className="list-hairline">
            {citations.map((item) => {
              const active = item.index === selectedCitation.index;
              const itemUrl = buildCitationDocumentUrl(item);
              return (
                <li
                  key={item.index}
                  className={`list-hairline-row px-2 py-2.5 text-xs ${active ? "bg-active/60" : ""}`}
                >
                  <button
                    type="button"
                    onClick={() => onSelectCitation(item)}
                    className="flex w-full items-start gap-1.5 text-left"
                  >
                    <FileText size={13} className="mt-0.5 shrink-0 text-accent" aria-hidden="true" />
                    <span className="min-w-0 flex-1">
                      <span className="block truncate font-medium text-text">
                        [{item.index}] {item.document_title}
                      </span>
                      {item.locator && <span className="block truncate text-muted">{item.locator}</span>}
                    </span>
                  </button>
                  <div className="mt-1.5 flex flex-wrap items-center gap-3 pl-5">
                    {itemUrl && (
                      <Link to={itemUrl} className="inline-flex items-center gap-1 text-[11px] font-medium text-accent hover:underline">
                        <ExternalLink size={11} aria-hidden="true" />打开原资料
                      </Link>
                    )}
                    {onQuoteCitation && (
                      <button
                        type="button"
                        onClick={() => onQuoteCitation(item)}
                        className="inline-flex items-center gap-1 text-[11px] font-medium text-muted hover:text-text"
                      >
                        <Quote size={11} aria-hidden="true" />引用此段追问
                      </button>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
        </div>
      )}
    </div>
  );
}
