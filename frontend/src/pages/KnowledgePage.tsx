import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, type KnowledgeSort } from "../api/client";
import type { KnowledgePoint, MasteryStatus, Subject } from "../api/types";
import { KnowledgeDetails } from "../components/KnowledgeDetails";
import { KnowledgeCard } from "../components/KnowledgeCard";
import { masteryStatuses, normalizeMasteryStatus } from "../components/MasteryStatusBadge";
import { PageHeader } from "../components/PageHeader";
import { Button } from "../components/Button";
import { EmptyState } from "../components/EmptyState";
import { Skeleton } from "../components/Skeleton";
import { useQuickAskRegister } from "../components/quickAsk/QuickAskContext";

export function KnowledgePage() {
  const [params, setParams] = useSearchParams();
  const subject = params.get("subject") ?? "";
  const kp = params.get("kp") ?? "";
  const [q, setQ] = useState("");
  const [sort, setSort] = useState<KnowledgeSort>("mastery");
  const [status, setStatus] = useState<MasteryStatus | "">("");
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [points, setPoints] = useState<KnowledgePoint[]>([]);
  const [chapterNames, setChapterNames] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const selectedSubject = subjects.find(s => s.id === subject);
  useQuickAskRegister(subject ? { page: "knowledge", subject_id: subject, label: selectedSubject?.name } : null);
  useEffect(() => {
    let active = true;
    setLoading(true); setError("");
    const timer = setTimeout(() => {
      // status 同时下发给后端（新契约）并在客户端再过滤一次，兼容尚未迁移的旧后端。
      void Promise.allSettled([
        api.listSubjects(),
        api.listKnowledgePoints(subject ? { q, subject_id: subject, sort, status: status || undefined } : {}),
      ]).then(([subjectResult, pointResult]) => {
        if (!active) return;
        setSubjects(subjectResult.status === "fulfilled" ? subjectResult.value : []);
        if (pointResult.status === "fulfilled") {
          setPoints(pointResult.value);
        } else {
          setPoints([]);
          const cause: unknown = pointResult.reason;
          setError(cause instanceof Error ? cause.message : "加载失败");
        }
        setLoading(false);
      });
    }, 200);
    return () => { active = false; clearTimeout(timer); };
  }, [subject, q, sort, status, retry]);
  useEffect(() => {
    let active = true;
    setChapterNames({});
    if (subject) void api.listChapters(subject).then(rows => { if (active) setChapterNames(Object.fromEntries(rows.map(c => [c.id, c.name]))); }).catch(() => {});
    return () => { active = false; };
  }, [subject, retry]);
  const groups = new Map<string, { name: string; points: KnowledgePoint[] }>();
  for (const point of points.filter(p => p.subject_id === subject && (!status || normalizeMasteryStatus(p.understanding_status) === status))) {
    const key = point.chapter_id || point.chapter_name || "";
    if (!groups.has(key)) groups.set(key, { name: point.chapter_name || chapterNames[key] || (key ? "章节" : "未分章节"), points: [] });
    groups.get(key)!.points.push(point);
  }
  const unassignedPoints = points.filter(p => !p.subject_id);
  const pageTitle = subject ? "知识点" : subjects.length ? "选择学科" : "全部知识点";

  function select(id?: string) {
    setParams(old => { const next = new URLSearchParams(old); if (id) next.set("kp", id); else next.delete("kp"); return next; });
  }
  function renderUnassignedSection(title: string, items: KnowledgePoint[], subtitle?: string) {
    if (!items.length) return null;
    return <section className={subjects.length ? "mt-8" : ""}>
      <h2 className="mb-3 text-lg font-medium">
        {title}
        {subtitle && <span className="ml-2 text-sm font-normal text-muted">· {subtitle}</span>}
        <span className="num ml-2 text-sm font-normal text-muted">· {items.length} 个</span>
      </h2>
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
        {items.map(point => <div key={point.id} className="flex flex-col gap-2">
          <KnowledgeCard point={point} onOpen={() => select(point.id)} />
          <Link to={`/?prompt=${encodeURIComponent(`请帮我学习「${point.name}」`)}`} className="inline-flex min-h-9 items-center self-start px-1 text-sm font-medium text-accent hover:underline">问 AI 学这个 →</Link>
        </div>)}
      </div>
    </section>;
  }
  return <>
    {subject && <nav aria-label="面包屑" className="mb-4 flex flex-wrap gap-2 text-sm text-muted"><Link to={`/subjects/${encodeURIComponent(subject)}`} className="text-accent">{selectedSubject?.name || "学科"}</Link><span>/</span><span>知识点</span></nav>}
    <PageHeader title={pageTitle} description={subject ? "理解本质，辨清易错点；有疑问随时问 AI" : "按学科查看知识点，或直接学习未归属学科的知识点"} secondaryActions={subject && <Link to="/knowledge" className="inline-flex min-h-11 items-center text-sm text-accent">切换学科</Link>} />
    {!subject && <div className="mb-5 flex flex-wrap gap-2"><Link to="/knowledge/heatmap" className="button-secondary inline-flex min-h-11 items-center rounded-control px-4 text-sm font-medium">掌握热力图</Link><Link to="/knowledge/heatmap?view=graph" className="button-secondary inline-flex min-h-11 items-center rounded-control px-4 text-sm font-medium">前置依赖图</Link></div>}
    {subject && <div className="mb-6 flex flex-wrap gap-3">
      <input aria-label="搜索知识点" className="min-w-0 basis-full sm:basis-0 sm:flex-1" placeholder="搜索知识点…" value={q} onChange={e => setQ(e.target.value)} />
      <select aria-label="掌握档位筛选" value={status} onChange={e => setStatus(e.target.value as MasteryStatus | "")}><option value="">全部档位</option>{masteryStatuses.map(s => <option key={s} value={s}>{s}</option>)}</select>
      <select aria-label="知识点排序" value={sort} onChange={e => setSort(e.target.value as KnowledgeSort)}><option value="mastery">掌握度</option><option value="importance">重要度</option><option value="recent">最近</option></select>
    </div>}
    {loading ? <Skeleton /> : error ? <EmptyState title="知识点加载失败" description={error} action={<Button onClick={() => setRetry(n => n + 1)}>重试</Button>} /> : !subject ? (
      subjects.length ? <>
        <div className="stagger-list grid gap-4 sm:grid-cols-2 xl:grid-cols-3">{subjects.map(s => { const items = points.filter(p => p.subject_id === s.id); const count = items.length; const avg = count ? Math.round(items.reduce((sum, p) => sum + (Number.isFinite(p.mastery) ? p.mastery : 0), 0) / count) : 0; const weak = items.filter(p => p.mastery < 50).length; return count ? <Link key={s.id} to={`/knowledge?subject=${encodeURIComponent(s.id)}`} className="b-card b-card-hover card-interactive flex min-w-0 flex-col gap-3 p-5"><h2 className="break-words text-lg font-semibold">{s.name}</h2><p className="num text-sm text-muted">{count} 个知识点{weak ? ` · ${weak} 个待加强` : " · 暂无薄弱项"}</p><div className="flex items-center gap-3"><progress aria-label={`${s.name}平均掌握度`} max={100} value={avg} className="h-2 min-w-0 flex-1 overflow-hidden rounded-full bg-line [&::-webkit-progress-bar]:bg-line [&::-webkit-progress-value]:bg-accent [&::-moz-progress-bar]:bg-accent" /><span className="num text-[13px] text-muted">{avg}%</span></div><span className="mt-auto text-sm font-medium text-accent">查看知识点 →</span></Link> : <div key={s.id} className="b-card flex min-w-0 flex-col gap-3 border-dashed p-5"><h2 className="break-words text-lg font-semibold">{s.name}</h2><p className="text-sm text-muted">还没有知识点，先从资料生成一批吧。</p><div className="mt-auto flex flex-wrap gap-2"><Link to={`/subjects/${encodeURIComponent(s.id)}`} className="button-secondary inline-flex min-h-11 items-center rounded-control px-4 text-sm font-medium">去生成</Link><Link to="/knowledge/heatmap" className="inline-flex min-h-11 items-center px-2 text-sm text-accent">掌握热力图</Link></div></div>; })}</div>
        {renderUnassignedSection("未归属学科", unassignedPoints)}
      </> : points.length ? renderUnassignedSection("全部知识点", points, unassignedPoints.length === points.length ? "未归属学科" : undefined) : kp ? null : <EmptyState title="还没有知识点" description="在首页向 AI 提问或上传资料后，会自动沉淀知识点。" action={<Link to={`/?prompt=${encodeURIComponent("帮我开始学习")}`} className="text-accent">问 AI 学这个</Link>} />
    ) : !groups.size ? (kp ? null : <EmptyState title={q || status ? "没有匹配的知识点" : "这门学科还没有知识点"} action={<Link to={`/subjects/${encodeURIComponent(subject)}`} className="text-accent">回学科工作台，从资料生成</Link>} />) : <div className="space-y-6">{[...groups.entries()].map(([key, group]) => <section key={key}>
      {(groups.size > 1 || key) && <h2 className="mb-3 text-lg font-medium">{group.name} <span className="num text-sm font-normal text-muted">· {group.points.length} 个</span></h2>}
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">{group.points.map(point => <KnowledgeCard key={point.id} point={point} onOpen={() => select(point.id)} />)}</div>
    </section>)}</div>}
    {kp && <KnowledgeDetails key={kp} id={kp} onClose={() => select()} />}
  </>;
}
