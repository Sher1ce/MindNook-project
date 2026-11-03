import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { WordsTab } from "../components/WordsTab";
import { WritingTab } from "../components/WritingTab";

export function EnglishPage() {
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") === "writing" ? "writing" : "words";
  const [visitedWriting, setVisitedWriting] = useState(tab === "writing");
  useEffect(() => {
    if (tab === "writing") setVisitedWriting(true);
    if (params.get("tab") !== tab) {
      const next = new URLSearchParams(params);
      next.set("tab", tab);
      setParams(next, { replace: true });
    }
  }, [tab, params, setParams]);
  return <>
    <div className="page-heading"><div><h1>英语学习</h1><p className="mt-2 text-sm text-slate-500">积累核心词汇，练习四六级写作与翻译</p></div></div>
    <div role="tablist" aria-label="英语学习" className="mb-6 flex gap-4 border-b">
      {([['words', '单词'], ['writing', '写作']] as const).map(([value, label]) => <button key={value} id={`english-tab-${value}`} role="tab" aria-selected={tab === value} aria-controls={`english-panel-${value}`} onClick={() => { const next = new URLSearchParams(params); next.set("tab", value); setParams(next); }} className={`border-b-2 px-5 py-3 text-sm ${tab === value ? "border-indigo-600 font-medium text-indigo-600" : "border-transparent text-slate-500"}`}>{label}</button>)}
    </div>
    <div role="tabpanel" id="english-panel-words" aria-labelledby="english-tab-words" hidden={tab !== "words"}><WordsTab /></div>
    <div role="tabpanel" id="english-panel-writing" aria-labelledby="english-tab-writing" hidden={tab !== "writing"}>{(visitedWriting || tab === "writing") && <WritingTab />}</div>
  </>;
}
