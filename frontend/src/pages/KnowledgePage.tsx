import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, type KnowledgeSort } from "../api/client";
import type { KnowledgePoint, MasteryStatus, MasterySubjectRow } from "../api/types";
import { KnowledgeDetails } from "../components/KnowledgeDetails";
import { KnowledgeCard } from "../components/KnowledgeCard";
import { masteryStatuses, normalizeMasteryStatus } from "../components/MasteryStatusBadge";
import { PageHeader } from "../components/PageHeader";
import { Button } from "../components/Button";
import { EmptyState } from "../components/EmptyState";
import { Skeleton } from "../components/Skeleton";
import { useQuickAskRegister } from "../components/quickAsk/QuickAskContext";
import { ConfirmActionDialog } from "../components/ConfirmActionDialog";
import { KnowledgeDeleteSummary, knowledgeDeleteRecords } from "../components/KnowledgeDeleteSummary";

const PAGE_SIZE = 100;

export function KnowledgePage() {
  const [params, setParams] = useSearchParams();
  const subject = params.get("subject") ?? "";
  const kp = params.get("kp") ?? "";
  const [q, setQ] = useState("");
  const [sort, setSort] = useState<KnowledgeSort>("mastery");
  const [status, setStatus] = useState<MasteryStatus | "">("");
  const [subjects, setSubjects] = useState<MasterySubjectRow[]>([]);
  const [points, setPoints] = useState<KnowledgePoint[]>([]);
  const [chapterNames, setChapterNames] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const [pageIndex, setPageIndex] = useState(0);
  const [hasNext, setHasNext] = useState(false);
  const [selected, setSelected] = useState<string[]>([]);
  const [pendingDelete, setPendingDelete] = useState<KnowledgePoint[]>([]);
  const assignedSubject = subject && subject !== "none" ? subject : "";
  const selectedSubject = subjects.find(s => s.subject_id === assignedSubject);
  useQuickAskRegister(assignedSubject ? { page: "knowledge", subject_id: assignedSubject, label: selectedSubject?.subject_name } : null);
  useEffect(() => {
    setPageIndex(0);
    setSelected([]);
  }, [subject, q, status, sort, retry]);
  useEffect(() => {
    let active = true;
    setLoading(true); setError("");
    const timer = setTimeout(() => {
      void Promise.allSettled([
        api.masteryOverview(),
        api.listKnowledgePoints({
          q, subject_id: subject || "none", sort, status: status || undefined,
          limit: PAGE_SIZE + 1, offset: pageIndex * PAGE_SIZE,
        }),
      ]).then(([subjectResult, pointResult]) => {
        if (!active) return;
        if (subjectResult.status === "fulfilled") setSubjects(subjectResult.value.subjects);
        if (pointResult.status === "fulfilled") {
          setPoints(pointResult.value.slice(0, PAGE_SIZE));
          setHasNext(pointResult.value.length > PAGE_SIZE);
        } else {
          setPoints([]);
          const cause: unknown = pointResult.reason;
          setError(cause instanceof Error ? cause.message : "加载失败");
        }
        setLoading(false);
      });
    }, 200);
    return () => { active = false; clearTimeout(timer); };
  }, [subject, q, sort, status, retry, pageIndex]);
  useEffect(() => {
    let active = true;
    setChapterNames({});
    if (assignedSubject) void api.listChapters(assignedSubject).then(rows => { if (active) setChapterNames(Object.fromEntries(rows.map(c => [c.id, c.name]))); }).catch(() => {});
    return () => { active = false; };
  }, [assignedSubject, retry]);
  const groups = new Map<string, { name: string; points: KnowledgePoint[] }>();
  const visiblePoints = points.filter(p => p.subject_id === (assignedSubject || null)
    && (!status || normalizeMasteryStatus(p.understanding_status) === status));
  for (const point of visiblePoints) {
    const key = point.chapter_id || point.chapter_ids?.[0] || point.chapter_name || "";
    if (!groups.has(key)) groups.set(key, { name: point.chapter_name || chapterNames[key] || (key ? "章节" : "未分章节"), points: [] });
    groups.get(key)!.points.push(point);
  }
  const chosen = visiblePoints.filter(point => selected.includes(point.id));
  const pageTitle = subject === "none" ? "未归属学科" : subject ? "知识点" : "选择学科";

  function select(id?: string) {
    setParams(old => { const next = new URLSearchParams(old); if (id) next.set("kp", id); else next.delete("kp"); return next; });
  }
  function renderPoint(point: KnowledgePoint) {
    return <div key={point.id} className="min-w-0">
      <KnowledgeCard point={point} onOpen={() => select(point.id)} />
      {subject && <label className="inline-flex min-h-11 cursor-pointer items-center gap-2 px-2 text-sm text-muted">
        <input type="checkbox" aria-label={`选择${point.name}`} checked={selected.includes(point.id)}
          onChange={event => setSelected(event.target.checked ? [...selected, point.id] : selected.filter(id => id !== point.id))} />
        选择
      </label>}
      {!subject && <Link to={`/?prompt=${encodeURIComponent(`请帮我学习「${point.name}」`)}`} className="inline-flex min-h-11 items-center px-1 text-sm font-medium text-accent hover:underline">问 AI 学这个 →</Link>}
    </div>;
  }
  function changePage(index: number) {
    setSelected([]);
    setPageIndex(index);
  }
  return <>
    {assignedSubject && <nav aria-label="面包屑" className="mb-4 flex flex-wrap gap-2 text-sm text-muted"><Link to={`/subjects/${encodeURIComponent(assignedSubject)}`} className="text-accent">{selectedSubject?.subject_name || "学科"}</Link><span>/</span><span>知识点</span></nav>}
    <PageHeader title={pageTitle} description={subject ? "按章节查看和管理知识点" : "按学科查看和管理知识点"} secondaryActions={subject && <Link to="/knowledge" className="inline-flex min-h-11 items-center text-sm text-accent">切换学科</Link>} />
    {!subject && <div className="mb-5 flex flex-wrap gap-2"><Link to="/knowledge/heatmap" className="button-secondary inline-flex min-h-11 items-center rounded-control px-4 text-sm font-medium">掌握热力图</Link><Link to="/knowledge/heatmap?view=graph" className="button-secondary inline-flex min-h-11 items-center rounded-control px-4 text-sm font-medium">前置依赖图</Link></div>}
    {subject && <div className="mb-6 flex flex-wrap gap-3">
      <input aria-label="搜索知识点" className="min-w-0 basis-full sm:basis-0 sm:flex-1" placeholder="搜索知识点…" value={q} onChange={e => setQ(e.target.value)} />
      <select aria-label="掌握档位筛选" value={status} onChange={e => setStatus(e.target.value as MasteryStatus | "")}><option value="">全部档位</option>{masteryStatuses.map(s => <option key={s} value={s}>{s}</option>)}</select>
      <select aria-label="知识点排序" value={sort} onChange={e => setSort(e.target.value as KnowledgeSort)}><option value="mastery">掌握度</option><option value="importance">重要度</option><option value="recent">最近</option></select>
    </div>}
    {loading ? <Skeleton /> : error ? <EmptyState title="知识点加载失败" description={error} action={<Button onClick={() => setRetry(n => n + 1)}>重试</Button>} /> : !subject && subjects.length ? (
      <div className="stagger-list grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {subjects.map(row => {
          const key = row.subject_id ?? "none";
          return <article key={key} className="b-card flex min-w-0 flex-col gap-3 p-5">
            <h2 className="break-words text-lg font-semibold">{row.subject_name}</h2>
            <p className="num text-sm text-muted">{row.total} 个知识点 · 已掌握 {row.mastered} 个</p>
            {row.total > 0
              ? <Link to={`/knowledge?subject=${encodeURIComponent(key)}`} className="inline-flex min-h-11 items-center self-start text-sm font-medium text-accent">管理知识点 →</Link>
              : <Link to={`/subjects/${encodeURIComponent(key)}`} className="inline-flex min-h-11 items-center self-start text-sm font-medium text-accent">学科设置 →</Link>}
          </article>;
        })}
      </div>
    ) : !groups.size ? (
      kp ? null : <EmptyState title={q || status ? "没有匹配的知识点" : "还没有知识点"}
        action={assignedSubject ? <Link to={`/subjects/${encodeURIComponent(assignedSubject)}`} className="text-accent">打开学科工作台</Link> : undefined} />
    ) : <div className="space-y-6">
      {subject && <div className="flex flex-wrap items-center gap-3" aria-label="批量管理知识点">
        <label className="inline-flex min-h-11 cursor-pointer items-center gap-2 text-sm">
          <input type="checkbox" checked={chosen.length === visiblePoints.length}
            onChange={event => setSelected(event.target.checked ? visiblePoints.map(point => point.id) : [])} />
          全选本页
        </label>
        <span role="status" className="text-sm text-muted">已选 {chosen.length} 个</span>
        <Button variant="danger" disabled={!chosen.length} onClick={() => setPendingDelete(chosen)}>删除所选</Button>
      </div>}
      {[...groups.entries()].map(([key, group]) => <section key={key}>
        <h2 className="mb-3 text-lg font-medium">{group.name} <span className="num text-sm font-normal text-muted">· {group.points.length} 个</span></h2>
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">{group.points.map(renderPoint)}</div>
      </section>)}
      {(pageIndex > 0 || hasNext) && <nav aria-label="知识点分页" className="flex flex-wrap items-center gap-3">
        <Button variant="secondary" disabled={pageIndex === 0} onClick={() => changePage(pageIndex - 1)}>上一页</Button>
        <span className="text-sm text-muted">第 {pageIndex + 1} 页</span>
        <Button variant="secondary" disabled={!hasNext} onClick={() => changePage(pageIndex + 1)}>下一页</Button>
      </nav>}
    </div>}
    {kp && <KnowledgeDetails key={kp} id={kp} onClose={() => select()} onDeleted={() => {
      select();
      setRetry(n => n + 1);
    }} />}
    {pendingDelete.length > 0 && <ConfirmActionDialog title="删除所选知识点"
      description={<KnowledgeDeleteSummary points={pendingDelete} />} confirmLabel="确认删除"
      onClose={() => setPendingDelete([])} onConfirm={async () => {
        const records = knowledgeDeleteRecords(pendingDelete);
        await api.deleteKnowledgePoints(records.map(record => record.id));
        setRetry(n => n + 1);
      }} />}
  </>;
}
