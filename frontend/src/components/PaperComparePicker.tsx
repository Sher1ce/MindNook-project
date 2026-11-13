import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api/client";
import type { PaperAnalysis } from "../api/types";
import { Button } from "./Button";
import { Modal } from "./Modal";
import { Skeleton } from "./Skeleton";
import { useToast } from "./Toast";

type SelectedPaper = Pick<PaperAnalysis, "id" | "document_id" | "title">;
const CompareSelection = createContext<{
  selected: SelectedPaper[];
  setSelected: (papers: SelectedPaper[]) => void;
  openPicker: () => void;
}>({ selected: [], setSelected: () => {}, openPicker: () => {} });

export function PaperCompareProvider({ children }: { children: ReactNode }) {
  const [selected, setSelected] = useState<SelectedPaper[]>([]);
  const [pickerOpen, setPickerOpen] = useState(false);
  return <CompareSelection.Provider value={{ selected, setSelected, openPicker: () => setPickerOpen(true) }}>
    {children}
    {pickerOpen && <PaperComparePicker onClose={() => setPickerOpen(false)} />}
  </CompareSelection.Provider>;
}

export function PaperCompareActions({ paper }: { paper?: PaperAnalysis | null }) {
  const { selected, setSelected, openPicker } = useContext(CompareSelection);
  const toast = useToast();
  const included = !!paper && selected.some(item => item.id === paper.id || (item.document_id && item.document_id === paper.document_id));
  function add() {
    if (!paper || included) return;
    if (selected.length >= 5) { toast("最多对比 5 篇论文，请先在对比列表中移除一篇。"); return; }
    setSelected([...selected, paper]);
    toast("已加入对比，可继续选择其他已分析论文。", "success");
  }
  return <>
    {paper && <Button variant="secondary" disabled={included} onClick={add}>{included ? "已加入对比" : "加入对比"}</Button>}
    <Button variant="secondary" onClick={openPicker}>对比{selected.length > 0 ? `（${selected.length}）` : ""}</Button>
  </>;
}

function PaperComparePicker({ onClose }: { onClose: () => void }) {
  const { selected, setSelected } = useContext(CompareSelection);
  const [items, setItems] = useState<PaperAnalysis[]>([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const [query, setQuery] = useState("");
  const navigate = useNavigate();
  const toast = useToast();
  const loadedCount = useRef(0);
  useEffect(() => {
    let active = true;
    setLoading(true); setError("");
    void api.listPaperAnalyses(offset).then(data => {
      if (!active) return;
      setItems(old => offset === 0 ? data.items : [...old, ...data.items]);
      loadedCount.current = offset + data.items.length;
      setTotal(data.total);
    }).catch((err: unknown) => {
      if (active) setError(err instanceof Error ? err.message : "论文列表加载失败，请重试。");
    }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [offset, retry]);
  // Multiple analyses of the same document represent one comparison source.
  const seen = new Set<string>();
  const candidates = items.filter(item => {
    const key = item.document_id ?? item.id;
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
  const visible = candidates.filter(item => item.title.toLocaleLowerCase().includes(query.toLocaleLowerCase()));
  function toggle(paper: PaperAnalysis) {
    const existing = selected.find(item => item.id === paper.id || (item.document_id && item.document_id === paper.document_id));
    if (existing) setSelected(selected.filter(item => item.id !== existing.id));
    else if (selected.length < 5) setSelected([...selected, paper]);
    else toast("最多选择 5 篇论文。");
  }
  return <Modal title="选择论文对比" onClose={onClose}>
    <div className="space-y-4 text-sm">
      <p id="compare-selection-help" className="text-muted">选择 2 至 5 篇已分析论文。同一原文仅可选择一次。</p>
      <input aria-label="搜索已分析论文" className="w-full" placeholder="搜索论文标题" value={query} onChange={event => setQuery(event.target.value)} />
      {selected.length > 0 && <div className="rounded-row bg-surface p-3" aria-label="已选论文">
        <p className="mb-2 font-medium" aria-live="polite">已选 {selected.length} / 5 篇</p>
        <ul className="space-y-2">{selected.map((item, index) => <li key={item.id} className="flex items-start justify-between gap-3">
          <span className="min-w-0 break-words">[P{index + 1}] {item.title}</span>
          <Button variant="ghost" className="shrink-0" aria-label={`移除 ${item.title}`} onClick={() => setSelected(selected.filter(value => value.id !== item.id))}>移除</Button>
        </li>)}</ul>
      </div>}
      <div className="max-h-64 overflow-y-auto" aria-busy={loading}>
        {visible.map(item => {
          const checked = selected.some(value => value.id === item.id || (value.document_id && value.document_id === item.document_id));
          return <label key={item.id} className="flex min-h-11 cursor-pointer items-start gap-3 rounded-row p-3 hover:bg-surface">
            <input type="checkbox" className="mt-1 shrink-0" checked={checked} disabled={!checked && selected.length >= 5} onChange={() => toggle(item)} aria-describedby="compare-selection-help" />
            <span className="min-w-0 break-words">{item.title}<span className="mt-1 block text-muted">已分析 · {new Date(item.created_at).toLocaleDateString("zh-CN")}</span></span>
          </label>;
        })}
        {loading && <Skeleton rows={2} label="加载已分析论文中" />}
        {!loading && !error && !visible.length && <p className="py-4">{query ? "没有匹配的论文，可清除搜索或加载更多。" : "暂无已分析论文，请先到资料库完成论文分析。"}</p>}
      </div>
      {error && <div role="alert"><p className="text-negative">{error}</p><Button variant="ghost" onClick={() => setRetry(value => value + 1)}>重试加载</Button></div>}
      {!loading && !error && loadedCount.current < total && <Button variant="secondary" onClick={() => setOffset(loadedCount.current)}>加载更多论文</Button>}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Button variant="ghost" onClick={() => { onClose(); navigate("/library"); }}>去资料库做论文分析</Button>
        <Button disabled={selected.length < 2 || selected.length > 5} onClick={() => {
          const params = new URLSearchParams();
          selected.forEach(item => params.append("analysis", item.id));
          onClose(); navigate(`/papers/compare?${params}`);
        }}>开始对比（{selected.length} 篇）</Button>
      </div>
    </div>
  </Modal>;
}
