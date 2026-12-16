// Domain: assets - subject detail views and resource state.
import { useSearchParams } from "react-router-dom";
import { FileText, BookOpen, GraduationCap, PlayCircle, History, Archive } from "lucide-react";
import { Button } from "../../components/Button";
import { ActionMenu } from "../../components/ActionMenu";

const tabs = [
  { id: "courses", label: "课程", icon: GraduationCap },
  { id: "knowledge", label: "知识点", icon: BookOpen },
  { id: "documents", label: "资料", icon: FileText },
  { id: "learning", label: "学习", icon: PlayCircle },
  { id: "records", label: "记录", icon: History },
  { id: "archives", label: "归档", icon: Archive },
] as const;

export type SubjectTab = (typeof tabs)[number]["id"];

export function useSubjectTab() {
  const [params, setParams] = useSearchParams();
  const tab = tabs.find(item => item.id === params.get("tab"))?.id ?? "courses";
  function setTab(value: (typeof tabs)[number]["id"]) {
    setParams(previous => { const next = new URLSearchParams(previous); next.set("tab", value); return next; });
  }
  return { tab, setTab };
}

export function SubjectTabs({ tab, setTab }: { tab: SubjectTab; setTab: (value: SubjectTab) => void }) {
  return (
      <nav
        aria-label="学科内容分区"
        className="mb-6 flex min-w-0 flex-wrap items-center gap-2 border-b border-rule pb-3"
      >
        <div className="segmented-track" role="tablist" aria-label="学科常用分区">
          {tabs.slice(0, 3).map(({ id, label, icon: Icon }) => (
            <button
              key={id}
              type="button"
              role="tab"
              aria-selected={tab === id}
              aria-current={tab === id ? "true" : undefined}
              aria-controls={`subject-${id}`}
              onClick={() => setTab(id)}
              className="segmented-tab inline-flex h-8 shrink-0 items-center gap-1.5 px-3 text-[13px] font-medium"
            >
              <Icon
                size={14}
                className="hidden shrink-0 sm:block"
                aria-hidden="true"
              />
              {label}
            </button>
          ))}
        </div>
        <ActionMenu triggerLabel={tab === "records" ? "更多 · 记录" : tab === "archives" ? "更多 · 归档" : "更多"} label={tab === "records" ? "更多：记录" : tab === "archives" ? "更多：归档" : "更多分区"}>
          {tabs.filter(({ id }) => id === "records" || id === "archives").map(({ id, label }) => <Button key={id} variant="ghost" aria-current={tab === id ? "page" : undefined} onClick={() => setTab(id)}>{label}</Button>)}
        </ActionMenu>
      </nav>
  );
}
