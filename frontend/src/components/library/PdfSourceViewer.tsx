import { useEffect, useMemo, useState } from "react";
import { AlertCircle, ChevronLeft, ChevronRight, ExternalLink, LocateFixed, ZoomIn, ZoomOut } from "lucide-react";
import { documentPageImageBlob, documentRawUrl } from "../../api/client";
import type { DocumentBBox } from "../../api/types";
import { Skeleton } from "../Skeleton";

export interface PdfSourceViewerProps {
  documentId: string;
  initialPage?: number | null;
  totalPages?: number | null;
  pdfUrl?: string | null;
  bboxes?: DocumentBBox[];
  compact?: boolean;
  onFallbackToText?: () => void;
}

function clamp01(value: number): number {
  if (!Number.isFinite(value)) return 0;
  return Math.max(0, Math.min(1, value));
}

function normalizeBox(box: DocumentBBox): { left: number; top: number; width: number; height: number } | null {
  const x0 = clamp01(Math.min(box.x0, box.x1));
  const x1 = clamp01(Math.max(box.x0, box.x1));
  const y0 = clamp01(Math.min(box.y0, box.y1));
  const y1 = clamp01(Math.max(box.y0, box.y1));
  const width = x1 - x0;
  const height = y1 - y0;
  if (width <= 0.002 || height <= 0.002) return null;
  return { left: x0 * 100, top: y0 * 100, width: width * 100, height: height * 100 };
}

export function PdfSourceViewer({
  documentId,
  initialPage,
  totalPages,
  pdfUrl,
  bboxes = [],
  compact = false,
  onFallbackToText,
}: PdfSourceViewerProps) {
  const firstBboxPage = bboxes.find((b) => Number.isFinite(b.page) && b.page >= 1)?.page ?? null;
  const targetPage = (initialPage && initialPage >= 1 ? initialPage : null) ?? firstBboxPage ?? 1;

  const [page, setPage] = useState<number>(targetPage);
  const [zoomed, setZoomed] = useState(false);
  const [imageUrl, setImageUrl] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [tone, setTone] = useState<"accent" | "amber">("accent");

  useEffect(() => {
    setPage(targetPage);
  }, [documentId, targetPage]);

  useEffect(() => {
    let active = true;
    let objectUrl: string | null = null;
    setLoading(true);
    setError(null);
    setImageUrl(null);

    void documentPageImageBlob(documentId, page)
      .then((blob) => {
        if (!active) return;
        objectUrl = URL.createObjectURL(blob);
        setImageUrl(objectUrl);
      })
      .catch((cause) => {
        if (!active) return;
        setError(cause instanceof Error ? cause.message : "原版 PDF 页面渲染暂不可用");
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [documentId, page]);

  const highlightPages = useMemo(() => {
    const pages = new Set<number>();
    for (const b of bboxes) {
      if (Number.isFinite(b.page) && b.page >= 1) pages.add(Math.floor(b.page));
    }
    return [...pages].sort((a, b) => a - b);
  }, [bboxes]);

  const pageBoxes = useMemo(() => {
    return bboxes
      .filter((b) => Math.floor(b.page) === page)
      .map(normalizeBox)
      .filter((rect): rect is NonNullable<typeof rect> => rect !== null);
  }, [bboxes, page]);

  const openHref = pdfUrl || `${documentRawUrl(documentId)}#page=${page}`;
  const canPrev = page > 1;
  const canNext = !totalPages || page < totalPages;

  return (
    <div className="space-y-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-control border border-[var(--source-border)] bg-surface/75 px-2.5 py-1.5 text-[12px]">
        <div className="flex items-center gap-1">
          <button
            type="button"
            disabled={!canPrev}
            aria-label="上一页"
            onClick={() => setPage((p) => Math.max(1, p - 1))}
            className="inline-flex h-7 w-7 items-center justify-center rounded-control text-muted transition-colors hover:bg-ground hover:text-text disabled:opacity-40"
          >
            <ChevronLeft size={14} aria-hidden="true" />
          </button>
          <span className="num px-1.5 text-[12px] font-medium text-text">
            第 {page} 页{totalPages ? ` / ${totalPages}` : ""}
          </span>
          <button
            type="button"
            disabled={!canNext}
            aria-label="下一页"
            onClick={() => setPage((p) => p + 1)}
            className="inline-flex h-7 w-7 items-center justify-center rounded-control text-muted transition-colors hover:bg-ground hover:text-text disabled:opacity-40"
          >
            <ChevronRight size={14} aria-hidden="true" />
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {pageBoxes.length > 0 && (
            <button
              type="button"
              onClick={() => setTone((t) => (t === "accent" ? "amber" : "accent"))}
              title="切换高亮色（松烟黛青 / 秋香琥珀）"
              className={`inline-flex h-7 items-center gap-1 rounded-control border px-2 text-[11px] font-medium transition-colors ${
                tone === "accent"
                  ? "border-accent/35 bg-accent-soft text-accent"
                  : "border-amber/35 bg-amber-soft text-amber"
              }`}
            >
              <LocateFixed size={11} aria-hidden="true" />
              {pageBoxes.length} 处坐标高亮
            </button>
          )}
          <button
            type="button"
            onClick={() => setZoomed((z) => !z)}
            aria-label={zoomed ? "适合宽度" : "放大页面"}
            title={zoomed ? "适合宽度" : "放大页面"}
            className="inline-flex h-7 w-7 items-center justify-center rounded-control text-muted transition-colors hover:bg-ground hover:text-text"
          >
            {zoomed ? <ZoomOut size={13} aria-hidden="true" /> : <ZoomIn size={13} aria-hidden="true" />}
          </button>
          <a
            href={openHref}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex h-7 items-center gap-1 rounded-control px-2 text-[11.5px] font-medium text-accent transition-colors hover:bg-ground"
          >
            <ExternalLink size={11} aria-hidden="true" />
            原版 PDF
          </a>
        </div>
      </div>

      {highlightPages.length > 1 && (
        <div className="flex flex-wrap items-center gap-1.5 text-[11px] text-muted">
          <span>命中页码：</span>
          {highlightPages.map((p) => (
            <button
              key={p}
              type="button"
              onClick={() => setPage(p)}
              className={`num rounded-control border px-2 py-0.5 transition-colors ${
                p === page
                  ? "border-accent/40 bg-accent-soft font-semibold text-accent"
                  : "border-line bg-ground text-muted hover:text-text"
              }`}
            >
              P.{p}
            </button>
          ))}
        </div>
      )}

      {loading ? (
        <div className="rounded-[10px] border border-[var(--source-border)] bg-ground p-4">
          <Skeleton rows={compact ? 5 : 8} rowClassName="h-5" label="正在渲染原版 PDF 页面…" />
        </div>
      ) : error || !imageUrl ? (
        <div
          role="status"
          className="rounded-[10px] border border-amber/35 bg-amber-soft/75 p-4 text-[12.5px] leading-relaxed text-text"
        >
          <div className="flex items-start gap-2">
            <AlertCircle size={15} className="mt-0.5 shrink-0 text-amber" aria-hidden="true" />
            <div className="min-w-0 flex-1 space-y-2">
              <p className="font-medium text-text">原版 PDF 页面暂不可用，可切换回净化文本继续对照。</p>
              {error && <p className="text-[11.5px] text-muted">{error}</p>}
              <div className="flex flex-wrap items-center gap-2 pt-0.5">
                {onFallbackToText && (
                  <button
                    type="button"
                    onClick={onFallbackToText}
                    className="inline-flex h-7 items-center rounded-control border border-accent/35 bg-accent-soft px-2.5 text-[11.5px] font-medium text-accent transition-colors hover:border-accent"
                  >
                    切回净化文本定位
                  </button>
                )}
                <a
                  href={openHref}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex h-7 items-center gap-1 rounded-control border border-line bg-ground px-2.5 text-[11.5px] text-muted hover:text-text"
                >
                  <ExternalLink size={11} aria-hidden="true" />
                  尝试直接打开 PDF
                </a>
              </div>
            </div>
          </div>
        </div>
      ) : (
        <div
          className={`overflow-auto rounded-[10px] border border-[var(--source-border)] bg-ground p-2 shadow-card ${
            compact ? "max-h-[62vh]" : "max-h-[75vh]"
          }`}
        >
          <div
            className="relative mx-auto select-none"
            style={{ width: zoomed ? "140%" : "100%" }}
          >
            <img
              src={imageUrl}
              alt={`第 ${page} 页原版 PDF`}
              draggable={false}
              className="block h-auto w-full rounded-[6px] bg-white"
            />
            {pageBoxes.map((rect, idx) => (
              <div
                key={`${page}-${idx}`}
                aria-label={`坐标高亮区域 ${idx + 1}`}
                style={{
                  left: `${rect.left}%`,
                  top: `${rect.top}%`,
                  width: `${rect.width}%`,
                  height: `${rect.height}%`,
                  backgroundColor:
                    tone === "accent"
                      ? "color-mix(in srgb, var(--accent) 20%, transparent)"
                      : "color-mix(in srgb, var(--amber) 24%, transparent)",
                  borderColor:
                    tone === "accent"
                      ? "color-mix(in srgb, var(--accent) 78%, transparent)"
                      : "color-mix(in srgb, var(--amber) 82%, transparent)",
                }}
                className="pointer-events-none absolute rounded-[3px] border-[1.5px] transition-colors"
              />
            ))}
          </div>
          {pageBoxes.length === 0 && (
            <p className="mt-2 px-1 text-center text-[11px] text-muted">
              已定位至第 {page} 页（当前页暂无精确坐标框，可结合净化文本对照）
            </p>
          )}
        </div>
      )}
    </div>
  );
}
