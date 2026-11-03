import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, FolderOpen, MoreHorizontal, Plus } from "lucide-react";
import { api } from "../api/client";
import type { ArchiveJob, Subject } from "../api/types";
import { ArchiveDialog, startOrResumeArchive } from "../components/ArchiveDialog";
import { ArchiveHistory } from "../components/ArchiveHistory";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { EmptyState } from "../components/EmptyState";
import { Skeleton } from "../components/Skeleton";
import { SubjectModal } from "../components/SubjectModal";
import { useToast } from "../components/Toast";

export function SubjectsPage() {
  const toast = useToast();
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const [editor, setEditor] = useState<Subject | "new" | null>(null);
  const [menu, setMenu] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [archiveCounts, setArchiveCounts] = useState<Record<string, number>>({});
  const [history, setHistory] = useState<Subject | null>(null);
  const [archiveJob, setArchiveJob] = useState<ArchiveJob | null>(null);
  const historyChanged = useCallback((jobs: ArchiveJob[]) => {
    if (history) setArchiveCounts((old) => ({ ...old, [history.id]: jobs.length }));
  }, [history]);
  const archiveChanged = useCallback((job: ArchiveJob) => {
    void api.listSubjectArchives(job.subject_id).then((jobs) => {
      setArchiveCounts((old) => ({ ...old, [job.subject_id]: jobs.length }));
    }).catch(toast);
    if (job.status === "ready") {
      void api.listSubjects().then(setSubjects).catch(toast);
    }
  }, [toast]);
  const load = useCallback(async () => {
    setLoading(true);
    try {
      const data = await api.listSubjects();
      setSubjects(data);
      const counts = await Promise.allSettled(data.map(async (subject) => ({ id: subject.id, count: (await api.listSubjectArchives(subject.id)).length })));
      setArchiveCounts(Object.fromEntries(counts.flatMap((result) => result.status === "fulfilled" ? [[result.value.id, result.value.count]] : [])));
      setFailed(false);
    } catch (error) {
      toast(error);
      setFailed(true);
    } finally { setLoading(false); }
  }, [toast]);
  useEffect(() => { void load(); }, [load]);
  async function startArchive(subject: Subject) {
    setMenu(null);
    if (!subject.document_count || busy) return;
    if (!window.confirm(`为“${subject.name}”生成学科归档？预计耗时 1–3 分钟，可离开页面，任务会在后台继续。`)) return;
    setBusy(true);
    try {
      const job = await startOrResumeArchive(subject.id, toast);
      setArchiveJob(job);
      archiveChanged(job);
    } catch (error) { toast(error); }
    finally { setBusy(false); }
  }
  async function remove(subject: Subject) {
    setMenu(null);
    if (!window.confirm(`确定删除学科“${subject.name}”？资料不会被删除，将移至未分类。`)) return;
    setBusy(true);
    try {
      await api.deleteSubject(subject.id);
      await load();
    } catch (error) { toast(error); }
    finally { setBusy(false); }
  }
  return (
    <>
      <div className="page-heading">
        <div><h1>学科档案</h1><p className="page-subtitle">把资料按课程归类，各类各练各的</p></div>
        <Button onClick={() => setEditor("new")}><Plus size={16} />新建学科</Button>
      </div>
      <Link to="/library?subject=none" className="mb-6 inline-flex items-center gap-3 rounded-xl border border-slate-200 bg-white px-5 py-3 text-sm hover:border-indigo-400"><FolderOpen size={16} aria-hidden="true" /> 未分类资料 <ArrowRight size={16} /></Link>
      {loading ? <Skeleton label="加载学科中…" rowClassName="h-48" /> : failed ? (
        <EmptyState title="学科加载失败" action={<Button onClick={() => void load()}>重试</Button>} />
      ) : !subjects.length ? (
        <EmptyState title="创建你的第一门学科" description="把课程资料放在一起，学习更有条理" action={<Button onClick={() => setEditor("new")}><Plus size={16} />新建学科</Button>} />
      ) : (
        <div className="grid grid-cols-1 gap-5 md:grid-cols-2 xl:grid-cols-3">
          {subjects.map((subject) => (
            <Card key={subject.id} interactive className="relative flex min-w-0 flex-col">
              <Link to={`/library?subject=${encodeURIComponent(subject.id)}`} className="flex flex-1 flex-col rounded-lg">
                <span className="mb-4 text-4xl">{subject.icon}</span>
                <h2 className="flex items-center gap-2 pr-8 text-lg font-semibold text-slate-900"><span aria-hidden="true" className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ backgroundColor: subject.color }} /><span className="min-w-0 break-words">{subject.name}</span></h2>
                <p className="mb-5 mt-2 line-clamp-2 min-h-10 text-sm text-slate-500">{subject.description || "暂无描述"}</p>
                <div className="mt-auto flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500">
                  <span className="num">{subject.document_count} 份资料 · {subject.chunk_count} 个片段</span><span className="text-indigo-600">进入 →</span>
                </div>
              </Link>
              <button className="num transition-[transform,background-color,border-color,color,opacity] duration-150 ease-out active:scale-[0.98] motion-reduce:transition-none motion-reduce:active:scale-100 disabled:active:scale-100 mt-3 self-start text-xs text-indigo-600 disabled:cursor-default disabled:text-slate-500" disabled={archiveCounts[subject.id] === 0} title="归档历史仅统计最近最多 20 条任务" onClick={() => setHistory(subject)}>
                {archiveCounts[subject.id] === undefined ? "归档数量加载失败，点击重试" : `${archiveCounts[subject.id]}${archiveCounts[subject.id] === 20 ? "+" : ""} 份归档`}
              </button>
              <div className="absolute right-3 top-3" onBlur={(event) => { if (!event.currentTarget.contains(event.relatedTarget)) setMenu(null); }} onKeyDown={(event) => { if (event.key === "Escape") setMenu(null); }}>
                <Button variant="secondary" className="!p-1" disabled={busy} aria-label={`${subject.name} 的操作`} aria-expanded={menu === subject.id} onClick={() => setMenu(menu === subject.id ? null : subject.id)}><MoreHorizontal size={18} /></Button>
                {menu === subject.id && <div className="absolute right-0 z-10 mt-1 w-36 rounded-lg bg-white p-1 shadow-float">
                  <button className="transition-[transform,background-color,border-color,color,opacity] duration-150 ease-out active:scale-[0.98] motion-reduce:transition-none motion-reduce:active:scale-100 disabled:active:scale-100 w-full rounded px-3 py-2 text-left text-sm hover:bg-slate-50 disabled:cursor-not-allowed disabled:text-slate-500" disabled={busy || subject.document_count === 0} title={subject.document_count === 0 ? "先上传资料" : undefined} onClick={() => void startArchive(subject)}>生成学科归档</button>
                  {subject.document_count === 0 && <p className="px-3 pb-1 text-xs text-slate-500">先上传资料</p>}
                  <button className="transition-[transform,background-color,border-color,color,opacity] duration-150 ease-out active:scale-[0.98] motion-reduce:transition-none motion-reduce:active:scale-100 disabled:active:scale-100 w-full rounded px-3 py-2 text-left text-sm hover:bg-slate-50" onClick={() => { setMenu(null); setHistory(subject); }}>归档历史</button>
                  <button className="transition-[transform,background-color,border-color,color,opacity] duration-150 ease-out active:scale-[0.98] motion-reduce:transition-none motion-reduce:active:scale-100 disabled:active:scale-100 w-full rounded px-3 py-2 text-left text-sm hover:bg-slate-50" onClick={() => { setMenu(null); setEditor(subject); }}>重命名 / 编辑</button>
                  <button className="transition-[transform,background-color,border-color,color,opacity] duration-150 ease-out active:scale-[0.98] motion-reduce:transition-none motion-reduce:active:scale-100 disabled:active:scale-100 w-full rounded px-3 py-2 text-left text-sm text-red-600 hover:bg-red-50" onClick={() => void remove(subject)}>删除</button>
                </div>}
              </div>
            </Card>
          ))}
        </div>
      )}
      {editor && <SubjectModal subject={editor === "new" ? undefined : editor} onClose={() => setEditor(null)} onSaved={() => void load()} />}
      {history && !archiveJob && <ArchiveHistory subject={history} onClose={() => setHistory(null)} onView={setArchiveJob} onChanged={historyChanged} />}
      {archiveJob && <ArchiveDialog key={archiveJob.id} initialJob={archiveJob} onClose={() => setArchiveJob(null)} onChanged={archiveChanged} />}
    </>
  );
}
