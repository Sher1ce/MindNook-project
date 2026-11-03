import { useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import type { WritingReport as Report, WritingStats, WritingSubmission } from "../api/types";
import { Skeleton } from "./Skeleton";
import { Button } from "./Button";
import { useToast } from "./Toast";
import { WritingReport, writingBandColor, writingBandLabel, writingTypeNames } from "./WritingReport";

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
  useEffect(() => {
    let active = true;
    setLoading(true); setError("");
    Promise.all([api.writingStats(), api.listWritingSubmissions()]).then(([totals, history]) => {
      if (active) { setStats(totals); setItems(history); }
    }).catch((err: unknown) => { if (active) setError(err instanceof Error ? err.message : "加载历史失败"); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [revision, retry]);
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
        <div className="rounded-xl border bg-white p-4"><h3 className="mb-3 text-sm font-medium">最近 10 次分数趋势（15 分制）</h3>{stats.trend.length ? <div className="space-y-2">{stats.trend.slice(-10).map((point, index) => <div key={`${point.date}-${index}`} className="flex items-center gap-3 text-xs"><span className="num w-24 shrink-0 text-slate-500">{point.date}</span><div className="h-4 flex-1 overflow-hidden rounded bg-slate-100"><div className="h-full rounded bg-indigo-400" style={{ width: `${Math.max(0, Math.min(100, point.score / 15 * 100))}%` }} /></div><span className="num w-12 text-right">{point.score} / 15</span></div>)}</div> : <p className="text-sm text-slate-500">完成首次批改后显示分数趋势</p>}</div></>}
      {!loading && items.length === 0 && <p className="rounded-card bg-slate-100/60 p-6 text-center text-sm text-slate-500">还没有写作记录，完成一篇练习即可查看报告和统计。</p>}
      <div className="space-y-3">{items.map(item => <div key={item.id} className="overflow-hidden border-b border-slate-200/70 bg-white"><button aria-expanded={expanded === item.id} aria-controls={`writing-history-${item.id}`} onClick={() => void toggle(item.id)} className="transition-[transform,background-color,border-color,color,opacity] duration-150 ease-out active:scale-[0.98] motion-reduce:transition-none motion-reduce:active:scale-100 disabled:active:scale-100 flex w-full flex-wrap items-center gap-3 p-4 text-left text-sm hover:bg-slate-50"><span>{writingTypeNames[item.task_type]} · {item.level === "cet6" ? "CET-6" : "CET-4"}</span><strong className="num">{item.score} / 15</strong><span className={`rounded-full px-2 py-1 text-xs ${writingBandColor(item.band)}`}>{writingBandLabel(item.band)}</span><time className="num text-xs text-slate-500" dateTime={item.created_at}>{new Date(item.created_at).toLocaleString("zh-CN")}</time><span className="ml-auto text-indigo-600">{expanded === item.id ? "收起" : "展开报告"}</span></button>{expanded === item.id && <div id={`writing-history-${item.id}`} className="border-t border-slate-200/70 p-3">{loadingReport === item.id ? <Skeleton label="正在加载完整报告…" rowClassName="h-24" /> : reports[item.id] && <WritingReport report={reports[item.id]} />}</div>}</div>)}</div>
    </>}
  </section>;
}
