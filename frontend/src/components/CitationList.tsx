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
    <div className="mt-4 border-t border-line pt-3">
      <p className="mb-2 text-[13px] text-muted">资料引用（{citations.length}）</p>
      {citations.map((c) => (
        <div key={c.index}>
          <button
            aria-expanded={selected === c.index}
            onClick={() => onSelect(selected === c.index ? null : c.index)}
            className="num max-w-full break-words py-1 text-left text-sm text-accent transition-[transform,background-color,border-color,color,opacity] duration-150 ease-out active:scale-[0.98] disabled:active:scale-100"
          >
            [{c.index}] {c.document_title}{c.locator ? ` · ${c.locator}` : ""}
          </button>
          {selected === c.index && (
            <blockquote className="my-2 whitespace-pre-wrap break-words bg-canvas p-3 text-sm text-muted">
              {c.quote}
            </blockquote>
          )}
        </div>
      ))}
    </div>
  );
}
