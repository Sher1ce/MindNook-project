import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, MoreHorizontal, Plus } from "lucide-react";
import { api } from "../api/client";
import type { Subject } from "../api/types";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { EmptyState } from "../components/EmptyState";
import { Spinner } from "../components/Spinner";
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
  const load = useCallback(async () => {
    setLoading(true);
    try {
      setSubjects(await api.listSubjects());
      setFailed(false);
    } catch (error) {
      toast(error);
      setFailed(true);
    } finally { setLoading(false); }
  }, [toast]);
  useEffect(() => { void load(); }, [load]);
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
        <div><h1>学科档案</h1><p className="mt-2 text-sm text-slate-500">把资料按课程归类，各类各练各的</p></div>
        <Button onClick={() => setEditor("new")}><Plus size={16} />新建学科</Button>
      </div>
      <Link to="/library?subject=none" className="mb-6 inline-flex items-center gap-3 rounded-xl border border-slate-200 bg-white px-5 py-3 text-sm hover:border-indigo-400">📂 未分类资料 <ArrowRight size={16} /></Link>
      {loading ? <div className="py-12 text-center"><Spinner /> 加载学科中…</div> : failed ? (
        <EmptyState title="学科加载失败" action={<Button onClick={() => void load()}>重试</Button>} />
      ) : !subjects.length ? (
        <EmptyState title="创建你的第一门学科" description="把课程资料放在一起，学习更有条理" action={<Button onClick={() => setEditor("new")}><Plus size={16} />新建学科</Button>} />
      ) : (
        <div className="grid grid-cols-1 gap-5 md:grid-cols-2 xl:grid-cols-3">
          {subjects.map((subject) => (
            <Card key={subject.id} className="relative flex min-w-0 flex-col transition hover:-translate-y-1 hover:border-indigo-400 hover:shadow-md">
              <Link to={`/library?subject=${encodeURIComponent(subject.id)}`} className="flex flex-1 flex-col rounded-lg">
                <span className="mb-4 text-4xl">{subject.icon}</span>
                <h2 className="break-words pr-8 text-lg font-semibold" style={{ color: subject.color }}>{subject.name}</h2>
                <p className="mb-5 mt-2 line-clamp-2 min-h-10 text-sm text-slate-500">{subject.description || "暂无描述"}</p>
                <div className="mt-auto flex flex-wrap items-center justify-between gap-2 text-xs text-slate-500">
                  <span>{subject.document_count} 份资料 · {subject.chunk_count} 个片段</span><span className="text-indigo-600">进入 →</span>
                </div>
              </Link>
              <div className="absolute right-3 top-3" onBlur={(event) => { if (!event.currentTarget.contains(event.relatedTarget)) setMenu(null); }} onKeyDown={(event) => { if (event.key === "Escape") setMenu(null); }}>
                <Button variant="secondary" className="!p-1" disabled={busy} aria-label={`${subject.name} 的操作`} aria-expanded={menu === subject.id} onClick={() => setMenu(menu === subject.id ? null : subject.id)}><MoreHorizontal size={18} /></Button>
                {menu === subject.id && <div className="absolute right-0 z-10 mt-1 w-36 rounded-lg border bg-white p-1 shadow-lg">
                  <button className="w-full rounded px-3 py-2 text-left text-sm hover:bg-slate-50" onClick={() => { setMenu(null); setEditor(subject); }}>重命名 / 编辑</button>
                  <button className="w-full rounded px-3 py-2 text-left text-sm text-red-600 hover:bg-red-50" onClick={() => void remove(subject)}>删除</button>
                </div>}
              </div>
            </Card>
          ))}
        </div>
      )}
      {editor && <SubjectModal subject={editor === "new" ? undefined : editor} onClose={() => setEditor(null)} onSaved={() => void load()} />}
    </>
  );
}
