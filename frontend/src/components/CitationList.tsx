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
    <div className="mt-4 border-t border-slate-200/70 pt-3">
      <p className="mb-2 text-xs text-slate-500">引用来源</p>
      {citations.map((c) => (
        <div key={c.index}>
          <button
            aria-expanded={selected === c.index}
            onClick={() => onSelect(selected === c.index ? null : c.index)}
            className="num transition-[transform,background-color,border-color,color,opacity] duration-150 ease-out active:scale-[0.98] motion-reduce:transition-none motion-reduce:active:scale-100 disabled:active:scale-100 py-1 text-left text-sm text-indigo-600"
          >
            [{c.index}] {c.document_title} · {c.locator}
          </button>
          {selected === c.index && (
            <blockquote className="my-2 whitespace-pre-wrap bg-slate-50 p-3 text-sm text-slate-500">
              {c.quote}
            </blockquote>
          )}
        </div>
      ))}
    </div>
  );
}
