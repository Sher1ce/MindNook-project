import { useCallback, useEffect, useState } from "react";
import { api, archiveMarkdownUrl } from "../api/client";
import type { ArchiveJob, Subject } from "../api/types";
import { archiveActive, archiveDuration, archiveStatus } from "./ArchiveDialog";
import { Button } from "./Button";
import { Modal } from "./Modal";
import { Skeleton } from "./Skeleton";
import { useToast } from "./Toast";

export function ArchiveHistory({ subject, onClose, onView, onChanged }: {
  subject: Subject; onClose: () => void; onView: (job: ArchiveJob) => void; onChanged: (jobs: ArchiveJob[]) => void;
}) {
  const toast = useToast();
  const [jobs, setJobs] = useState<ArchiveJob[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [deleting, setDeleting] = useState<string | null>(null);
  const [revision, setRevision] = useState(0);
  const load = useCallback(() => setRevision((n) => n + 1), []);
  useEffect(() => {
    let active = true;
    setLoading(true); setError("");
    void api.listSubjectArchives(subject.id).then((data) => {
      if (active) { setJobs(data); onChanged(data); }
    }).catch((reason: unknown) => { if (active) setError(reason instanceof Error ? reason.message : "加载失败"); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [subject.id, revision, onChanged]);
  async function remove(job: ArchiveJob) {
    if (!window.confirm("确定删除这份归档？将同时删除生成的归档文档，原始资料保留。")) return;
    setDeleting(job.id);
    try { await api.deleteArchiveJob(job.id); load(); }
    catch (reason) { toast(reason); }
    finally { setDeleting(null); }
  }
  return <Modal title={`${subject.name} · 归档历史`} onClose={onClose}>
    {loading ? <Skeleton label="加载归档历史中…" /> : error ? <p role="alert" className="text-red-600">{error} <Button onClick={load}>重试</Button></p> : !jobs.length ?
      <p className="py-8 text-center text-slate-500">还没有归档，生成一份把整门课总结起来</p> : <>
        <p className="num mb-3 text-xs text-slate-500">显示最近最多 20 条任务；进行中的任务可点击查看进度。</p>
        <div className="overflow-x-auto"><table className="w-full text-left text-sm">
          <thead><tr className="border-b border-slate-200/70"><th className="p-2">时间</th><th className="p-2">状态</th><th className="p-2">文档数</th><th className="p-2">耗时</th><th className="p-2">操作</th></tr></thead>
          <tbody>{jobs.map((job) => <tr key={job.id} className="border-b border-slate-200/70">
            <td className="num p-2">{new Date(job.created_at).toLocaleString("zh-CN")}</td>
            <td className={`p-2 ${job.status === "failed" ? "text-red-600" : job.status === "ready" ? "text-green-700" : "text-indigo-600"}`}>{archiveStatus[job.status]}</td>
            <td className="num p-2">{job.doc_count}</td><td className="num p-2">{archiveDuration(job.elapsed_ms)}</td>
            <td className="p-2"><div className="flex flex-wrap gap-2">
              <Button variant="secondary" onClick={() => onView(job)}>查看</Button>
              {job.status === "ready" && <a className="py-2 text-indigo-700" href={archiveMarkdownUrl(job.id)} download>下载</a>}
              <Button variant="danger" disabled={archiveActive(job) || deleting !== null} title={archiveActive(job) ? "任务进行中，请完成后删除" : undefined} onClick={() => void remove(job)}>删除</Button>
            </div></td>
          </tr>)}</tbody>
        </table></div>
      </>}
  </Modal>;
}
