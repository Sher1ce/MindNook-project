import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Archive, Search, Trash2 } from "lucide-react";
import { api, request } from "../api/client";
import type { Subject } from "../api/types";
import { Button } from "../components/Button";
import { EmptyState } from "../components/EmptyState";
import { MarkdownAnswer } from "../components/MarkdownAnswer";
import { Modal } from "../components/Modal";
import { PageHeader } from "../components/PageHeader";
import { PageTabs } from "../components/PageTabs";
import { Skeleton } from "../components/Skeleton";
import { useToast } from "../components/Toast";

type ArchiveType = "note" | "knowledge_point";
type ArchiveItem = {
  id: string; event_id: string | null; type: ArchiveType;
  title: string; summary: string; text: string;
  subject_id: string | null; subject_name: string | null; created_at: string;
  source: string; session_id: string | null; session_title: string | null;
  knowledge_point_id: string | null;
};
type ArchivePage = { items: ArchiveItem[]; total: number; has_more: boolean };
const PAGE_SIZE = 20;
const errorMessage = (error: unknown) => error instanceof Error ? error.message : "加载失败，请稍后重试";
function dateLabel(value: string) {
  // Backend DateTime values use naive UTC, as on the existing learning timeline.
  const date = new Date(/(?:Z|[+-]\d{2}:\d{2})$/i.test(value) ? value : `${value}Z`);
  return Number.isNaN(date.getTime()) ? "时间未知" : date.toLocaleString("zh-CN", {
    year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit",
  });
}

function ArchiveList({ type, subject, query }: { type: ArchiveType; subject: string; query: string }) {
  const toast = useToast();
  const [page, setPage] = useState(0);
  const [revision, setRevision] = useState(0);
  const [data, setData] = useState<ArchivePage | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [pending, setPending] = useState<ArchiveItem | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState("");
  const deletingRef = useRef(false);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError("");
    const params = new URLSearchParams({ type, limit: String(PAGE_SIZE), offset: String(page * PAGE_SIZE) });
    if (subject) params.set("subject_id", subject);
    if (query) params.set("q", query);
    void request<ArchivePage>(`/notes/archive?${params}`, { signal: controller.signal }).then(result => {
      if (controller.signal.aborted) return;
      if (!result.items.length && page > 0) { setPage(value => value - 1); return; }
      setData(result);
    }).catch(failure => {
      if (!controller.signal.aborted) setError(errorMessage(failure));
    }).finally(() => {
      if (!controller.signal.aborted) setLoading(false);
    });
    return () => controller.abort();
  }, [type, subject, query, page, revision]);

  async function deleteNote() {
    if (!pending?.event_id || deletingRef.current) return;
    deletingRef.current = true;
    setDeleting(true);
    setDeleteError("");
    try {
      await request(`/notes/archive/${encodeURIComponent(pending.event_id)}`, { method: "DELETE" });
      setPending(null);
      setRevision(value => value + 1);
      toast("笔记已删除", "success");
    } catch (failure) { setDeleteError(errorMessage(failure)); }
    finally { deletingRef.current = false; setDeleting(false); }
  }

  return <>
    <div aria-busy={loading}>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2 text-[13px] text-muted" role="status" aria-live="polite">
        <span>{loading ? "正在加载学习档案…" : error ? "档案暂时无法加载" : `共 ${data?.total ?? 0} 条${type === "note" ? "笔记" : "知识点"}`}</span>
        <span>按保存时间倒序</span>
      </div>
      {loading ? <div className="space-y-4" aria-label="加载中"><Skeleton className="h-36" /><Skeleton className="h-36" /></div>
        : error ? <div role="alert" className="rounded-panel border border-line bg-surface p-6">
          <p className="mb-4 text-sm text-text">{error}</p>
          <Button variant="secondary" className="!h-11" onClick={() => setRevision(value => value + 1)}>重新加载</Button>
        </div>
        : !data?.items.length ? <EmptyState icon={<Archive size={32} className="text-muted" />} title={query || subject ? "没有找到匹配的档案" : type === "note" ? "还没有保存笔记" : "还没有已确认的知识点"}
          description={query || subject ? "试试其他关键词，或切换学科筛选。" : type === "note" ? "在对话中点击「存为笔记」，就能在这里回顾。" : "确认学习小结中的知识点后会收录到这里，也可以先去对话页保存笔记。"}
          action={<Link to="/chat" className="inline-flex min-h-11 items-center text-sm text-accent underline underline-offset-4">去对话页保存笔记</Link>} />
        : <>
          <ul className="divide-y divide-line rounded-panel border border-line bg-surface">
            {data.items.map(item => <li key={`${item.type}-${item.id}`} className="min-w-0 p-4 sm:p-6">
              <article className="min-w-0 [overflow-wrap:anywhere]">
                <div className="flex items-start justify-between gap-3">
                  <h2 className="min-w-0 pt-2 text-base font-medium text-text">{item.title}</h2>
                  {item.type === "note" && <Button variant="ghost" className="!h-11 !w-11 shrink-0 !px-0" aria-label={`删除笔记：${item.title}`} title="删除笔记"
                    onClick={() => { setPending(item); setDeleteError(""); }}><Trash2 size={16} aria-hidden="true" /></Button>}
                </div>
                <p className="mt-2 line-clamp-3 max-w-prose text-sm leading-relaxed text-muted">{item.summary || "暂无摘要，可展开查看全文。"}</p>
                <div className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-2 text-[13px] text-muted">
                  <span className="rounded-control bg-ground px-2 py-1 text-text">{item.subject_name || "未分类"}</span>
                  <time dateTime={item.created_at}>{dateLabel(item.created_at)}</time>
                  {item.session_id ? <Link className="min-w-0 break-words text-accent underline underline-offset-4" to={`/chat?session=${encodeURIComponent(item.session_id)}`}>
                    {item.source}{item.session_title ? ` · ${item.session_title}` : ""}
                  </Link> : <span>{item.source}</span>}
                </div>
                {(item.text || item.summary) && <details className="mt-2 min-w-0 text-sm">
                  <summary className="min-h-11 cursor-pointer py-3 text-muted">展开全文</summary>
                  <div className="min-w-0 border-t border-line pt-4 text-text"><MarkdownAnswer content={item.text || item.summary} /></div>
                </details>}
              </article>
            </li>)}
          </ul>
          {(page > 0 || data.has_more) && <nav aria-label="档案分页" className="mt-6 flex flex-wrap items-center justify-center gap-4">
            <Button variant="secondary" className="!h-11" disabled={page === 0} onClick={() => setPage(value => value - 1)}>上一页</Button>
            <span className="text-sm tabular-nums text-muted">第 {page + 1} 页</span>
            <Button variant="secondary" className="!h-11" disabled={!data.has_more} onClick={() => setPage(value => value + 1)}>下一页</Button>
          </nav>}
        </>}
    </div>
    {pending && <Modal compact title="删除这条笔记？" onClose={() => { if (!deletingRef.current) setPending(null); }}>
      <p className="break-words text-sm text-text">「{pending.title}」将从学习档案中移除，删除后无法恢复。</p>
      {deleteError && <p role="alert" className="mt-4 text-sm text-text">{deleteError}</p>}
      <div className="mt-6 flex justify-end gap-3">
        <Button autoFocus variant="secondary" className="!h-11" disabled={deleting} onClick={() => setPending(null)}>取消</Button>
        <Button variant="danger" className="!h-11" busy={deleting} onClick={() => void deleteNote()}>确认删除</Button>
      </div>
    </Modal>}
  </>;
}

export function NotesArchivePage() {
  const [params] = useSearchParams();
  const [search, setSearch] = useState("");
  const [query, setQuery] = useState("");
  const [subject, setSubject] = useState("");
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [subjectError, setSubjectError] = useState("");
  const [subjectRevision, setSubjectRevision] = useState(0);
  const type = params.get("tab") === "knowledge_point" ? "knowledge_point" : "note";
  useEffect(() => {
    const timer = window.setTimeout(() => setQuery(search.trim()), 300);
    return () => window.clearTimeout(timer);
  }, [search]);
  useEffect(() => {
    let live = true;
    void api.listSubjects().then(result => {
      if (live) { setSubjects(result); setSubjectError(""); }
    }).catch(failure => { if (live) setSubjectError(errorMessage(failure)); });
    return () => { live = false; };
  }, [subjectRevision]);
  return <>
    <PageHeader title="学习档案" description="回顾对话中保存的笔记与学习小结中确认的知识点。" />
    <div className="mb-6 grid min-w-0 gap-4 sm:grid-cols-[minmax(0,1fr)_minmax(160px,220px)]">
      <div className="min-w-0">
        <label htmlFor="archive-search" className="mb-2 block text-sm text-text">搜索档案</label>
        <div className="relative">
          <Search size={16} aria-hidden="true" className="pointer-events-none absolute left-3 top-3.5 text-muted" />
          <input id="archive-search" type="search" value={search} maxLength={500} onChange={event => setSearch(event.target.value)}
            placeholder="搜索标题、内容或来源对话" className="h-11 w-full min-w-0 rounded-control border border-line bg-surface !pl-10 pr-3 !text-base text-text" />
        </div>
      </div>
      <div className="min-w-0">
        <label htmlFor="archive-subject" className="mb-2 block text-sm text-text">学科筛选</label>
        <select id="archive-subject" value={subject} onChange={event => setSubject(event.target.value)} className="h-11 w-full min-w-0 rounded-control border border-line bg-surface px-3 !text-base text-text">
          <option value="">全部学科</option>
          {subjects.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
        </select>
      </div>
    </div>
    {subjectError && <div role="alert" className="mb-4 flex flex-wrap items-center gap-3 text-sm text-text">
      <span>学科筛选加载失败：{subjectError}</span>
      <Button variant="secondary" className="!h-11" onClick={() => setSubjectRevision(value => value + 1)}>重试学科加载</Button>
    </div>}
    <PageTabs id="notes-archive" label="档案类型" tabs={([
      ["note", "笔记"], ["knowledge_point", "知识点"],
    ] as const).map(([value, label]) => ({ value, label,
      content: <ArchiveList key={JSON.stringify([type, subject, query])} type={value} subject={subject} query={query} />,
    }))} />
  </>;
}
