import { lazy, Suspense, useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import type { WritingReport as Report, WritingStats, WritingSubmission } from "../api/types";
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
    }).catch((err: unknown) => { if (active) setError(err instanceof Error ? err.message : "加载历史失败"); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [revision, retry]);
  useEffect(() => {
    setCompare(false); setTaskItems([]); setTaskError("");
    if (!selectedTask) { setTaskLoading(false); return; }
    let active = true;
    setTaskLoading(true);
    api.listWritingSubmissions(500, selectedTask).then(history => {
      // Older backends may ignore task_id. Keep unrelated submissions out.
      if (active) setTaskItems(history.filter(item => item.task_id === selectedTask)
        .sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at) || b.id.localeCompare(a.id)));
    }).catch((err: unknown) => { if (active) setTaskError(err instanceof Error ? err.message : "题目历史加载失败"); })
      .finally(() => { if (active) setTaskLoading(false); });
    return () => { active = false; };
  }, [selectedTask, revision, retry]);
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
    {error ? <div role="alert" className="rounded-lg bg-red-50 p-4 text-sm text-red-700">{error}<Button variant="secondary" onClick={() => setRetry(value => value + 1)} className="ml-3">重试</Button></div> : <>
      {stats && <><div className="grid grid-cols-2 gap-3 sm:grid-cols-5">{[["总次数", stats.total], ["平均分 / 15", stats.avg_score == null ? "—" : stats.avg_score.toFixed(1)], ...Object.entries(writingTypeNames).map(([type, label]) => [label, stats.by_type[type as keyof typeof writingTypeNames] ?? 0])].map(([label, value]) => <div key={label} className="rounded-xl border bg-white p-4"><p className="text-xs text-slate-500">{label}</p><p className="num mt-2 text-xl font-semibold">{value}</p></div>)}</div>
        <div className="rounded-xl border bg-white p-4"><h3 className="mb-3 text-sm font-medium">最近 10 次分数趋势（15 分制）</h3>{stats.trend.length ? <div className="space-y-2">{stats.trend.slice(-10).map((point, index) => <div key={`${point.date}-${index}`} className="flex items-center gap-3 text-xs"><span className="num w-24 shrink-0 text-slate-500">{point.date}</span><div className="h-4 flex-1 overflow-hidden rounded bg-slate-100"><div className="h-full rounded bg-slate-500" style={{ width: `${Math.max(0, Math.min(100, point.score / 15 * 100))}%` }} /></div><span className="num w-12 text-right">{point.score} / 15</span></div>)}</div> : <p className="text-sm text-slate-500">完成首次批改后显示分数趋势</p>}</div></>}
      {!loading && items.length === 0 && <p className="rounded-card bg-slate-100/60 p-6 text-center text-sm text-slate-500">还没有写作记录，完成一篇练习即可查看报告和统计。</p>}
      {selectedTask && <div className="space-y-3 rounded-xl border border-slate-200 bg-white p-4">
        <div className="flex flex-wrap items-center justify-between gap-3"><p className="min-w-0 break-all text-sm">当前题目：{selectedTask}</p><Button variant="secondary" onClick={() => setSelectedTask(null)}>查看全部历史</Button></div>
        {taskLoading ? <Skeleton label="正在筛选同题提交…" /> : taskError ? <div role="alert" className="text-sm text-red-700">{taskError}<Button variant="secondary" onClick={() => setRetry(n => n + 1)}>重试</Button></div> : <div className="flex flex-wrap items-center gap-3"><p className="text-sm text-slate-500">共 {taskItems.length} 次提交</p>{taskItems.length >= 2 && <Button onClick={() => setCompare(true)}>对比最近两次</Button>}</div>}
      </div>}
      {(selectedTask ? taskItems.length : items.length) >= 500 && <p className="text-xs text-slate-500">当前显示最近 500 条记录；更早记录受接口数量上限限制。</p>}
      <div className="space-y-3">{visibleItems.map(item => <div key={item.id} className="overflow-hidden border-b border-slate-200/70 bg-white">
        <div className="space-y-2 px-4 pt-4"><p className="whitespace-pre-wrap break-words text-sm">{item.task_prompt || "未关联题目"}</p>{item.task_id && <p className="break-all text-xs text-slate-500">题目 ID：{item.task_id}</p>}
        {item.task_id && (groups.get(item.task_id)?.length ?? 0) >= 2 && <Button variant="secondary" className="!py-1 !text-xs" aria-pressed={selectedTask === item.task_id} onClick={() => { setSelectedTask(item.task_id!); setExpanded(null); }}>{groups.get(item.task_id)!.length} 次重写</Button>}</div>
        <button aria-expanded={expanded === item.id} aria-controls={`writing-history-${item.id}`} onClick={() => void toggle(item.id)} className="transition-[transform,background-color,border-color,color,opacity] duration-150 ease-out active:scale-[0.98] motion-reduce:transition-none motion-reduce:active:scale-100 disabled:active:scale-100 flex w-full flex-wrap items-center gap-3 p-4 text-left text-sm hover:bg-slate-50"><span>{writingTypeNames[item.task_type]} · {item.level === "cet6" ? "CET-6" : "CET-4"}</span><strong className="num">{item.score} / 15</strong><span className={`rounded-full px-2 py-1 text-xs ${writingBandColor(item.band)}`}>{writingBandLabel(item.band)}</span><time className="num text-xs text-slate-500" dateTime={item.created_at}>{new Date(item.created_at).toLocaleString("zh-CN")}</time><span className="ml-auto text-indigo-600">{expanded === item.id ? "收起" : "展开报告"}</span></button>{expanded === item.id && <div id={`writing-history-${item.id}`} className="border-t border-slate-200/70 p-3">{loadingReport === item.id ? <Skeleton label="正在加载完整报告…" rowClassName="h-24" /> : reports[item.id] && <WritingReport report={reports[item.id]} />}</div>}</div>)}</div>
    </>}
    {compare && selectedTask && taskItems.length >= 2 && <Suspense fallback={<p role="status">正在打开重写对比…</p>}><WritingCompare items={taskItems} onClose={() => setCompare(false)} /></Suspense>}
  </section>;
}
