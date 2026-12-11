import { Button } from "../components/Button";
import { PageHeader } from "../components/PageHeader";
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
    <PageHeader
      title="英语学习"
      segments={
        <div role="tablist" aria-label="英语学习" className="inline-flex items-center gap-0.5 rounded-control bg-surface p-0.5 text-[13px]">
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
              className={`min-h-8 rounded-control px-3 transition-[background-color,color] duration-150 ${
                tab === value ? "bg-ground font-medium text-text" : "text-muted hover:text-text"
              }`}
            >
              {label}
            </button>
          ))}
        </div>
      }
      primaryAction={tab === "words" ? (
        <Button onClick={() => {
          const target = document.getElementById("english-word-practice");
          target?.scrollIntoView({ behavior: "smooth", block: "start" });
          window.dispatchEvent(new CustomEvent("ai-learner:start-words"));
        }}>开始背单词</Button>
      ) : undefined}
    />
    <div role="tabpanel" id="english-panel-words" aria-labelledby="english-tab-words" hidden={tab !== "words"}><WordsTab /></div>
    <div role="tabpanel" id="english-panel-writing" aria-labelledby="english-tab-writing" hidden={tab !== "writing"}>{(visitedWriting || tab === "writing") && <WritingTab />}</div>
  </>;
}
