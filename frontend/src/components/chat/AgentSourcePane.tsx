import { Link } from "react-router-dom";
import { ArrowUpRight, FileText, MessageSquareQuote } from "lucide-react";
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
  const params = new URLSearchParams();
  if (page) params.set("page", page);
  const quoteSnippet = (citation.quote ?? "").replace(/\s+/g, " ").trim().slice(0, 72);
  if (quoteSnippet) params.set("quote", quoteSnippet);
  const qs = params.toString();
  const query = qs ? `?${qs}` : "";
  const hash = chunk ? `#chunk=${encodeURIComponent(chunk)}` : "";
  return `/library/document/${encodeURIComponent(citation.document_id)}${query}${hash}`;
}

/** 溯源原文内容区：嵌入统一右侧 Canvas 槽位的「溯源原文」Tab。 */
export function AgentSourceContent({
  sourceMessage,
  selectedCitation,
  onImported,
  onSelectCitation,
  onQuoteCitation,
}: AgentSourceContentProps) {
  if (!sourceMessage) {
    return (
      <div className="rounded-[10px] border border-[var(--source-border)] bg-canvas px-4 py-8 text-center text-xs leading-relaxed text-muted">
        点击任意回答中的引用角标 <span className="num rounded-[4px] bg-[var(--sidebar-active)] px-1 py-0.5 font-bold text-[var(--sidebar-active-text)]">[1]</span> 或网页来源，即可在此对照原文摘录。
      </div>
    );
  }

  const citations = sourceMessage.citations ?? [];
  const docUrl = selectedCitation ? buildCitationDocumentUrl(selectedCitation) : null;

  if (!selectedCitation) {
    return <WebSources expanded citations={sourceMessage.web_citations} onImported={onImported} />;
  }

  return (
    <div className="space-y-3 [overflow-wrap:anywhere]">
      <article className="rounded-[10px] border border-[var(--source-border)] bg-canvas p-3.5 shadow-card">
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-1.5">
              <span className="num inline-flex shrink-0 items-center justify-center rounded-[4px] bg-[var(--sidebar-active)] px-1.5 py-0.5 text-[11px] font-bold leading-none text-[var(--sidebar-active-text)]">
                [{selectedCitation.index}]
              </span>
              <h3 className="truncate font-sans text-[13px] font-semibold text-text" title={selectedCitation.document_title}>
                {selectedCitation.document_title}
              </h3>
            </div>
            {selectedCitation.locator && (
              <p className="mt-1 text-[11px] text-muted">{selectedCitation.locator}</p>
            )}
          </div>
        </div>

        <blockquote className="mt-3 whitespace-pre-wrap border-l-2 border-accent pl-3 text-[13px] leading-relaxed text-text">
          {selectedCitation.quote || "这条引用没有可显示的原文摘录。"}
        </blockquote>

        <div className="mt-3 flex flex-wrap items-center gap-3 border-t border-rule pt-2.5 text-[12px]">
          {docUrl && (
            <Link
              to={docUrl}
              className="editorial-press inline-flex items-center gap-1 font-medium text-accent transition-opacity hover:opacity-80"
            >
              <ArrowUpRight size={13} aria-hidden="true" />
              打开原资料
            </Link>
          )}
          {onQuoteCitation && (
            <button
              type="button"
              onClick={() => onQuoteCitation(selectedCitation)}
              className="editorial-press inline-flex items-center gap-1 font-medium text-muted transition-colors hover:text-text"
            >
              <MessageSquareQuote size={13} aria-hidden="true" />
              引用追问
            </button>
          )}
        </div>
      </article>

      {citations.length > 1 && onSelectCitation && (
        <div className="space-y-2 pt-1">
          <p className="px-0.5 text-[11px] font-medium text-muted">
            本条回答的全部引用（<span className="num">{citations.length}</span>）
          </p>
          <ul className="space-y-2">
            {citations.map((item) => {
              const active = item.index === selectedCitation.index;
              const itemUrl = buildCitationDocumentUrl(item);
              return (
                <li
                  key={item.index}
                  className={`rounded-[10px] border p-3 text-xs transition-colors ${
                    active
                      ? "border-accent/45 bg-canvas shadow-card"
                      : "border-[var(--source-border)] bg-canvas/75 hover:bg-canvas"
                  }`}
                >
                  <button
                    type="button"
                    onClick={() => onSelectCitation(item)}
                    className="flex w-full items-start gap-2 text-left"
                  >
                    <FileText size={13} className="mt-0.5 shrink-0 text-accent" aria-hidden="true" />
                    <span className="min-w-0 flex-1">
                      <span className="block truncate font-medium text-text">
                        [{item.index}] {item.document_title}
                      </span>
                      {item.locator && <span className="mt-0.5 block truncate text-[11px] text-muted">{item.locator}</span>}
                    </span>
                  </button>
                  <div className="mt-2 flex flex-wrap items-center gap-3 pl-5 text-[11px]">
                    {itemUrl && (
                      <Link to={itemUrl} className="inline-flex items-center gap-0.5 font-medium text-accent hover:underline">
                        <ArrowUpRight size={11} aria-hidden="true" />打开原资料
                      </Link>
                    )}
                    {onQuoteCitation && (
                      <button
                        type="button"
                        onClick={() => onQuoteCitation(item)}
                        className="inline-flex items-center gap-1 font-medium text-muted hover:text-text"
                      >
                        <MessageSquareQuote size={11} aria-hidden="true" />引用追问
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
