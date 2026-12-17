import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowUpRight, FileText, LocateFixed, MessageSquareQuote } from "lucide-react";
import { api } from "../../api/client";
import type { ChatMessage, Citation, Document, DocumentContextChunk, DocumentContextOut } from "../../api/types";
import { PdfSourceViewer } from "../library/PdfSourceViewer";
import { WebSources } from "../WebSources";

export interface AgentSourceContentProps {
  sourceMessage?: ChatMessage;
  selectedCitation?: Citation;
  onImported: (doc: Document) => void;
  onSelectCitation?: (citation: Citation) => void;
  onQuoteCitation?: (citation: Citation) => void;
}

function parseCitationTarget(citation: Citation): { page?: number; chunk?: string } {
  const locator = citation.locator ?? "";
  const pageMatch = locator.match(/第\s*(\d+)\s*页|(?:^|\b)(?:page|p\.?)\s*(\d+)/i);
  const chunkMatch = locator.match(/(?:chunk|片段|段落)\s*#?\s*(\d+)/i);
  const parsedPage = citation.page ?? (pageMatch ? Number(pageMatch[1] || pageMatch[2]) : undefined);
  const page = typeof parsedPage === "number" && Number.isFinite(parsedPage) && parsedPage >= 1 ? Math.floor(parsedPage) : undefined;
  const chunk = citation.chunk_id || chunkMatch?.[1] || undefined;
  return { page, chunk };
}

function buildCitationDocumentUrl(citation: Citation): string | null {
  if (!citation.document_id) return null;
  const { page, chunk } = parseCitationTarget(citation);
  const params = new URLSearchParams();
  if (page) params.set("page", String(page));
  const quoteSnippet = (citation.quote ?? "").replace(/\s+/g, " ").trim().slice(0, 72);
  if (quoteSnippet) params.set("quote", quoteSnippet);
  const qs = params.toString();
  const query = qs ? `?${qs}` : "";
  const hash = chunk ? `#chunk=${encodeURIComponent(chunk)}` : "";
  return `/library/document/${encodeURIComponent(citation.document_id)}${query}${hash}`;
}

function renderChunkText(chunk: DocumentContextChunk) {
  const hl = chunk.highlight;
  if (!hl || hl.start < 0 || hl.end <= hl.start || hl.start >= chunk.text.length) {
    return chunk.text;
  }
  const safeEnd = Math.min(chunk.text.length, hl.end);
  return (
    <>
      {chunk.text.slice(0, hl.start)}
      <mark className="rounded-[3px] bg-accent-soft px-0.5 text-text ring-1 ring-accent/30">
        {chunk.text.slice(hl.start, safeEnd)}
      </mark>
      {chunk.text.slice(safeEnd)}
    </>
  );
}

/** 溯源原文内容区：嵌入统一右侧 Canvas 槽位的「溯源原文」Tab，支持净化文本与原版 PDF 坐标高亮切换。 */
export function AgentSourceContent({
  sourceMessage,
  selectedCitation,
  onImported,
  onSelectCitation,
  onQuoteCitation,
}: AgentSourceContentProps) {
  const [viewMode, setViewMode] = useState<"text" | "pdf">("text");
  const [context, setContext] = useState<DocumentContextOut | null>(null);
  const [contextLoading, setContextLoading] = useState(false);

  const target = useMemo(
    () => (selectedCitation ? parseCitationTarget(selectedCitation) : {}),
    [selectedCitation],
  );

  useEffect(() => {
    setViewMode("text");
    setContext(null);
    if (!selectedCitation?.document_id) return;
    if (!target.page && !target.chunk) return;
    let active = true;
    setContextLoading(true);
    void api
      .documentContext(selectedCitation.document_id, {
        page: target.page,
        chunk_id: target.chunk,
        quote: selectedCitation.quote || undefined,
      })
      .then((res) => {
        if (active) setContext(res);
      })
      .catch(() => {
        if (active) setContext(null);
      })
      .finally(() => {
        if (active) setContextLoading(false);
      });
    return () => {
      active = false;
    };
  }, [selectedCitation?.document_id, selectedCitation?.quote, target.page, target.chunk]);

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

  const hasPdf = Boolean(context?.has_pdf);
  const pdfPage = target.page ?? context?.bboxes?.[0]?.page ?? context?.chunks.find((c) => c.target && c.page)?.page ?? 1;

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

          {hasPdf && (
            <div role="tablist" aria-label="溯源视图切换" className="segmented-track shrink-0">
              <button
                type="button"
                role="tab"
                aria-selected={viewMode === "text"}
                onClick={() => setViewMode("text")}
                className="segmented-tab inline-flex h-7 items-center px-2.5 text-[11.5px] font-medium"
              >
                净化文本
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={viewMode === "pdf"}
                onClick={() => setViewMode("pdf")}
                className="segmented-tab inline-flex h-7 items-center px-2.5 text-[11.5px] font-medium"
              >
                原版 PDF
              </button>
            </div>
          )}
        </div>

        {viewMode === "pdf" && hasPdf ? (
          <div className="mt-3">
            <PdfSourceViewer
              documentId={selectedCitation.document_id}
              initialPage={pdfPage}
              pdfUrl={context?.pdf_url}
              bboxes={context?.bboxes ?? []}
              compact
              onFallbackToText={() => setViewMode("text")}
            />
          </div>
        ) : (
          <div className="mt-3 space-y-2.5">
            {context?.chunks?.length ? (
              <div className="space-y-2">
                {context.chunks.map((chunk) => (
                  <div
                    key={chunk.chunk_id}
                    className={
                      chunk.target
                        ? "rounded-r-[8px] border-l-2 border-accent bg-accent-soft/55 px-3 py-2 text-[12.5px] leading-relaxed text-text"
                        : "rounded-[8px] bg-surface/65 px-3 py-2 text-[12px] leading-relaxed text-muted"
                    }
                  >
                    {chunk.target && (
                      <div className="mb-1 flex items-center gap-1 text-[10.5px] font-medium text-accent">
                        <LocateFixed size={10} aria-hidden="true" />
                        <span>{chunk.locator || (chunk.page ? `第 ${chunk.page} 页` : "命中原文片段")}</span>
                      </div>
                    )}
                    <p className="whitespace-pre-wrap">{renderChunkText(chunk)}</p>
                  </div>
                ))}
              </div>
            ) : (
              <blockquote className="whitespace-pre-wrap border-l-2 border-accent pl-3 text-[13px] leading-relaxed text-text">
                {selectedCitation.quote || (contextLoading ? "正在定位原文片段…" : "这条引用没有可显示的原文摘录。")}
              </blockquote>
            )}
          </div>
        )}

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
