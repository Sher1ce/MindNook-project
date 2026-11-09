import { PageHeader } from "../components/PageHeader";
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { ArrowRight } from "lucide-react";
import { api, type KnowledgeSort } from "../api/client";
import type { KnowledgePoint, Subject, Chapter, UnderstandingStatus } from "../api/types";
import { KnowledgeDetails, ImportanceBlocks } from "../components/KnowledgeDetails";
import { UnderstandingState, understandingStatuses } from "../components/UnderstandingState";
import { Button } from "../components/Button";
import { EmptyState } from "../components/EmptyState";
import { Skeleton } from "../components/Skeleton";
import { useToast } from "../components/Toast";
import { subjectStyle } from "../utils/colors";
import { useCartoonTheme } from "../hooks/useCartoonTheme";
import { StarBurst } from "../components/illustrations";
import { useQuickAskRegister } from "../components/quickAsk/QuickAskContext";

export function KnowledgePage() {
  const toast = useToast();
  const cartoon = useCartoonTheme();
  const [params, setParams] = useSearchParams();
  const [q, setQ] = useState("");
  const [subject, setSubject] = useState("");
  const [chapter, setChapter] = useState("");
  const [chapters, setChapters] = useState<Chapter[]>([]);
  const [chapterError, setChapterError] = useState("");
  const [sort, setSort] = useState<KnowledgeSort>("mastery");
  const [status, setStatus] = useState<UnderstandingStatus | "">("");
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [points, setPoints] = useState<KnowledgePoint[]>([]);
  const visiblePoints = points.filter((point) => !chapter || point.chapter_id === chapter);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  useQuickAskRegister(subject ? { subject_id: subject, label: subjects.find((item) => item.id === subject)?.name } : null);
  useEffect(() => {
    let active = true;
    api.listSubjects().then((data) => { if (active) setSubjects(data); }).catch((error: unknown) => { if (active) toast(error); });
    return () => { active = false; };
  }, [toast, retry]);
  useEffect(() => {
    let active = true;
    setLoading(true);
    const timer = setTimeout(() => {
      api.listKnowledgePoints({ q, subject_id: subject, sort, understanding_status: status || undefined }).then((data) => { if (active) { setPoints(data); setError(""); } }).catch((error: unknown) => { if (active) { toast(error); setError(error instanceof Error ? error.message : "加载失败"); } }).finally(() => { if (active) setLoading(false); });
    }, 250);
    return () => { active = false; clearTimeout(timer); };
  }, [q, subject, sort, status, retry, toast]);
  useEffect(() => {
    let active = true;
    setChapters([]); setChapterError("");
    void api.listChapters(subject || undefined).then((data) => { if (active) setChapters(data); }).catch((error: unknown) => { if (active) { toast(error); setChapterError(error instanceof Error ? error.message : "章节加载失败"); } });
    return () => { active = false; };
  }, [subject, retry, toast]);
  function select(id?: string) {
    setParams((old) => { const next = new URLSearchParams(old); if (id) next.set("kp", id); else next.delete("kp"); return next; });
  }
  return <>
    <PageHeader title="知识点" description="查看五级理解状态，按作答证据逐步巩固" />
    <div className="mb-6 flex flex-wrap gap-3">
      <input aria-label="搜索知识点" className="min-w-40 flex-1" placeholder="搜索知识点…" value={q} onChange={(event) => setQ(event.target.value)} />
      <select aria-label="学科筛选" value={subject} onChange={(event) => { setSubject(event.target.value); setChapter(""); }}><option value="">全部学科</option>{subjects.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select>
      <select aria-label="章节筛选" value={chapter} disabled={!!chapterError} onChange={(event) => setChapter(event.target.value)}><option value="">全部章节</option>{chapters.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select>
      <select aria-label="理解状态筛选" value={status} onChange={(event) => setStatus(event.target.value as UnderstandingStatus | "")}><option value="">全部理解状态</option>{understandingStatuses.map((item) => <option key={item} value={item}>{item}</option>)}</select>
      <select aria-label="知识点排序" value={sort} onChange={(event) => setSort(event.target.value as KnowledgeSort)}><option value="mastery">掌握度</option><option value="importance">重要度</option><option value="recent">最近</option></select>
      {chapterError && <p role="alert" className="text-sm text-negative">{chapterError} <button className="transition-[transform,background-color,border-color,color,opacity] duration-150 ease-out active:scale-[0.98] disabled:active:scale-100 underline" onClick={() => setRetry((n) => n + 1)}>重试</button></p>}
    </div>
    {loading ? <Skeleton /> : error ? <EmptyState title="知识点加载失败" description={error} action={<Button onClick={() => setRetry((n) => n + 1)}>重试</Button>} /> : !visiblePoints.length ? <EmptyState title={q || subject || chapter || status ? "没有匹配的知识点" : "还没有知识点，去资料详情页生成 AI 摘要吧"} icon={<StarBurst size={44} className={cartoon ? "cartoon-twinkle" : undefined} />} action={<Link to="/library" className="text-accent underline">去资料库</Link>} /> : <div className="stagger-list grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
      {visiblePoints.map((point) => <button key={point.id} style={subjectStyle(point.subject_id)} onClick={() => select(point.id)} className="knowledge-card b-card b-card-hover active:scale-[0.98] disabled:active:scale-100 min-w-0 space-y-4 p-5 text-left transition-[border-color,transform] duration-150 focus-visible:outline-accent">
        <p className="flex items-center gap-2 text-[13px] text-muted"><span className="subject-dot" aria-hidden="true" />{point.subject_name ?? "未分类"}</p>
        <h2 className="break-words text-[15px] font-semibold leading-6 text-text">{point.name}</h2>{point.chapter_name && <p className="text-[13px] text-muted">{point.chapter_name}</p>}<p className="line-clamp-2 text-[13px] text-muted">{point.summary}</p>
        <ImportanceBlocks value={point.importance} />
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line pt-4">
          <UnderstandingState status={point.understanding_status} mastery={point.mastery} />
          <span className={`num text-[13px] ${point.wrong_count > 0 ? "text-negative" : "text-muted"}`}>错 {point.wrong_count} 次</span>
        </div>
        <span className="inline-flex items-center gap-1 text-[13px] font-medium text-accent">开始复习 <ArrowRight size={14} aria-hidden="true" /></span>
      </button>)}
    </div>}
    {params.get("kp") && <KnowledgeDetails id={params.get("kp")!} onClose={() => select()} />}
  </>;
}
