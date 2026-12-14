import { lazy, Suspense, useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import type { WritingReport as Report, WritingStats, WritingSubmission } from "../api/types";
import { EmptyState } from "./EmptyState";
import { Skeleton } from "./Skeleton";
import { Button } from "./Button";
import { useToast } from "./Toast";
import { WritingReport, writingBandColor, writingBandLabel, writingTypeNames } from "./WritingReport";
const WritingCompare = lazy(() => import("./WritingCompare").then(module => ({ default: module.WritingCompare })));

export function WritingHistory({ revision }: { revision: number }) {
  const toast = useToast();
  const [stats, setStats] = useState<WritingStats | null>(null);
  const [items, setItems] = useState<WritingSubmission[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const [expanded, setExpanded] = useState<string | null>(null);
  const [reports, setReports] = useState<Record<string, Report>>({});
  const [loadingReport, setLoadingReport] = useState<string | null>(null);
  const sequence = useRef(0);
  const [selectedTask, setSelectedTask] = useState<string | null>(null);
  const [taskItems, setTaskItems] = useState<WritingSubmission[]>([]);
  const [taskLoading, setTaskLoading] = useState(false);
  const [taskError, setTaskError] = useState("");
  const [compare, setCompare] = useState(false);
  const groups = new Map<string, WritingSubmission[]>();
  for (const item of items) {
    if (item.task_id) groups.set(item.task_id, [...(groups.get(item.task_id) ?? []), item]);
  }
  if (selectedTask && taskItems.length) groups.set(selectedTask, taskItems);
  const visibleItems = selectedTask ? taskItems : items;
  useEffect(() => {
    let active = true;
    setLoading(true); setError("");
    Promise.all([api.writingStats(), api.listWritingSubmissions(500)]).then(([totals, history]) => {
      if (active) { setStats(totals); setItems(history); }
    }).catch((err: unknown) => { if (active) { toast(err); setError(err instanceof Error ? err.message : "加载历史失败"); } })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [revision, retry, toast]);
  useEffect(() => {
    setCompare(false); setTaskItems([]); setTaskError("");
    if (!selectedTask) { setTaskLoading(false); return; }
    let active = true;
    setTaskLoading(true);
    api.listWritingSubmissions(500, selectedTask).then(history => {
      // Older backends may ignore task_id. Keep unrelated submissions out.
      if (active) setTaskItems(history.filter(item => item.task_id === selectedTask)
        .sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at) || b.id.localeCompare(a.id)));
    }).catch((err: unknown) => { if (active) { toast(err); setTaskError(err instanceof Error ? err.message : "题目历史加载失败"); } })
      .finally(() => { if (active) setTaskLoading(false); });
    return () => { active = false; };
  }, [selectedTask, revision, retry, toast]);
  useEffect(() => () => { ++sequence.current; }, []);
  async function toggle(key: string) {
    const token = ++sequence.current;
    setLoadingReport(null);
    if (expanded === key) { setExpanded(null); return; }
    setExpanded(key);
    if (reports[key]) return;
    setLoadingReport(key);
    try {
      const report = await api.getWritingSubmission(key);
      if (sequence.current === token) setReports(old => ({ ...old, [key]: report }));
    } catch (err) { if (sequence.current === token) { toast(err); setExpanded(null); } }
    finally { if (sequence.current === token) setLoadingReport(null); }
  }
  return <section aria-labelledby="writing-history-heading" className="space-y-4">
    <div className="flex flex-wrap items-center justify-between gap-3"><h2 id="writing-history-heading" className="text-lg font-semibold">历史与统计</h2><Button variant="secondary" busy={loading} onClick={() => setRetry(value => value + 1)}>刷新</Button></div>
    {loading && <Skeleton label="正在加载历史与统计…" />}
    {error ? <EmptyState title="写作历史加载失败" description={error} action={<Button variant="secondary" onClick={() => setRetry(value => value + 1)}>重试</Button>} /> : <>
      {stats && <><div className="grid grid-cols-2 gap-3 sm:grid-cols-5 [&>:last-child:nth-child(odd)]:col-span-2 sm:[&>:last-child:nth-child(odd)]:col-span-1">{[["总次数", stats.total], ["平均分 / 15", stats.avg_score == null ? "—" : stats.avg_score.toFixed(1)], ...Object.entries(writingTypeNames).map(([type, label]) => [label, stats.by_type[type as keyof typeof writingTypeNames] ?? 0])].map(([label, value]) => <div key={label} className="rounded-panel border border-line bg-ground p-4"><p className="text-[13px] text-muted">{label}</p><p className="num mt-2 text-xl font-semibold">{value}</p></div>)}</div>
        <div className="rounded-panel border border-line bg-ground p-4"><h3 className="mb-3 text-sm font-medium">最近 10 次分数趋势（15 分制）</h3>{stats.trend.length ? <div className="space-y-2">{stats.trend.slice(-10).map((point, index) => <div key={`${point.date}-${index}`} className="flex items-center gap-3 text-[13px]"><span className="num w-24 shrink-0 text-muted">{point.date}</span><div className="h-4 flex-1 overflow-hidden rounded bg-surface"><div className="h-full rounded bg-accent" style={{ width: `${Math.max(0, Math.min(100, point.score / 15 * 100))}%` }} /></div><span className="num w-12 text-right">{point.score} / 15</span></div>)}</div> : <p className="text-sm text-muted">完成首次批改后显示分数趋势</p>}</div></>}
      {!loading && items.length === 0 && <EmptyState title="还没有写作记录" description="完成一篇练习即可查看报告和统计" />}
      {selectedTask && <div className="space-y-3 rounded-panel border border-line bg-ground p-4">
        <div className="flex flex-wrap items-center justify-between gap-3"><p className="min-w-0 break-all text-sm">当前题目：{selectedTask}</p><Button variant="secondary" onClick={() => setSelectedTask(null)}>查看全部历史</Button></div>
        {taskLoading ? <Skeleton label="正在筛选同题提交…" /> : taskError ? <div role="alert" className="text-sm text-negative">{taskError}<Button variant="secondary" onClick={() => setRetry(n => n + 1)}>重试</Button></div> : <div className="flex flex-wrap items-center gap-3"><p className="text-sm text-muted">共 {taskItems.length} 次提交</p>{taskItems.length >= 2 && <Button variant="secondary" onClick={() => setCompare(true)}>对比最近两次</Button>}</div>}
      </div>}
      {(selectedTask ? taskItems.length : items.length) >= 500 && <p className="text-[13px] text-muted">当前显示最近 500 条记录；更早记录受接口数量上限限制。</p>}
      <div className="stagger-list space-y-3">{visibleItems.map(item => <div key={item.id} className="overflow-hidden border-b border-line bg-ground">
        <div className="space-y-2 px-4 pt-4"><p className="whitespace-pre-wrap break-words text-sm">{item.task_prompt || "未关联题目"}</p>{item.task_id && <p className="break-all text-[13px] text-muted">题目 ID：{item.task_id}</p>}
        {item.task_id && (groups.get(item.task_id)?.length ?? 0) >= 2 && <Button variant="secondary" className="!py-1 !text-[13px]" aria-pressed={selectedTask === item.task_id} onClick={() => { setSelectedTask(item.task_id!); setExpanded(null); }}>{groups.get(item.task_id)!.length} 次重写</Button>}</div>
        <button aria-expanded={expanded === item.id} aria-controls={`writing-history-${item.id}`} onClick={() => void toggle(item.id)} className="transition-[transform,background-color,border-color,color,opacity] duration-150 ease-out active:scale-[0.98] disabled:active:scale-100 flex w-full flex-wrap items-center gap-3 p-4 text-left text-sm hover:bg-surface"><span>{writingTypeNames[item.task_type]} · {item.level === "cet6" ? "CET-6" : "CET-4"}</span><strong className="num ml-auto w-16 shrink-0 text-right font-medium">{item.score} / 15</strong><span className={`rounded-full px-2 py-1 text-[13px] ${writingBandColor(item.band)}`}>{writingBandLabel(item.band)}</span><time className="num text-[13px] text-muted" dateTime={item.created_at}>{new Date(item.created_at).toLocaleString("zh-CN")}</time><span className="text-accent">{expanded === item.id ? "收起" : "展开报告"}</span></button>{expanded === item.id && <div id={`writing-history-${item.id}`} className="border-t border-line p-3">{loadingReport === item.id ? <Skeleton label="正在加载完整报告…" rowClassName="h-24" /> : reports[item.id] && <WritingReport report={reports[item.id]} />}</div>}</div>)}</div>
    </>}
    {compare && selectedTask && taskItems.length >= 2 && <Suspense fallback={<p role="status">正在打开重写对比…</p>}><WritingCompare items={taskItems} onClose={() => setCompare(false)} /></Suspense>}
  </section>;
}
