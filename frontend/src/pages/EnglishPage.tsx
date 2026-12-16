import { Button } from "../components/Button";
import { DomainSubNav, PRACTICE_NAV } from "../components/DomainSubNav";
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
    <DomainSubNav label="练习与记忆导航" items={PRACTICE_NAV} />
    <PageHeader
      title="英语学习"
      segments={
        <div role="tablist" aria-label="英语学习" className="segmented-track text-[13px]">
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
              className="segmented-tab inline-flex h-8 items-center px-3 font-medium"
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
