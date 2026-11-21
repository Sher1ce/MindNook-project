import { PageHeader } from "../components/PageHeader";
import { Button } from "../components/Button";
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
    <PageHeader title="英语学习" description="积累核心词汇，练习四六级写作与翻译"
      primaryAction={tab === "words" && <Button onClick={() => {
        const target = document.getElementById("english-word-practice");
        target?.scrollIntoView({ behavior: "smooth", block: "start" });
        window.dispatchEvent(new CustomEvent("ai-learner:start-words"));
      }}>开始背单词</Button>}
      segments={<div role="tablist" aria-label="英语学习" className="flex flex-wrap gap-2">
      {([['words', '单词'], ['writing', '写作']] as const).map(([value, label]) => <button key={value} id={`english-tab-${value}`} role="tab" aria-selected={tab === value} aria-controls={`english-panel-${value}`} onClick={() => { const next = new URLSearchParams(params); next.set("tab", value); setParams(next); }} className={`transition-[transform,background-color,border-color,color,opacity] duration-150 ease-out active:scale-[0.98] disabled:active:scale-100 border-b-2 px-5 py-3 text-sm ${tab === value ? "border-accent font-medium text-text" : "border-transparent text-muted"}`}>{label}</button>)}
    </div>} />
    <div role="tabpanel" id="english-panel-words" aria-labelledby="english-tab-words" hidden={tab !== "words"}><WordsTab /></div>
    <div role="tabpanel" id="english-panel-writing" aria-labelledby="english-tab-writing" hidden={tab !== "writing"}>{(visitedWriting || tab === "writing") && <WritingTab />}</div>
  </>;
}
