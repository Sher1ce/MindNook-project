import { useEffect, useMemo, useRef, useState, type KeyboardEvent, type MouseEvent } from "react";
import { RotateCw, Trash2 } from "lucide-react";
import clsx from "clsx";
import type { Card as NoteCard } from "../../api/types";
import { Badge } from "../Badge";
import { CardRichContent, classifyCardText } from "./CardRichContent";

export interface StudyFlipCardProps {
  card: NoteCard;
  index: number;
  total: number;
  documentTitle?: string;
  flipped: boolean;
  busy: boolean;
  onToggle: (cardId: string) => void;
  onDelete: (card: NoteCard) => void;
}

const INTERACTIVE_DESCENDANT_SELECTOR =
  "button, a, pre, code, .katex-display, summary, input, select, textarea";

export function StudyFlipCard({
  card,
  index,
  total,
  documentTitle,
  flipped,
  busy,
  onToggle,
  onDelete,
}: StudyFlipCardProps) {
  const frontMeta = useMemo(() => classifyCardText(card.front), [card.front]);
  const backMeta = useMemo(() => classifyCardText(card.back), [card.back]);
  const [keepBackMounted, setKeepBackMounted] = useState(flipped);

  const frontFaceRef = useRef<HTMLDivElement>(null);
  const backFaceRef = useRef<HTMLDivElement>(null);
  const frontFlipRef = useRef<HTMLButtonElement>(null);
  const backFlipRef = useRef<HTMLButtonElement>(null);
  const pendingFocusRef = useRef<"front" | "back" | null>(null);

  // Mount answer DOM only while flipped or finishing the flip-back transition so unflipped cards never leak answers.
  useEffect(() => {
    if (flipped) {
      setKeepBackMounted(true);
      return;
    }
    const reduced =
      typeof window !== "undefined" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const timer = window.setTimeout(() => setKeepBackMounted(false), reduced ? 140 : 440);
    return () => window.clearTimeout(timer);
  }, [flipped]);

  // Keep inactive face inert so hidden buttons, links, or copy controls cannot steal keyboard focus.
  useEffect(() => {
    if (frontFaceRef.current) frontFaceRef.current.inert = flipped;
    if (backFaceRef.current) backFaceRef.current.inert = !flipped;
  }, [flipped]);

  useEffect(() => {
    const target = pendingFocusRef.current;
    if (!target) return;
    if (target === "back" && flipped) {
      pendingFocusRef.current = null;
      requestAnimationFrame(() => backFlipRef.current?.focus({ preventScroll: true }));
    } else if (target === "front" && !flipped) {
      pendingFocusRef.current = null;
      requestAnimationFrame(() => frontFlipRef.current?.focus({ preventScroll: true }));
    }
  }, [flipped]);

  const indexLabel = String(index + 1).padStart(2, "0");
  const totalLabel = String(total).padStart(2, "0");
  const tags = card.tags ?? [];
  const sourceQuote = card.source_quote?.trim();
  const renderBackBody = flipped || keepBackMounted;

  function triggerFlip(toBack: boolean, moveFocus: boolean) {
    if (moveFocus) {
      pendingFocusRef.current = toBack ? "back" : "front";
    }
    onToggle(card.id);
  }

  function handleBackBodyClick(event: MouseEvent<HTMLDivElement>) {
    if (typeof window !== "undefined" && window.getSelection()?.toString().trim()) return;
    if (event.target instanceof Element && event.target.closest(INTERACTIVE_DESCENDANT_SELECTOR)) {
      return;
    }
    triggerFlip(false, false);
  }

  function handleCardKeyDown(event: KeyboardEvent<HTMLElement>) {
    if (event.key === "Escape" && flipped) {
      event.preventDefault();
      triggerFlip(false, true);
    }
  }

  const deleteButtonClass =
    "mn-touch-visible inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-control text-muted opacity-100 transition-[opacity,color,background-color,transform] duration-150 ease-out hover:bg-surface hover:text-negative focus-visible:opacity-100 active:scale-[0.96] disabled:pointer-events-none disabled:opacity-30 md:opacity-0 md:group-hover:opacity-100 md:group-focus-within:opacity-100";

  return (
    <article
      className="study-flip-scene group relative min-w-0"
      aria-label={`学习卡片 ${index + 1}`}
      onKeyDown={handleCardKeyDown}
    >
      <div className="study-flip-inner" data-flipped={flipped ? "true" : "false"}>
        {/* Front Face (Question) */}
        <div
          ref={frontFaceRef}
          aria-hidden={flipped}
          data-active={flipped ? "false" : "true"}
          className="flip-face study-flip-face study-flip-front flex min-h-[176px] flex-col sm:min-h-[184px]"
        >
          <div className="flex items-center justify-between gap-2 border-b border-rule px-4 py-2.5 sm:px-5">
            <div className="flex min-w-0 items-center gap-2">
              <span className="num shrink-0 text-[13px] font-medium text-muted">
                {indexLabel}
                <span className="opacity-55">/{totalLabel}</span>
              </span>
              {documentTitle && (
                <span className="truncate text-[13px] text-muted" title={documentTitle}>
                  · {documentTitle}
                </span>
              )}
            </div>
            <button
              type="button"
              aria-label={`删除第 ${index + 1} 张卡片：${frontMeta.plainSummary}`}
              disabled={busy}
              onClick={() => onDelete(card)}
              className={deleteButtonClass}
            >
              <Trash2 size={15} aria-hidden="true" />
            </button>
          </div>

          <button
            ref={frontFlipRef}
            type="button"
            aria-pressed={false}
            aria-label={`第 ${index + 1} 张卡片，翻面查看答案：${frontMeta.plainSummary}`}
            onClick={(event) => triggerFlip(true, event.detail === 0)}
            className="study-flip-trigger flex flex-1 flex-col justify-between px-4 py-4 text-left transition-transform duration-150 ease-out active:scale-[0.992] motion-reduce:active:scale-100 sm:px-5"
          >
            <div
              className={clsx(
                "min-w-0 w-full",
                frontMeta.tier === "long"
                  ? "study-card-scroll max-h-[210px] overflow-y-auto pr-1"
                  : "my-auto py-1",
              )}
            >
              <CardRichContent content={card.front} side="front" tier={frontMeta.tier} />
            </div>

            <div className="mt-3 flex items-center justify-end gap-1.5 pt-1 text-[13px] text-muted transition-colors group-hover:text-accent">
              <RotateCw size={13} aria-hidden="true" />
              <span>翻面</span>
            </div>
          </button>
        </div>

        {/* Back Face (Answer) */}
        <div
          ref={backFaceRef}
          aria-hidden={!flipped}
          data-active={flipped ? "true" : "false"}
          className="flip-face flip-back study-flip-face study-flip-back flex min-h-[176px] flex-col overflow-hidden sm:min-h-[184px]"
        >
          <div className="flex items-center justify-between gap-2 border-b border-rule bg-surface/55 px-4 py-2.5 sm:px-5">
            <div className="flex min-w-0 items-center gap-2">
              <span className="num shrink-0 text-[13px] font-medium text-muted">
                {indexLabel}
                <span className="opacity-55">/{totalLabel}</span>
              </span>
              <span className="inline-flex shrink-0 items-center rounded-control bg-active px-2 py-0.5 text-[13px] font-medium text-accent">
                答案
              </span>
            </div>
            <div className="flex shrink-0 items-center gap-1">
              <button
                ref={backFlipRef}
                type="button"
                aria-pressed={true}
                aria-label={`第 ${index + 1} 张卡片，返回正面`}
                onClick={(event) => triggerFlip(false, event.detail === 0)}
                className="study-flip-trigger inline-flex min-h-8 items-center gap-1 rounded-control px-2.5 py-1 text-[13px] font-medium text-muted transition-[background-color,color,transform] duration-150 ease-out hover:bg-ground hover:text-text active:scale-[0.97]"
              >
                <RotateCw size={13} aria-hidden="true" />
                <span>正面</span>
              </button>
              <button
                type="button"
                aria-label={`删除第 ${index + 1} 张卡片：${frontMeta.plainSummary}`}
                disabled={busy}
                onClick={() => onDelete(card)}
                className={deleteButtonClass}
              >
                <Trash2 size={15} aria-hidden="true" />
              </button>
            </div>
          </div>

          {renderBackBody && (
            <>
              <div
                onClick={handleBackBodyClick}
                className="study-card-scroll min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 py-4 sm:max-h-[340px] sm:px-5 max-h-[56dvh]"
              >
                <div className={clsx("min-w-0", backMeta.tier === "short" && "py-1")}>
                  <CardRichContent content={card.back} side="back" tier={backMeta.tier} />
                </div>
              </div>

              {(sourceQuote || documentTitle || tags.length > 0) && (
                <div className="space-y-2 border-t border-rule bg-surface/30 px-4 py-3 sm:px-5">
                  {(sourceQuote || documentTitle) && (
                    <p className="border-l-2 border-control pl-2.5 text-[13px] leading-relaxed text-muted break-words">
                      {documentTitle && !sourceQuote?.includes(documentTitle) ? (
                        <span className="font-medium text-text/80">{documentTitle} · </span>
                      ) : null}
                      {sourceQuote || "来自选定学习资料"}
                    </p>
                  )}
                  {tags.length > 0 && (
                    <div className="flex flex-wrap gap-1.5">
                      {tags.map((tag) => (
                        <Badge key={tag}>{tag}</Badge>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </article>
  );
}
