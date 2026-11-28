import { useEffect, useRef, useState } from "react";
import { api, ApiError, archiveMarkdownUrl } from "../api/client";
import type { ArchiveJob } from "../api/types";
import { Button } from "./Button";
import { MarkdownAnswer } from "./MarkdownAnswer";
import { Modal } from "./Modal";
import { useToast } from "./Toast";

export const archiveActive = (job: Pick<ArchiveJob, "status">) => job.status === "queued" || job.status === "running";
export const archiveStatus = { queued: "排队中", running: "归档中", ready: "归档完成", failed: "归档失败" };
export const archiveDuration = (ms: number) => `${Math.floor(Math.max(0, ms) / 60000)} 分 ${Math.floor(Math.max(0, ms) / 1000) % 60} 秒`;
const elapsedTime = (job: ArchiveJob) => archiveActive(job)
  ? Math.max(job.elapsed_ms, Number.isFinite(Date.parse(job.created_at)) ? Date.now() - Date.parse(job.created_at) : 0)
  : job.elapsed_ms;

// Starting and retrying share the same conflict recovery path.
export async function startOrResumeArchive(subjectId: string, notify: (message: string) => void) {
  try { return await api.startSubjectArchive(subjectId); }
  catch (error) {
    if (!(error instanceof ApiError) || error.status !== 409) throw error;
    notify("该学科已有任务在进行中");
    const jobs = await api.listSubjectArchives(subjectId);
    const existing = jobs.filter(archiveActive).sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at))[0];
    if (!existing) throw new Error("进行中的任务已结束，请打开归档历史查看或重新生成。");
    return existing;
  }
}

export function ArchiveDialog({ initialJob, onClose, onChanged }: {
  initialJob: ArchiveJob; onClose: () => void; onChanged: (job: ArchiveJob) => void;
}) {
  const toast = useToast();
  const [job, setJob] = useState(initialJob);
  const [pollError, setPollError] = useState("");
  const [retrying, setRetrying] = useState(false);
  const [markdown, setMarkdown] = useState<string | null>(null);
  const [reading, setReading] = useState(false);
  const [readError, setReadError] = useState("");
  const [elapsed, setElapsed] = useState(() => elapsedTime(initialJob));
  const changed = useRef(onChanged);
  changed.current = onChanged;
  const mounted = useRef(false);
  const markdownController = useRef<AbortController | null>(null);
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; markdownController.current?.abort(); };
  }, []);
  useEffect(() => {
    setElapsed(elapsedTime(job));
    if (!archiveActive(job)) return;
    const timer = setInterval(() => setElapsed(elapsedTime(job)), 1000);
    return () => clearInterval(timer);
  }, [job]);
  const { id: jobId, status: jobStatus } = job;
  useEffect(() => {
    if (!archiveActive({ status: jobStatus })) return;
    let active = true;
    let pending = false;
    const timer = setInterval(() => void poll(), 1500);
    async function poll() {
      if (pending) return;
      pending = true;
      try {
        const next = await api.getArchiveJob(jobId);
        if (!active) return;
        setJob(next); setPollError("");
        if (!archiveActive(next)) { clearInterval(timer); changed.current(next); }
      } catch (error) {
        if (active) setPollError(error instanceof Error ? error.message : "进度获取失败，将自动重试");
      } finally { pending = false; }
    }
    return () => { active = false; clearInterval(timer); };
  }, [jobId, jobStatus]);
  async function retry() {
    setRetrying(true);
    try {
      const next = await startOrResumeArchive(job.subject_id, toast);
      if (!mounted.current) return;
      setJob(next); setPollError(""); setMarkdown(null); setReadError(""); changed.current(next);
    } catch (error) { if (mounted.current) toast(error); }
    finally { if (mounted.current) setRetrying(false); }
  }
  async function view() {
    setReading(true); setReadError("");
    const controller = new AbortController();
    markdownController.current = controller;
    try {
      const response = await fetch(archiveMarkdownUrl(job.id), { signal: controller.signal });
      if (!response.ok) throw new Error(`归档内容加载失败（${response.status}）`);
      const content = await response.text();
      if (mounted.current) setMarkdown(content);
    } catch (error) { if (mounted.current) setReadError(error instanceof Error ? error.message : "加载失败"); }
    finally { if (mounted.current) setReading(false); }
  }
  const progress = job.status === "ready" ? 100 : Math.min(100, Math.max(0, job.progress));
  return <Modal title={`${job.subject_name} · 学科归档`} onClose={onClose}>
    <div className="space-y-4">
      <p role="status" className={job.status === "ready" ? "num font-semibold text-positive" : "num font-semibold"}>{archiveStatus[job.status]} · {progress}%</p>
      <div role="progressbar" aria-label="归档进度" aria-valuenow={progress} aria-valuemin={0} aria-valuemax={100} className="h-2 overflow-hidden rounded bg-surface">
        <div className={`h-full transition-colors duration-150 ease-out ${job.status === "ready" ? "bg-positive" : job.status === "failed" ? "bg-negative" : "bg-control"}`} style={{ width: `${progress}%` }} />
      </div>
      <p className="break-words text-sm">{job.stage || archiveStatus[job.status]}</p>
      <p className="num text-sm text-muted">{job.doc_count} 份文档 · {job.chunk_count} 个片段 · 已用时 {archiveDuration(elapsed)}</p>
      {archiveActive(job) && <p className="text-[13px] text-muted">可关闭弹窗或离开页面，稍后从归档历史查看进度。</p>}
      {pollError && <p role="alert" className="num text-sm text-negative">{pollError}；每 1.5 秒自动重试。</p>}
      {job.status === "failed" && <p role="alert" className="break-words rounded-row bg-surface p-3 text-sm text-muted">{job.error || "归档失败，请重试。"}</p>}
      <div className="flex flex-wrap justify-end gap-2">
        {job.status === "failed" && <Button busy={retrying} onClick={() => void retry()}>重试</Button>}
        {job.status === "ready" && <>
          <Button busy={reading} onClick={() => void view()}>查看归档</Button>
          <a className="rounded-lg border px-3 py-2 text-sm text-accent" href={archiveMarkdownUrl(job.id)} download>下载 .md</a>
        </>}
        <Button variant="secondary" onClick={onClose}>关闭</Button>
      </div>
      {readError && <p role="alert" className="text-sm text-negative">{readError}，可点击“查看归档”重试。</p>}
      {markdown !== null && <div className="border-t border-line pt-4"><MarkdownAnswer content={markdown} /></div>}
    </div>
  </Modal>;
}
