import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ChevronDown, ChevronRight, FileWarning, LocateFixed } from "lucide-react";
import {
  DEFAULT_VISIBLE_BLOCKS, highlightUnknown, initialTab, splitBlocks, UNKNOWN_MARK, visibleBlocks,
} from "../../utils/documentHealth";
import { MarkdownAnswer } from "../MarkdownAnswer";
import { Button } from "../Button";
import { Skeleton } from "../Skeleton";
import type { DocumentBBox } from "../../api/types";
import { PdfSourceViewer } from "./PdfSourceViewer";

export interface DocumentHighlightTarget {
  page?: string | null;
  chunk?: string | null;
  quote?: string | null;
}

function normalizeForMatch(value: string): string {
  return value.toLowerCase().replace(/[\s\p{P}\p{S}]+/gu, "");
}

function findMatchedBlockIndex(blocks: string[], target?: DocumentHighlightTarget | null): number | null {
  if (!target || blocks.length === 0) return null;

  const rawQuote = (target.quote ?? "").trim();
  if (rawQuote) {
    const normQuote = normalizeForMatch(rawQuote);
    if (normQuote.length >= 6) {
      const needles = [normQuote.slice(0, 36), normQuote.slice(0, 18), normQuote.slice(-18)].filter((n) => n.length >= 6);
      for (const needle of needles) {
        const idx = blocks.findIndex((block) => normalizeForMatch(block).includes(needle));
        if (idx >= 0) return idx;
      }
      // 退化到关键词重叠度匹配
      const tokens = rawQuote.split(/[\s,，。；;：:、()（）]+/).map((t) => t.trim().toLowerCase()).filter((t) => t.length >= 2);
      if (tokens.length > 0) {
        let bestIdx = -1;
        let bestScore = 0;
        blocks.forEach((block, idx) => {
          const lower = block.toLowerCase();
          const hits = tokens.filter((t) => lower.includes(t)).length;
          const score = hits / tokens.length;
          if (score > bestScore) {
            bestScore = score;
            bestIdx = idx;
          }
        });
        if (bestIdx >= 0 && bestScore >= 0.45) return bestIdx;
      }
    }
  }

  const pageNum = target.page ? Number.parseInt(target.page, 10) : Number.NaN;
  if (Number.isFinite(pageNum) && pageNum > 0) {
    const pageRegex = new RegExp(`(?:第\\s*${pageNum}\\s*页|\\b(?:page|p\\.?)\\s*${pageNum}\\b|---\\s*${pageNum}\\s*---)`, "i");
    const pageIdx = blocks.findIndex((block) => pageRegex.test(block));
    if (pageIdx >= 0) return pageIdx;
  }

  const chunkNum = target.chunk ? Number.parseInt(target.chunk, 10) : Number.NaN;
  if (Number.isFinite(chunkNum) && chunkNum >= 0) {
    const zeroBased = chunkNum > 0 ? chunkNum - 1 : 0;
    return Math.min(blocks.length - 1, Math.max(0, zeroBased));
  }

  if (Number.isFinite(pageNum) && pageNum > 0) {
    return Math.min(blocks.length - 1, Math.max(0, pageNum - 1));
  }

  return null;
}

/** 原文只读展示：保留换行，⟦?⟧ 用警告色标出来（不渲染 Markdown，避免"原文"被二次加工）。 */
function RawBlocks({
  blocks,
  matchedIndex,
  matchedRef,
}: {
  blocks: string[];
  matchedIndex: number | null;
  matchedRef: React.RefObject<HTMLDivElement>;
}) {
  return (
    <div className="space-y-3">
      {blocks.map((block, index) => {
        const isMatched = matchedIndex === index;
        return (
          <div
            key={index}
            ref={isMatched ? matchedRef : undefined}
            id={`doc-block-${index + 1}`}
            className={
              isMatched
                ? "rounded-r-row border-l-2 border-accent bg-accent-soft/85 px-3.5 py-2.5 ring-1 ring-accent/25 transition-colors"
                : ""
            }
          >
            {isMatched && (
              <div className="mb-1 flex items-center gap-1 text-[11px] font-medium text-accent">
                <LocateFixed size={11} aria-hidden="true" />
                <span>引用定位命中 · 第 {index + 1} 段</span>
              </div>
            )}
            <p className="whitespace-pre-wrap break-words text-[13px] leading-7 text-text">
              {highlightUnknown(block).map((part, partIndex) => part.unknown ? (
                <mark
                  key={partIndex}
                  title="未识别字形（原文此处无法辨认）"
                  className="rounded bg-surface px-0.5 text-warning underline decoration-wavy underline-offset-2"
                >
                  {part.text}
                </mark>
              ) : (
                <span key={partIndex}>{part.text}</span>
              ))}
            </p>
          </div>
        );
      })}
    </div>
  );
}

/**
 * L2 结构化内容：净化正文按段落渲染（Markdown + KaTeX），默认折叠后段；可切原文只读。
 * 支持从聊天引用跳转时自动展开、松烟黛青柔底高亮并一键重新定位。
 */
export function DocumentContent({
  documentId, text, cleanText, loading, truncated, error, onRetry, highlightTarget, relocateNonce = 0,
  hasPdf = false, pdfUrl, pdfBboxes, totalPages,
}: {
  documentId?: string;
  text: string;
  cleanText: string | null;
  loading: boolean;
  truncated: boolean;
  error?: string;
  onRetry?: () => void;
  highlightTarget?: DocumentHighlightTarget | null;
  relocateNonce?: number;
  hasPdf?: boolean;
  pdfUrl?: string | null;
  pdfBboxes?: DocumentBBox[];
  totalPages?: number | null;
}) {
  const [tab, setTab] = useState<"clean" | "pdf" | "raw">(() => initialTab(Boolean(cleanText)));
  const [visible, setVisible] = useState(DEFAULT_VISIBLE_BLOCKS);
  const userPickedTab = useRef(false);
  const matchedRef = useRef<HTMLDivElement>(null);
  const hasClean = Boolean(cleanText);
  useEffect(() => {
    if (!userPickedTab.current && hasClean) setTab("clean");
  }, [hasClean]);

  const blocks = useMemo(() => splitBlocks(tab === "clean" ? (cleanText ?? "") : text), [tab, cleanText, text]);
  const matchedIndex = useMemo(() => findMatchedBlockIndex(blocks, highlightTarget), [blocks, highlightTarget]);
  const targetPageNum = highlightTarget?.page ? Number.parseInt(highlightTarget.page, 10) : Number.NaN;
  const initialPdfPage = Number.isFinite(targetPageNum) && targetPageNum >= 1
    ? targetPageNum
    : pdfBboxes?.[0]?.page ?? 1;

  useEffect(() => {
    if (matchedIndex !== null && matchedIndex >= visible) {
      setVisible(Math.max(DEFAULT_VISIBLE_BLOCKS, matchedIndex + 3));
    }
  }, [matchedIndex, visible]);

  const scrollToMatched = useCallback(() => {
    if (matchedIndex === null) return;
    if (matchedIndex >= visible) {
      setVisible(Math.max(DEFAULT_VISIBLE_BLOCKS, matchedIndex + 3));
    }
    requestAnimationFrame(() => {
      matchedRef.current?.scrollIntoView({ behavior: "smooth", block: "center" });
    });
  }, [matchedIndex, visible]);

  useEffect(() => {
    if (loading || matchedIndex === null) return;
    const timer = window.setTimeout(() => {
      matchedRef.current?.scrollIntoView({ behavior: "smooth", block: "center" });
    }, 80);
    return () => window.clearTimeout(timer);
  }, [loading, matchedIndex, tab, relocateNonce]);

  const { shown, remaining } = visibleBlocks(blocks, visible);
  const unknownCount = useMemo(() => (text.match(/⟦\?⟧/g) ?? []).length, [text]);

  return (
    <section aria-labelledby="content-title" className="rounded-panel border border-source-border bg-ground p-5">
      <div className="flex min-w-0 flex-wrap items-center gap-2">
        <h2 id="content-title" className="min-w-0 flex-1 text-sm font-medium text-text">内容</h2>
        {matchedIndex !== null && !loading && (
          <button
            type="button"
            onClick={scrollToMatched}
            className="inline-flex h-8 items-center gap-1 rounded-control border border-accent/35 bg-accent-soft px-2.5 text-xs font-medium text-accent-soft-ink transition-colors hover:border-accent"
          >
            <LocateFixed size={12} aria-hidden="true" />
            定位到引用（第 {matchedIndex + 1} 段）
          </button>
        )}
        <div role="tablist" aria-label="内容视图" className="segmented-track min-w-0">
          <button
            type="button"
            role="tab"
            aria-selected={tab === "clean"}
            onClick={() => { userPickedTab.current = true; setTab("clean"); setVisible(DEFAULT_VISIBLE_BLOCKS); }}
            className="segmented-tab inline-flex h-8 items-center px-3 text-[13px] font-medium"
          >
            净化文本
          </button>
          {hasPdf && documentId && (
            <button
              type="button"
              role="tab"
              aria-selected={tab === "pdf"}
              onClick={() => { userPickedTab.current = true; setTab("pdf"); }}
              className="segmented-tab inline-flex h-8 items-center px-3 text-[13px] font-medium"
            >
              原版 PDF
            </button>
          )}
          <button
            type="button"
            role="tab"
            aria-selected={tab === "raw"}
            onClick={() => { userPickedTab.current = true; setTab("raw"); setVisible(DEFAULT_VISIBLE_BLOCKS); }}
            className="segmented-tab inline-flex h-8 items-center px-3 text-[13px] font-medium"
          >
            原文
          </button>
        </div>
      </div>

      <p className="mt-2 text-[13px] text-muted">
        {tab === "clean"
          ? "净化后正文：去掉 emoji / 页眉页脚 / 装饰符号，公式与代码原样保留。"
          : tab === "pdf"
            ? "原版 PDF 页面对照：支持坐标框高亮定位，如页面暂不可用可一键回退净化文本。"
            : `原文只读：按抽取结果原样展示（可能含 Markdown 标记）${unknownCount > 0 ? `；${unknownCount} 处 ${UNKNOWN_MARK} 为未识别字形` : ""}。`}
        {tab !== "pdf" && truncated ? "（内容较长，已截断显示）" : ""}
      </p>

      <div className="mt-3">
        {tab === "pdf" && hasPdf && documentId ? (
          <PdfSourceViewer
            documentId={documentId}
            initialPage={initialPdfPage}
            totalPages={totalPages}
            pdfUrl={pdfUrl}
            bboxes={pdfBboxes}
            onFallbackToText={() => { userPickedTab.current = true; setTab(hasClean ? "clean" : "raw"); }}
          />
        ) : loading ? (
          <div role="status" aria-label="正在加载正文"><Skeleton rows={4} /></div>
        ) : error ? (
          <div role="alert" className="flex flex-wrap items-center justify-between gap-3 rounded-row border border-cinnabar/40 bg-cinnabar-soft px-4 py-3 text-sm text-cinnabar">
            <span className="min-w-0 break-words">{error}</span>
            {onRetry && <Button variant="secondary" onClick={onRetry}>重试加载正文</Button>}
          </div>
        ) : tab === "clean" && !hasClean ? (
          <div className="flex items-start gap-2 rounded-row border border-rule bg-right-pane px-4 py-3 text-[13px] leading-6 text-muted">
            <FileWarning size={15} aria-hidden="true" className="mt-0.5 shrink-0 text-warning" />
            <span className="min-w-0 break-words">
              这份资料还没有净化稿（老数据未回填清洗层）。先看「原文」；等后端回填后这里会自动显示净化正文。
            </span>
          </div>
        ) : tab === "clean" ? (
          // 净化正文按段落交给 Markdown 渲染（结构化，不直出原始长文）
          <div className="prose-reading space-y-3">
            {shown.map((block, index) => {
              const isMatched = matchedIndex === index;
              return (
                <div
                  key={index}
                  ref={isMatched ? matchedRef : undefined}
                  id={`doc-block-${index + 1}`}
                  className={
                    isMatched
                      ? "min-w-0 rounded-r-row border-l-2 border-accent bg-accent-soft/85 px-3.5 py-2.5 ring-1 ring-accent/25 transition-colors"
                      : "min-w-0"
                  }
                >
                  {isMatched && (
                    <div className="mb-1 flex items-center gap-1 text-[11px] font-medium text-accent">
                      <LocateFixed size={11} aria-hidden="true" />
                      <span>引用定位命中 · 第 {index + 1} 段</span>
                    </div>
                  )}
                  <MarkdownAnswer content={block} />
                </div>
              );
            })}
          </div>
        ) : (
          <div className="prose-reading">
            <RawBlocks blocks={shown} matchedIndex={matchedIndex} matchedRef={matchedRef} />
          </div>
        )}
      </div>

      {tab !== "pdf" && remaining > 0 && (
        <button
          type="button"
          onClick={() => setVisible((count) => count + 20)}
          className="mt-4 inline-flex min-h-11 items-center gap-1 rounded-control border border-line bg-ground px-4 text-[13px] text-accent hover:border-control"
        >
          <ChevronDown size={14} aria-hidden="true" />展开更多（还有 {remaining} 段）
        </button>
      )}
      {tab !== "pdf" && remaining === 0 && blocks.length > DEFAULT_VISIBLE_BLOCKS && (
        <button
          type="button"
          onClick={() => setVisible(DEFAULT_VISIBLE_BLOCKS)}
          className="mt-4 inline-flex min-h-11 items-center gap-1 rounded-control px-2 text-[13px] text-muted hover:bg-surface"
        >
          <ChevronRight size={14} aria-hidden="true" />收起
        </button>
      )}
    </section>
  );
}
