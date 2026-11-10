import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { Check, X } from "lucide-react";
import { Button } from "./Button";

type GuideStatus = "idle" | "active" | "closed" | "done";
const STORAGE_KEY = "onboarding_done";
const OnboardingContext = createContext<{
  status: GuideStatus;
  begin: () => void;
  close: () => void;
  finish: () => void;
} | null>(null);

// Keep an in-progress guide across home/library/subject navigation without
// mistaking an existing user's documents for a newly completed import.
export function OnboardingProvider({ children }: { children: ReactNode }) {
  const [status, setStatus] = useState<GuideStatus>(() => {
    try {
      return localStorage.getItem(STORAGE_KEY) !== null ? "done" : "idle";
    } catch {
      return "idle";
    }
  });
  const begin = useCallback(() => setStatus(previous => previous === "idle" ? "active" : previous), []);
  const close = useCallback(() => setStatus("closed"), []);
  const finish = useCallback(() => {
    try {
      localStorage.setItem(STORAGE_KEY, "true");
    } catch {
      // Storage can be disabled; dismissal still works for this app session.
    }
    setStatus("done");
  }, []);
  useEffect(() => {
    const sync = (event: StorageEvent) => {
      if (event.key === STORAGE_KEY && event.newValue !== null) setStatus("done");
    };
    window.addEventListener("storage", sync);
    return () => window.removeEventListener("storage", sync);
  }, []);
  return <OnboardingContext.Provider value={{ status, begin, close, finish }}>{children}</OnboardingContext.Provider>;
}

export function OnboardingGuide({ documentCount, subjectCount, loading, onCreateSubject, onImport }: {
  documentCount: number | null;
  subjectCount: number | null;
  loading: boolean;
  onCreateSubject: () => void;
  onImport: () => void;
}) {
  const guide = useContext(OnboardingContext);
  const navigate = useNavigate();
  const ready = !loading && documentCount !== null && subjectCount !== null;
  // Existing materials take precedence over a missing subject for first entry.
  // Once enrolled, keep step 3 available after a successful import.
  const eligible = ready && documentCount === 0;
  const status = guide?.status;
  const begin = guide?.begin;
  useEffect(() => {
    if (eligible && status === "idle") begin?.();
  }, [eligible, status, begin]);
  if (!guide || !ready || status === "done" || status === "closed" || (status === "idle" && !eligible)) return null;

  const current = subjectCount === 0 ? 0 : documentCount === 0 ? 1 : 2;
  const steps = [
    { title: "建学科", description: "为要学的内容建一个专属学科。", action: onCreateSubject, complete: subjectCount > 0 },
    { title: "导入资料", description: "导入第一份笔记，作为学习的起点。", action: onImport, complete: documentCount > 0 },
    { title: "开始学习", description: "进入学科，开始你的第一轮学习。", action: () => { guide.finish(); navigate("/subjects"); }, complete: false },
  ];
  return (
    <section aria-labelledby="onboarding-title" className="b-card mb-6 p-4 sm:p-6">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 id="onboarding-title" className="text-lg font-semibold text-text">三步开始学习</h2>
          <p className="mt-1 text-sm text-muted">从建学科到导入资料，一步步准备好。</p>
        </div>
        <Button variant="ghost" className="min-h-11 w-11 shrink-0 !p-0" aria-label="暂时关闭新手引导" onClick={guide.close}><X size={18} aria-hidden="true" /></Button>
      </div>
      <div role="status" className="mt-4 flex items-center gap-2 text-sm text-muted">
        <span className="flex gap-2" aria-hidden="true">
          {steps.map((step, index) => <span key={step.title} className={`h-2 w-2 rounded-full ${index === current ? "bg-accent" : "bg-control"}`} />)}
        </span>
        <span>第 {current + 1} 步，共 3 步</span>
      </div>
      <ol aria-label="新手引导步骤" className="mt-4 grid grid-cols-1 gap-6 md:grid-cols-3">
        {steps.map((step, index) => (
          <li key={step.title} aria-current={index === current ? "step" : undefined} className="flex min-w-0 gap-3">
            <span aria-hidden="true" className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-sm font-semibold ${index === current ? "bg-accent text-accent-ink" : "bg-surface text-text"}`}>{index + 1}</span>
            <div className="flex min-w-0 flex-1 flex-col items-start">
              <h3 className="flex min-h-8 flex-wrap items-center gap-2 text-base font-semibold text-text">
                {step.title}
                {step.complete && <span className="inline-flex items-center gap-1 text-xs font-normal text-muted"><Check size={14} aria-hidden="true" />已完成</span>}
              </h3>
              <p className="mb-3 mt-1 text-sm text-muted">{step.description}</p>
              <Button variant={index === current ? "primary" : "secondary"} className="mt-auto min-h-11" onClick={step.action} disabled={index === 2 && current !== 2}>{step.title}</Button>
            </div>
          </li>
        ))}
      </ol>
      <div className="mt-4 flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs text-muted">{current === 2 ? "准备好了，点击「开始学习」完成引导。" : "完成前两步后，即可开始学习。"}</p>
        <Button variant="ghost" className="min-h-11" onClick={guide.finish}>不再提示</Button>
      </div>
    </section>
  );
}
