import { useEffect, useId, useRef, useState } from "react";
import { ChevronDown } from "lucide-react";
import type { Document } from "../api/types";
import { Badge } from "./Badge";
export function DocumentSelect({
  documents,
  value,
  onChange,
  disabled,
}: {
  documents: Document[];
  value: string[];
  onChange: (ids: string[]) => void;
  disabled?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState("");
  const rootRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const searchRef = useRef<HTMLInputElement>(null);
  const id = useId();
  const expanded = open && !disabled;
  const filtered = documents.filter((doc) => doc.title.toLocaleLowerCase().includes(search.trim().toLocaleLowerCase()));

  useEffect(() => {
    if (!expanded) return;
    searchRef.current?.focus();
    function closeOutside(event: PointerEvent) {
      if (event.target instanceof Node && !rootRef.current?.contains(event.target)) setOpen(false);
    }
    function closeOnEscape(event: KeyboardEvent) {
      if (event.key === "Escape") {
        event.preventDefault();
        setOpen(false);
        triggerRef.current?.focus();
      }
    }
    document.addEventListener("pointerdown", closeOutside);
    document.addEventListener("keydown", closeOnEscape);
    return () => {
      document.removeEventListener("pointerdown", closeOutside);
      document.removeEventListener("keydown", closeOnEscape);
    };
  }, [expanded]);

  useEffect(() => {
    if (disabled) setOpen(false);
  }, [disabled]);

  function toggle(id: string) {
    onChange(value.includes(id) ? value.filter((selected) => selected !== id) : [...value, id]);
  }

  return (
    <div
      ref={rootRef}
      className="relative text-sm text-slate-500"
      onBlur={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget)) setOpen(false);
      }}
    >
      <span id={`${id}-label`} className="mb-1 block">资料范围</span>
      <button
        ref={triggerRef}
        type="button"
        role="combobox"
        aria-labelledby={`${id}-label ${id}-value`}
        aria-expanded={expanded}
        aria-haspopup="dialog"
        aria-controls={expanded ? `${id}-panel` : undefined}
        disabled={disabled}
        onClick={() => {
          if (!open) setSearch("");
          setOpen(!open);
        }}
        className="active:scale-[0.98] motion-reduce:transition-none motion-reduce:active:scale-100 disabled:active:scale-100 flex h-9 w-full items-center justify-between gap-3 rounded-lg border border-slate-300 bg-white px-3 text-left transition-[transform,background-color,border-color,color] duration-150 ease-out hover:border-indigo-400 disabled:cursor-not-allowed disabled:bg-slate-100 disabled:opacity-60"
      >
        <span className="num" id={`${id}-value`}>{value.length ? `已选 ${value.length} 份` : `全部资料（${documents.length} 份）`}</span>
        <ChevronDown size={16} aria-hidden="true" className={`shrink-0 transition-transform duration-150 ease-out ${expanded ? "rotate-180" : ""}`} />
      </button>
      {expanded && (
        <div
          id={`${id}-panel`}
          role="dialog"
          aria-labelledby={`${id}-label`}
          aria-describedby={`${id}-hint`}
          className="absolute left-0 right-0 top-full z-30 mt-1 max-h-80 overflow-y-auto rounded-lg bg-white shadow-float"
        >
          <div className="sticky top-0 z-10 border-b border-slate-200/70 bg-white p-3">
            <input
              ref={searchRef}
              type="search"
              aria-label="按标题搜索资料"
              placeholder="搜索资料标题…"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter") event.preventDefault();
              }}
              className="w-full"
            />
            <div className="mt-2 flex gap-4 text-xs text-indigo-600">
              <button type="button" onClick={() => onChange(documents.map((doc) => doc.id))} className="transition-[transform,background-color,border-color,color,opacity] duration-150 ease-out active:scale-[0.98] motion-reduce:transition-none motion-reduce:active:scale-100 disabled:active:scale-100 rounded hover:text-indigo-800">全选</button>
              <button type="button" onClick={() => onChange([])} className="transition-[transform,background-color,border-color,color,opacity] duration-150 ease-out active:scale-[0.98] motion-reduce:transition-none motion-reduce:active:scale-100 disabled:active:scale-100 rounded hover:text-indigo-800">清空</button>
            </div>
          </div>
          <div role="group" aria-label="选择资料" className="space-y-1 p-2">
            {filtered.map((doc) => (
              <label key={doc.id} className={`flex cursor-pointer items-center gap-2 rounded-lg px-2 py-2 transition-colors duration-150 ease-out ${value.includes(doc.id) ? "bg-indigo-50 text-indigo-700" : "hover:bg-slate-50"}`}>
                <input
                  type="checkbox"
                  checked={value.includes(doc.id)}
                  onChange={() => toggle(doc.id)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter") {
                      event.preventDefault();
                      toggle(doc.id);
                    }
                  }}
                  className="shrink-0 accent-indigo-600"
                />
                <span className="min-w-0 flex-1 truncate" title={doc.subject_name ? `${doc.subject_name} · ${doc.title}` : doc.title}>
                  {doc.subject_name && <span className="text-xs text-slate-500">{doc.subject_name} · </span>}{doc.title}
                </span>
                <span className="shrink-0"><Badge>{doc.source_type}</Badge></span>
              </label>
            ))}
            {!filtered.length && <p className="num px-2 py-4 text-center text-slate-500">{documents.length ? "没有匹配的资料" : "暂无资料"}</p>}
          </div>
          <p id={`${id}-hint`} className="sticky bottom-0 border-t border-slate-200/70 bg-white px-3 py-2 text-xs text-slate-500">不选 = 全库检索</p>
        </div>
      )}
    </div>
  );
}
