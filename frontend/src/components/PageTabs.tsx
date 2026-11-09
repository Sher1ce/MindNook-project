import type { ReactNode } from "react";
import { useSearchParams } from "react-router-dom";

export function PageTabs({ id, label, tabs }: {
  id: string;
  label: string;
  tabs: readonly { value: string; label: string; content: ReactNode }[];
}) {
  const [params, setParams] = useSearchParams();
  const active = tabs.find(tab => tab.value === params.get("tab")) ?? tabs[0];
  function select(value: string) {
    const next = new URLSearchParams(params);
    if (value === tabs[0].value) next.delete("tab");
    else next.set("tab", value);
    setParams(next);
  }
  return <>
    <div role="tablist" aria-label={label} className="mb-6 flex gap-4 overflow-x-auto border-b border-line">
      {tabs.map((tab, index) => <button key={tab.value} type="button" id={`${id}-tab-${tab.value}`} role="tab"
        aria-selected={active.value === tab.value} aria-controls={`${id}-panel-${tab.value}`} tabIndex={active.value === tab.value ? 0 : -1}
        onClick={() => select(tab.value)} onKeyDown={event => {
          const offset = event.key === "ArrowRight" ? 1 : event.key === "ArrowLeft" ? -1 : 0;
          const target = event.key === "Home" ? 0 : event.key === "End" ? tabs.length - 1 : offset ? (index + offset + tabs.length) % tabs.length : -1;
          if (target < 0) return;
          event.preventDefault();
          select(tabs[target].value);
          document.getElementById(`${id}-tab-${tabs[target].value}`)?.focus();
        }} className={`min-h-11 shrink-0 border-b-2 px-5 py-3 text-sm ${active.value === tab.value ? "border-text font-medium text-text" : "border-transparent text-muted"}`}>
        {tab.label}
      </button>)}
    </div>
    {tabs.map(tab => <div key={tab.value} role="tabpanel" id={`${id}-panel-${tab.value}`}
      aria-labelledby={`${id}-tab-${tab.value}`} hidden={active.value !== tab.value} tabIndex={0}>
      {active.value === tab.value && tab.content}
    </div>)}
  </>;
}
