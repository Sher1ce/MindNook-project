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
    <header className="mb-6 flex flex-wrap items-center justify-between gap-3 border-b border-line pb-3">
      <div className="flex min-w-0 items-center gap-6">
        <h1 className="text-xl font-semibold text-text">英语学习</h1>
        <div role="tablist" aria-label="英语学习" className="flex items-center gap-1">
          {([["words", "单词"], ["writing", "写作"]] as const).map(([value, label]) => (
            <button
              key={value}
              id={`english-tab-${value}`}
              role="tab"
              aria-selected={tab === value}
              aria-controls={`english-panel-${value}`}
              onClick={() => {
                const next = new URLSearchParams(params);
                next.set("tab", value);
                setParams(next);
              }}
              className={`rounded-control px-3.5 py-1.5 text-sm transition-[transform,background-color,color] duration-150 ease-out active:scale-[0.98] ${
                tab === value
                  ? "bg-surface font-medium text-text"
                  : "text-muted hover:bg-surface/60 hover:text-text"
              }`}
            >
              {label}
            </button>
          ))}
        </div>
      </div>
      {tab === "words" && (
        <Button onClick={() => {
          const target = document.getElementById("english-word-practice");
          target?.scrollIntoView({ behavior: "smooth", block: "start" });
          window.dispatchEvent(new CustomEvent("ai-learner:start-words"));
        }}>开始背单词</Button>
      )}
    </header>
    <div role="tabpanel" id="english-panel-words" aria-labelledby="english-tab-words" hidden={tab !== "words"}><WordsTab /></div>
    <div role="tabpanel" id="english-panel-writing" aria-labelledby="english-tab-writing" hidden={tab !== "writing"}>{(visitedWriting || tab === "writing") && <WritingTab />}</div>
  </>;
}
