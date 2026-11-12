import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { ArrowUpRight } from "lucide-react";
import { api } from "../api/client";
import type { MasteryMap, MasteryMapPoint, MasteryMapSubject, Subject, UnderstandingStatus } from "../api/types";
import { Button } from "../components/Button";
import { EmptyState } from "../components/EmptyState";
import { PageHeader } from "../components/PageHeader";
import { Skeleton } from "../components/Skeleton";

const levels: UnderstandingStatus[] = ["未接触", "初步理解", "掌握中", "基本掌握", "熟练掌握"];
const heatColors = [
  "var(--active)",
  "color-mix(in srgb, var(--accent) 20%, var(--ground))",
  "color-mix(in srgb, var(--accent) 40%, var(--ground))",
  "color-mix(in srgb, var(--accent) 58%, var(--ground))",
  "var(--accent)",
];
const pointUrl = (point: MasteryMapPoint) => `/knowledge?${new URLSearchParams({
  subject: point.subject_id ?? "none", kp: point.id,
})}`;

function SubjectHeatmap({ subject, points }: { subject: MasteryMapSubject; points: MasteryMapPoint[] }) {
  const [selectedId, setSelectedId] = useState<string>();
  const [previewId, setPreviewId] = useState<string>();
  const active = points.find(point => point.id === (previewId ?? selectedId));
  const mastered = subject.levels["基本掌握"] + subject.levels["熟练掌握"];

  return <section className="min-w-0 rounded-panel border border-line bg-ground p-4 sm:p-5" aria-label={`${subject.name}掌握热力图`}>
    <header className="mb-4 flex flex-wrap items-baseline justify-between gap-2">
      <h3 className="min-w-0 break-words text-base font-medium">{subject.name}</h3>
      <p className="num text-[13px] text-muted">{subject.total} 个知识点 · 已掌握 {mastered} 个</p>
    </header>
    {points.length ? <>
      <div className="grid gap-2" style={{ gridTemplateColumns: "repeat(auto-fill, minmax(44px, 1fr))" }} onMouseLeave={() => setPreviewId(undefined)}>
        {points.map(point => <button
          key={point.id}
          type="button"
          aria-label={`${point.name}，${point.status}，错题 ${point.wrong_count} 次`}
          aria-pressed={selectedId === point.id}
          title={`${point.name} · ${point.status} · 错题 ${point.wrong_count} 次`}
          onMouseEnter={() => setPreviewId(point.id)}
          onFocus={() => setPreviewId(point.id)}
          onBlur={() => setPreviewId(undefined)}
          onClick={() => { setSelectedId(point.id); setPreviewId(undefined); }}
          className="num aspect-square min-h-11 min-w-11 rounded-row border border-control text-sm outline-offset-2 hover:outline hover:outline-2 hover:outline-accent focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent aria-pressed:outline aria-pressed:outline-2 aria-pressed:outline-accent"
          style={{ background: heatColors[point.heat], color: point.heat === 4 ? "var(--accent-ink)" : "var(--text)" }}
        >{point.heat}</button>)}
      </div>
      <div className="mt-4 min-h-[88px] border-t border-line pt-3 text-[13px]" aria-live="polite" aria-atomic="true">
        {active ? <>
          <div className="flex flex-wrap items-center justify-between gap-x-3">
            <span className="min-w-0 break-words font-medium">{active.name}</span>
            <Link className="inline-flex min-h-11 shrink-0 items-center gap-1 text-accent underline underline-offset-4" to={pointUrl(active)}>查看知识点<ArrowUpRight size={14} aria-hidden="true" /></Link>
          </div>
          <p className="break-words text-muted">{active.status} · 错题 {active.wrong_count} 次 · 作答证据 {active.evidence_count} 条</p>
          {active.last_activity_at && <p className="mt-1 text-muted">最近活动：{new Date(active.last_activity_at).toLocaleString("zh-CN")}</p>}
        </> : <p className="text-muted">悬停、聚焦或点击一个方格，查看知识点与作答记录。</p>}
      </div>
    </> : <p className="py-4 text-sm text-muted">这门学科还没有知识点，学习资料后会在这里显示。</p>}
  </section>;
}

export default function KnowledgeHeatmapPage() {
  const [params, setParams] = useSearchParams();
  const subjectId = params.get("subject") || "";
  const [data, setData] = useState<MasteryMap | null>(null);
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError("");
    setData(null);
    Promise.all([api.getMasteryMap(subjectId || undefined), api.listSubjects()])
      .then(([map, rows]) => { if (active) { setData(map); setSubjects(rows); } })
      .catch((cause: unknown) => { if (active) setError(cause instanceof Error ? cause.message : "请稍后重试。"); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [subjectId, retry]);

  const groups = useMemo(() => {
    const grouped = new Map<string | null, MasteryMapPoint[]>();
    for (const point of data?.points ?? []) {
      const points = grouped.get(point.subject_id) ?? [];
      points.push(point);
      grouped.set(point.subject_id, points);
    }
    return grouped;
  }, [data]);
  const pointsById = useMemo(() => new Map(data?.points.map(point => [point.id, point]) ?? []), [data]);

  return <div className="min-w-0 space-y-6">
    <PageHeader title="知识点掌握热力图" description="按学科看清学习进度，找到下一次复习的重点。" secondaryActions={
      <label className="flex min-w-0 flex-wrap items-center gap-2 text-sm text-muted">
        学科
        <select aria-label="筛选学科" className="min-h-11 max-w-[220px]" value={subjectId} onChange={event => {
          const next = new URLSearchParams(params);
          if (event.target.value) next.set("subject", event.target.value); else next.delete("subject");
          setParams(next);
        }}>
          <option value="">全部学科</option>
          {subjectId && !subjects.some(subject => subject.id === subjectId) && <option value={subjectId}>当前学科</option>}
          {subjects.map(subject => <option key={subject.id} value={subject.id}>{subject.name}</option>)}
        </select>
      </label>
    } />
    {loading ? <Skeleton rows={4} label="正在加载掌握热力图" /> : error ?
      <EmptyState title="掌握热力图加载失败" description={error} action={<Button className="min-h-11" onClick={() => setRetry(value => value + 1)}>重新加载</Button>} /> : data && <>
        <dl className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-5" aria-label="掌握情况统计">
          {([
            ["知识点总数", data.summary.total.toLocaleString("zh-CN"), "当前学科范围"],
            ["已掌握", data.summary.mastered.toLocaleString("zh-CN"), "基本掌握与熟练掌握"],
            ["学习中", data.summary.learning.toLocaleString("zh-CN"), "初步理解与掌握中"],
            ["未接触", data.summary.untouched.toLocaleString("zh-CN"), "还没有形成掌握证据"],
            ["近 7 天正确率", data.summary.accuracy_7d === null ? "—" : `${data.summary.accuracy_7d}%`, "按近 7 天已判分证据统计"],
          ] as const).map(([label, value, caption]) => <div key={label} className="min-w-0 rounded-row bg-surface p-4">
            <dt className="text-[13px] text-muted">{label}</dt>
            <dd className="num mt-2 break-words text-[32px] leading-tight">{value}</dd>
            <dd className="mt-2 text-[13px] text-muted">{caption}</dd>
          </div>)}
        </dl>
        {!data.points.length ? <EmptyState title="还没有知识点掌握记录" description="先在学科中添加学习资料并生成知识点，再通过作答积累掌握证据。" action={<Link to={subjectId ? `/knowledge?${new URLSearchParams({ subject: subjectId })}` : "/subjects"} className="inline-flex min-h-11 items-center text-accent underline underline-offset-4">{subjectId ? "查看学科知识点" : "前往学科"}</Link>} /> : <>
          <section aria-labelledby="mastery-map-heading" className="space-y-4">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <h2 id="mastery-map-heading" className="text-lg font-medium">掌握分布</h2>
              <p className="text-[13px] text-muted">每格一个知识点 · 数字越高，掌握越熟练</p>
            </div>
            <ul className="flex flex-wrap gap-x-4 gap-y-2 text-[13px] text-muted" aria-label="掌握等级图例">
              {levels.map((level, heat) => <li key={level} className="flex items-center gap-2"><span className="num inline-flex h-6 w-6 items-center justify-center rounded border border-control" style={{ background: heatColors[heat], color: heat === 4 ? "var(--accent-ink)" : "var(--text)" }}>{heat}</span>{level}</li>)}
            </ul>
            {data.subjects.map(subject => <SubjectHeatmap key={subject.id ?? "unassigned"} subject={subject} points={groups.get(subject.id) ?? []} />)}
          </section>
          <section aria-labelledby="mastery-weak-heading" className="rounded-panel border border-line bg-ground p-4 sm:p-5">
            <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
              <h2 id="mastery-weak-heading" className="text-lg font-medium">优先复习的弱项</h2>
              <p className="text-[13px] text-muted">最多 10 项 · 优先看错题较多的知识点</p>
            </div>
            {data.weak.length ? <ul className="divide-y divide-line">{data.weak.map(point => {
              const target = pointsById.get(point.id);
              const content = <><span className="min-w-0 flex-1"><span className="block break-words font-medium">{point.name}</span><span className="mt-1 block break-words text-[13px] text-muted">{point.subject_name} · {point.status} · 错题 {point.wrong_count} 次</span><span className="mt-1 block break-words text-[13px] text-muted">{point.reason}</span></span>{target && <ArrowUpRight size={18} className="shrink-0 text-accent" aria-hidden="true" />}</>;
              return <li key={point.id}>{target ? <Link to={pointUrl(target)} className="flex min-h-11 items-center gap-3 rounded-row py-4 outline-offset-2 hover:bg-surface focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent" aria-label={`复习${point.name}`}>{content}</Link> : <div className="flex items-center gap-3 py-4">{content}</div>}</li>;
            })}</ul> : <p className="py-4 text-sm text-muted">当前知识点均已掌握，继续通过练习巩固理解。</p>}
          </section>
        </>}
      </>}
  </div>;
}
