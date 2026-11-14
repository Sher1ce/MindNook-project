import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { TodaySummary, TodayTask } from "../api/types";
import { Button } from "../components/Button";
import { EmptyState } from "../components/EmptyState";
import { KnowledgeDetails } from "../components/KnowledgeDetails";
import { PageHeader } from "../components/PageHeader";
import { PageTabs } from "../components/PageTabs";
import { CramPage } from "./CramPage";
import { Skeleton } from "../components/Skeleton";
import { WordPractice } from "../components/WordPractice";
import { ReviewPage } from "./ReviewPage";
import { DailyPlanPanel } from "../components/DailyPlanPanel";
import { useQuickAskRegister } from "../components/quickAsk/QuickAskContext";
import { DailyPlanProvider } from "../hooks/useDailyPlan";
import { r7PlanEnabled } from "../utils/r7";

type Task = TodayTask & { kind: "review" | "word" | "knowledge" };
const unchanged = () => {};

/** R7：收缩为统一计划的兼容容器；开关关闭时沿用旧串行队列。 */
export function TodayPage({ embedded = false }: { embedded?: boolean }) {
  if (r7PlanEnabled) {
    if (embedded) return <DailyPlanPanel />;
    return (
      <DailyPlanProvider>
        <PageHeader title="今日任务" description="统一计划依次复习错题、练习单词，再回顾薄弱知识点" secondaryActions={<Link to="/library" className="button-secondary inline-flex min-h-11 items-center rounded-control px-4 py-2 text-sm">返回资料库</Link>} />
        <DailyPlanPanel />
      </DailyPlanProvider>
    );
  }
  return <LegacyTodayPage embedded={embedded} />;
}

function LegacyTodayPage({ embedded }: { embedded: boolean }) {
  if (embedded) return <TodayTasksContent />;
  return <>
    <PageHeader title="今日任务" description="依次复习错题、练习单词，再回顾薄弱知识点" secondaryActions={<Link to="/library" className="button-secondary inline-flex min-h-11 items-center rounded-control px-4 py-2 text-sm">返回资料库</Link>} />
    <PageTabs id="today" label="任务视图" tabs={[
      { value: "tasks", label: "今日任务", content: <TodayTasksContent /> },
      { value: "cram", label: "救急", content: <CramPage embedded /> },
    ]} />
  </>;
}

function TodayTasksContent() {
  const [summary, setSummary] = useState<TodaySummary | null>(null);
  const [tasks, setTasks] = useState<Task[]>([]);
  const [index, setIndex] = useState(0);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  const [detailsOpen, setDetailsOpen] = useState(true);
  useEffect(() => {
    let active = true;
    setError("");
    void api.today().then((data) => {
      if (!active) return;
      setSummary(data);
      setTasks([
        ...data.reviews.items.map((item) => ({ ...item, kind: "review" as const })),
        ...data.words.items.map((item) => ({ ...item, kind: "word" as const })),
        ...data.knowledge_points.items.map((item) => ({ ...item, kind: "knowledge" as const })),
      ]);
      setIndex(0);
    }).catch((cause: unknown) => { if (active) setError(cause instanceof Error ? cause.message : "请稍后重试"); });
    return () => { active = false; };
  }, [revision]);
  const task = tasks[index];
  useQuickAskRegister(task?.kind === "knowledge" ? { knowledge_point_id: task.id, label: task.title } : null);
  function advance() {
    setIndex((value) => value + 1);
    setDetailsOpen(true);
  }
  return <>
    {error ? <EmptyState title="今日任务加载失败" description={error} action={<Button onClick={() => setRevision((value) => value + 1)}>重试</Button>} />
      : !summary ? <Skeleton />
      : !task ? <EmptyState title={tasks.length || summary.completed ? "今日任务已全部完成" : "今天没有到期任务"} description={tasks.length ? `已完成 ${tasks.length} 项，今天辛苦了。` : "可以按自己的节奏继续学习。"} action={<Link to="/library" className="text-accent underline">返回资料库</Link>} />
      : <>
        <p role="status" className="num mb-6 text-sm text-muted">已完成 {index} / {tasks.length} 项 · 当前为{task.kind === "review" ? "错题复习" : task.kind === "word" ? "单词练习" : "知识点回顾"}</p>
        {task.kind === "review" && <ReviewPage key={task.id} itemId={task.id} onCompleted={advance} />}
        {task.kind === "word" && <WordPractice key={task.id} word={task.id} onChanged={unchanged} onCompleted={advance} />}
        {task.kind === "knowledge" && <section>
          <h2 className="mb-4 break-words text-lg font-medium">{task.title}</h2>
          <Button variant="secondary" onClick={() => setDetailsOpen(true)}>打开知识点详情</Button>
          {detailsOpen && <KnowledgeDetails key={task.id} id={task.id} onClose={() => setDetailsOpen(false)} onReviewed={async () => { await api.completeTodayKnowledge(task.id); advance(); }} />}
        </section>}
      </>}
  </>;
}
