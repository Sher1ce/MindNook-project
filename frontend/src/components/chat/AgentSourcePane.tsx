import type { RefObject } from "react";
import { Link } from "react-router-dom";
import { motion, useReducedMotion } from "motion/react";
import { ExternalLink, FileText, Quote, X } from "lucide-react";
import type { ChatMessage, Citation, Document } from "../../api/types";
import { WebSources } from "../WebSources";
import { uiSpring } from "./motion";

interface AgentSourcePaneProps {
  sourceMessage: ChatMessage;
  selectedCitation?: Citation;
  closeRef: RefObject<HTMLButtonElement>;
  onClose: () => void;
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

export function AgentSourcePane({
  sourceMessage,
  selectedCitation,
  closeRef,
  onClose,
  onImported,
  onSelectCitation,
  onQuoteCitation,
}: AgentSourcePaneProps) {
  const reduceMotion = useReducedMotion();
  const citations = sourceMessage.citations ?? [];
  const docUrl = selectedCitation ? buildCitationDocumentUrl(selectedCitation) : null;

  return (
    <motion.aside
      key="sources"
      aria-label="回答来源"
      className="agent-source-pane flex min-w-0 flex-col bg-ground !animate-none max-xl:absolute max-xl:inset-y-0 max-xl:right-0 max-xl:z-30 max-xl:max-w-full max-xl:shadow-float"
      initial={{ opacity: 0, x: reduceMotion ? 0 : 12 }}
      animate={{ opacity: 1, x: 0 }}
      exit={{ opacity: 0, x: reduceMotion ? 0 : 12, pointerEvents: "none" }}
      transition={uiSpring}
      onKeyDown={(event) => {
        if (event.key === "Escape") onClose();
      }}
    >
      <header className="flex items-center justify-between gap-2 px-4 py-3">
        <h2 className="font-display text-xl text-text">{selectedCitation ? "原文溯源" : "网页来源"}</h2>
        <button
          ref={closeRef}
          type="button"
          aria-label="关闭来源分屏"
          onClick={onClose}
          className="editorial-press flex h-10 w-10 items-center justify-center rounded-control text-muted hover:bg-surface"
        >
          <X size={18} aria-hidden="true" />
        </button>
      </header>
      <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 pb-5 [overflow-wrap:anywhere]">
        {selectedCitation ? (
          <>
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
              <div className="mt-5 border-t border-line pt-4">
                <p className="mb-2 text-xs font-medium text-muted">本条回答的全部引用（{citations.length}）</p>
                <ul className="space-y-2">
                  {citations.map((item) => {
                    const active = item.index === selectedCitation.index;
                    const itemUrl = buildCitationDocumentUrl(item);
                    return (
                      <li
                        key={item.index}
                        className={`rounded-control border p-2.5 text-xs transition-colors ${
                          active ? "border-accent bg-active/50" : "border-line bg-surface/40 hover:border-control"
                        }`}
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
                        <div className="mt-2 flex flex-wrap items-center gap-2 pl-5">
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
          </>
        ) : (
          <WebSources expanded citations={sourceMessage.web_citations} onImported={onImported} />
        )}
      </div>
    </motion.aside>
  );
}
