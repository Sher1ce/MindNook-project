import { EmptyState } from "./EmptyState";
import { useToast } from "./Toast";
import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { WritingReport, WritingSubmission } from "../api/types";
import { Button } from "./Button";
import { Modal } from "./Modal";
import { Skeleton } from "./Skeleton";
import { writingBandColor, writingBandLabel } from "./WritingReport";

export function WritingCompare({ items, onClose }: { items: WritingSubmission[]; onClose: () => void }) {
  const toast = useToast();
  const ordered = [...items].sort((a, b) => Date.parse(a.created_at) - Date.parse(b.created_at) || a.id.localeCompare(b.id));
  const previous = ordered.at(-2);
  const latest = ordered.at(-1);
  const previousId = previous?.id;
  const latestId = latest?.id;
  const [reports, setReports] = useState<[WritingReport, WritingReport] | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    if (previousId === undefined || latestId === undefined) return;
    let active = true;
    setLoading(true); setError(""); setReports(null);
    Promise.all([api.getWritingSubmission(previousId), api.getWritingSubmission(latestId)]).then(data => {
      if (active) setReports(data);
    }).catch((err: unknown) => { if (active) { toast(err); setError(err instanceof Error ? err.message : "报告加载失败"); } })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [previousId, latestId, retry, toast]);
  const before = reports?.[0].sentence_fixes ?? [];
  const after = reports?.[1].sentence_fixes ?? [];
  const beforeOriginals = new Set(before.map(fix => fix.original));
  const added = after.filter(fix => !beforeOriginals.has(fix.original));
  const latestContent = reports?.[1].content ?? "";
  const resolved = before.filter(fix => fix.original.trim() && !latestContent.includes(fix.original));
  const remaining = before.filter(fix => fix.original.trim() && latestContent.includes(fix.original));
  return <Modal title="同题重写对比" onClose={onClose}>
    <div className="space-y-6">
      <header className="space-y-2"><h3 className="font-semibold">题目原文</h3><p className="whitespace-pre-wrap break-words text-sm leading-7">{reports?.[1].task?.prompt || latest?.task_prompt || "未关联题目"}</p><p className="break-all text-[13px] text-muted">题目 ID：{latest?.task_id || "未关联题目"}</p></header>
      <section className="space-y-3" aria-label="同题分数趋势"><h3 className="font-semibold">分数趋势（按提交时间）</h3>{ordered.map((item, index) => <div key={item.id} className="space-y-1 text-[13px]">
        <div className="flex flex-wrap justify-between gap-2"><span>第 {index + 1} 次 · <span className={`rounded px-2 py-1 ${writingBandColor(item.band)}`}>{writingBandLabel(item.band)}</span></span><time dateTime={item.created_at}>{new Date(item.created_at).toLocaleString("zh-CN")}</time></div>
        <div className="flex items-center gap-3"><div className="h-4 flex-1 overflow-hidden rounded bg-surface"><div className="h-full bg-accent" style={{ width: `${Math.max(0, Math.min(100, item.score / 15 * 100))}%` }} /></div><span className="num w-16 shrink-0 text-right">{item.score} / 15</span></div>
      </div>)}</section>
      <section className="space-y-4"><h3 className="font-semibold">对比最近两次</h3>
        {loading && <Skeleton label="正在加载两次批改报告…" rowClassName="h-24" />}
        {error && <EmptyState title="对比报告加载失败" description={error} action={<Button variant="secondary" onClick={() => setRetry(value => value + 1)}>重试</Button>} />}
        {reports && <>
          <div className="grid gap-4 sm:grid-cols-2">{reports.map((report, index) => <article key={`${index}-${report.id}`} className="min-w-0 space-y-3 rounded-panel border border-line p-4">
            <h4 className="font-medium">{index === 0 ? "上次提交" : "本次提交"}</h4><p className="num text-right text-xl font-normal">{report.score} / {report.max_score ?? 15}</p><p className="text-sm"><span className={`rounded px-2 py-1 ${writingBandColor(report.band)}`}>{writingBandLabel(report.band)}</span></p><time className="block text-[13px] text-muted" dateTime={report.created_at}>{new Date(report.created_at).toLocaleString("zh-CN")}</time>
            <dl className="space-y-2 text-sm">{(report.dimensions ?? []).map((dimension, i) => <div key={`${dimension.name}-${i}`} className="flex justify-between gap-2"><dt className="break-words">{dimension.name}</dt><dd className="num shrink-0 text-right">{dimension.score} / {dimension.max}</dd></div>)}</dl>
            {!report.dimensions?.length && <p className="text-sm text-muted">暂无维度小分</p>}<p className="num text-right text-sm">逐句修改：{report.sentence_fixes?.length ?? 0} 条</p>
          </article>)}</div>
          <p className="text-[13px] text-muted">「已解决」表示该 original 原文文本已不在本次作文正文中，仍能找到的原文标为「仍存在」。</p>
          {([["新增", added], ["仍存在", remaining], ["已解决", resolved]] as const).map(([label, fixes]) => <section key={label} className="space-y-3"><h4 className="num font-medium">{label}（{fixes.length} 条）</h4>{fixes.length ? <ul className="space-y-3">{fixes.map((fix, index) => <li key={index} className="space-y-2 rounded-lg bg-surface p-4 text-sm"><p className="whitespace-pre-wrap break-words">{fix.original}</p><p className="break-words text-muted">问题：{fix.issue || "暂无说明"}</p><p className="whitespace-pre-wrap break-words">建议：{fix.suggestion || "暂无建议"}</p></li>)}</ul> : <p className="text-sm text-muted">无{label}修改项</p>}</section>)}
        </>}
      </section>
    </div>
  </Modal>;
}
