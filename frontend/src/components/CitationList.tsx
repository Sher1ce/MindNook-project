import { FileText } from "lucide-react";
import type { Citation } from "../api/types";

export function CitationList({
  citations,
  selected,
  onSelect,
}: {
  citations: Citation[];
  selected: number | null;
  onSelect: (value: number | null) => void;
}) {
  if (!citations.length) return null;
  return (
    <div className="editorial-ui tabular-nums mt-4 space-y-2 border-t border-line pt-3">
      <p className="text-[13px] text-muted">资料引用（{citations.length}）</p>
      {citations.map((c) => (
        <div key={c.index}>
          <button
            type="button"
            aria-expanded={selected === c.index}
            onClick={() => onSelect(selected === c.index ? null : c.index)}
            className="editorial-card-hover editorial-press inline-flex min-h-9 max-w-full items-baseline gap-2 rounded-control border border-line bg-[color:color-mix(in_srgb,var(--surface)_80%,transparent)] px-2.5 py-1.5 text-left text-[13px] text-text aria-expanded:border-control aria-expanded:bg-active"
          >
            <span className="inline-flex shrink-0 items-center gap-1 self-center rounded-row border border-line bg-ground px-1.5 text-muted">
              <FileText size={12} aria-hidden="true" />
              {c.index}
            </span>
            <span className="min-w-0 [overflow-wrap:anywhere]">
              {c.document_title}
              {c.locator && <span className="text-muted">{` · ${c.locator}`}</span>}
            </span>
          </button>
          {selected === c.index && (
            <blockquote className="editorial-enter mt-2 whitespace-pre-wrap rounded-control border border-rule bg-canvas px-3 py-2 text-sm leading-relaxed text-muted [overflow-wrap:anywhere]">
              {c.quote}
            </blockquote>
          )}
        </div>
      ))}
    </div>
  );
}
