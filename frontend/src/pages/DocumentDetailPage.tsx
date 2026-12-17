import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { AlertTriangle, ArrowLeft, FolderInput, Link2, LocateFixed, MessageSquareText, RefreshCw, Trash2 } from "lucide-react";
import { api, documentContent } from "../api/client";
import { categoryTree, type CategorizedSubject, type CategoryNode } from "../api/categories";
import type { DocumentContextOut, DocumentDetail, KnowledgePoint } from "../api/types";
import { Button } from "../components/Button";
import { DocumentContent } from "../components/library/DocumentContent";
import { DocumentHealth } from "../components/library/DocumentHealth";
import { DocumentDeleteDialog } from "../components/library/DocumentDeleteDialog";
import { DocumentMoveDialog } from "../components/library/DocumentMoveDialog";
import { DocumentQaPanel } from "../components/library/DocumentQaPanel";
import { KnowledgeLinkDialog } from "../components/library/KnowledgeLinkDialog";
import { PageHeader } from "../components/PageHeader";
import { Skeleton } from "../components/Skeleton";
import { useToast } from "../components/Toast";
import { duplicateDocIds } from "../utils/documentGroups";
import { linkedKnowledgePoints } from "../utils/documentHealth";

/**
 * 资料详情（独立路由 /library/document/:id）：确认这份资料能不能用、怎么修。
 * 数据全部来自现有接口：detail / content / subjects / categories / knowledge-points。
 */
export function DocumentDetailPage() {
  const { documentId = "" } = useParams();
  const [searchParams] = useSearchParams();
  const location = useLocation();
  const navigate = useNavigate();
  const toast = useToast();
  const targetPage = searchParams.get("page");
  const targetQuote = searchParams.get("quote");
  const targetChunk = location.hash.startsWith("#chunk=") ? decodeURIComponent(location.hash.slice(7)) : null;
  const [relocateNonce, setRelocateNonce] = useState(0);
  const [qaOpen, setQaOpen] = useState(false);
  // 从列表点进来时带 from（含 q/tag/状态/异常/学科），返回原样复原筛选。
  const from = typeof (location.state as { from?: unknown } | null)?.from === "string"
    ? (location.state as { from: string }).from
    : "/library";

  const [document, setDocument] = useState<DocumentDetail | null>(null);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const [content, setContent] = useState<{ text: string; cleanText: string | null; truncated: boolean } | null>(null);
  const [contentLoading, setContentLoading] = useState(true);
  const [contentError, setContentError] = useState("");
  const [contentRetry, setContentRetry] = useState(0);
  const [points, setPoints] = useState<KnowledgePoint[]>([]);
  const [duplicates, setDuplicates] = useState<Set<string>>(() => new Set());
  const [subjects, setSubjects] = useState<CategorizedSubject[]>([]);
  const [categories, setCategories] = useState<CategoryNode[]>([]);
  const [busy, setBusy] = useState(false);
  const [dialog, setDialog] = useState<null | "move" | "delete" | "knowledge">(null);
  const [docContext, setDocContext] = useState<DocumentContextOut | null>(null);

  useEffect(() => {
    setDocContext(null);
    if (!documentId) return;
    const parsedPage = targetPage ? Number.parseInt(targetPage, 10) : Number.NaN;
    const pageParam = Number.isFinite(parsedPage) && parsedPage >= 1 ? parsedPage : undefined;
    if (!pageParam && !targetChunk && document?.source_type !== "pdf") return;
    let live = true;
    void api
      .documentContext(documentId, {
        page: pageParam ?? 1,
        chunk_id: targetChunk,
        quote: targetQuote,
      })
      .then((res) => { if (live) setDocContext(res); })
      .catch(() => { if (live) setDocContext(null); });
    return () => { live = false; };
  }, [documentId, document?.source_type, targetPage, targetChunk, targetQuote]);

  useEffect(() => {
    let live = true;
    setError("");
    setDocument(null);
    void api.document(documentId)
      .then((data) => { if (live) setDocument(data); })
      .catch((cause: unknown) => { if (live) setError(cause instanceof Error ? cause.message : "资料加载失败，请重试。"); });
    return () => { live = false; };
  }, [documentId, retry]);

  useEffect(() => {
    let live = true;
    setContentLoading(true);
    setContentError("");
    setContent(null);
    void documentContent(documentId)
      .then((data) => {
        if (!live) return;
        setContent({ text: data.text ?? "", cleanText: data.text_clean ?? null, truncated: Boolean(data.truncated) });
      })
      .catch((cause: unknown) => {
        if (!live) return;
        setContentError(cause instanceof Error && cause.message.trim() ? cause.message : "资料正文加载失败，请重试。");
      })
      .finally(() => { if (live) setContentLoading(false); });
    return () => { live = false; };
  }, [documentId, retry, contentRetry]);

  // 疑似重复 / 未关联知识点由现有列表接口推导，不新增后端字段。
  useEffect(() => {
    let live = true;
    void Promise.allSettled([
      api.listDocuments({}),
      api.listKnowledgePoints(),
      api.listSubjects(),
      categoryTree(),
    ]).then(([docs, kps, subs, tree]) => {
      if (!live) return;
      if (docs.status === "fulfilled") setDuplicates(duplicateDocIds(docs.value));
      if (kps.status === "fulfilled") setPoints(kps.value);
      if (subs.status === "fulfilled") setSubjects(subs.value);
      if (tree.status === "fulfilled") setCategories(tree.value.items);
    });
    return () => { live = false; };
  }, [documentId, retry]);

  const linkedPoints = useMemo(() => linkedKnowledgePoints(points, documentId), [points, documentId]);
  const processing = document?.status === "processing";

  const runAction = useCallback(async (action: () => Promise<unknown>, label: string) => {
    if (busy) return;
    setBusy(true);
    try {
      await action();
      toast(label, "success");
      setRetry((value) => value + 1);
    } catch (cause) {
      toast(cause, "error");
    } finally { setBusy(false); }
  }, [busy, toast]);

  return (
    <>
      <PageHeader
        title={document?.title ?? "资料详情"}
        description="确认这份资料能不能用、怎么修"
        backTo={from}
        primaryAction={
          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant={qaOpen ? "primary" : "secondary"}
              onClick={() => setQaOpen((open) => !open)}
            >
              <MessageSquareText size={16} aria-hidden="true" />
              {qaOpen ? "收起伴读问答" : "伴读问答"}
            </Button>
            <Button disabled={busy || processing} onClick={() => void runAction(() => api.reparse(documentId), "已提交重新解析")}>
              <RefreshCw size={16} aria-hidden="true" />重新解析
            </Button>
          </div>
        }
        overflowActions={<>
          <button disabled={busy || processing} onClick={() => void runAction(() => api.reindex(documentId), "已提交重建索引")}>重建索引</button>
          <button disabled={busy} onClick={() => setDialog("move")}>移动到分类</button>
          <button disabled={busy} onClick={() => setDialog("knowledge")}>关联知识点</button>
          <button disabled={busy} className="text-negative" onClick={() => setDialog("delete")}>删除资料</button>
        </>}
      />
      <nav aria-label="面包屑" className="mb-4 flex min-w-0 flex-wrap items-center gap-2 text-[13px] text-muted">
        <Link to={from} className="inline-flex min-h-9 items-center gap-1 text-accent hover:underline">
          <ArrowLeft size={14} aria-hidden="true" />返回资料库
        </Link>
        <span aria-hidden="true">/</span>
        <span className="min-w-0 break-words">{document?.title ?? documentId}</span>
      </nav>

      {error ? (
        <div role="alert" className="flex flex-wrap items-center gap-3 rounded-panel border border-cinnabar/40 bg-cinnabar-soft px-4 py-3 text-sm text-cinnabar">
          <p className="min-w-0 flex-1 break-words">{error}</p>
          <Button variant="secondary" onClick={() => setRetry((value) => value + 1)}>重试</Button>
        </div>
      ) : !document ? (
        <div role="status" aria-label="正在加载资料详情"><Skeleton rows={4} /></div>
      ) : (
        <div className={qaOpen ? "lg:grid lg:grid-cols-[minmax(0,1fr)_360px] lg:items-start lg:gap-4 xl:grid-cols-[minmax(0,1fr)_400px]" : ""}>
          <div className="min-w-0 space-y-4">
            {(targetPage || targetChunk || targetQuote) && (
              <div role="status" className="flex flex-wrap items-center justify-between gap-2 rounded-panel border border-accent/30 bg-accent-soft px-4 py-2.5 text-xs text-accent-soft-ink">
                <div className="min-w-0 flex-1 space-y-0.5">
                  <div className="font-medium">
                    引用定位：
                    {targetPage ? `第 ${targetPage} 页` : ""}
                    {targetPage && targetChunk ? " · " : ""}
                    {targetChunk ? `片段 #${targetChunk}` : ""}
                    {!targetPage && !targetChunk ? "原文摘录匹配" : ""}
                  </div>
                  {targetQuote && (
                    <p className="truncate text-[11px] opacity-85" title={targetQuote}>
                      「{targetQuote}」
                    </p>
                  )}
                </div>
                <div className="flex shrink-0 flex-wrap items-center gap-3">
                  <button
                    type="button"
                    onClick={() => setRelocateNonce((n) => n + 1)}
                    className="inline-flex items-center gap-1 rounded-control bg-ground/90 px-2.5 py-1 font-medium text-accent shadow-sm transition-colors hover:bg-ground"
                  >
                    <LocateFixed size={12} aria-hidden="true" />
                    重新定位
                  </button>
                  <button
                    type="button"
                    onClick={() => setQaOpen(true)}
                    className="font-medium text-accent hover:underline"
                  >
                    在右侧伴读问答中追问 →
                  </button>
                </div>
              </div>
            )}

            <DocumentHealth document={document} linkedPoints={linkedPoints.length} duplicate={duplicates.has(documentId)} />

            <DocumentContent
              documentId={documentId}
              text={content?.text ?? ""}
              cleanText={content?.cleanText ?? null}
              loading={contentLoading}
              truncated={Boolean(content?.truncated)}
              error={contentError}
              onRetry={() => setContentRetry((value) => value + 1)}
              highlightTarget={
                targetPage || targetChunk || targetQuote
                  ? { page: targetPage, chunk: targetChunk, quote: targetQuote }
                  : null
              }
              relocateNonce={relocateNonce}
              hasPdf={Boolean(docContext?.has_pdf ?? (document.source_type === "pdf" && document.raw_available !== false))}
              pdfUrl={docContext?.pdf_url}
              pdfBboxes={docContext?.bboxes}
              totalPages={document.total_pages}
            />

            {document.error && (
              <p role="alert" className="flex items-start gap-2 rounded-panel border border-cinnabar/40 bg-cinnabar-soft px-4 py-3 text-[13px] text-cinnabar">
                <AlertTriangle size={15} aria-hidden="true" className="mt-0.5 shrink-0" />
                <span className="min-w-0 break-words">{document.error}</span>
              </p>
            )}

            {/* L3：修复与整理，默认收起；删除走二次确认。 */}
            <details className="rounded-panel border border-line bg-right-pane">
              <summary className="flex min-h-11 cursor-pointer list-none items-center gap-2 px-4 py-2 text-[13px] text-muted">
                <span className="min-w-0 flex-1">修复与整理</span>
                <span className="hidden text-muted sm:block">重解析 · 重建索引 · 移动 · 关联知识点 · 删除</span>
              </summary>
              <div className="flex flex-wrap gap-2 border-t border-line p-4">
                <Button variant="secondary" disabled={busy || processing} onClick={() => void runAction(() => api.reparse(documentId), "已提交重新解析")}>
                  <RefreshCw size={14} aria-hidden="true" />重新解析
                </Button>
                <Button variant="secondary" disabled={busy || processing} onClick={() => void runAction(() => api.reindex(documentId), "已提交重建索引")}>
                  <RefreshCw size={14} aria-hidden="true" />重建索引
                </Button>
                <Button variant="secondary" disabled={busy} onClick={() => setDialog("move")}>
                  <FolderInput size={14} aria-hidden="true" />移动到分类
                </Button>
                <Button variant="secondary" disabled={busy} onClick={() => setDialog("knowledge")}>
                  <Link2 size={14} aria-hidden="true" />关联知识点
                </Button>
                <Button variant="secondary" className="!text-negative" disabled={busy} onClick={() => setDialog("delete")}>
                  <Trash2 size={14} aria-hidden="true" />删除资料
                </Button>
              </div>
            </details>
          </div>

          {qaOpen && (
            <>
              <div className="hidden lg:block">
                <DocumentQaPanel
                  documentId={documentId}
                  documentTitle={document.title}
                  onClose={() => setQaOpen(false)}
                />
              </div>
              <div
                className="fixed inset-0 z-40 flex justify-end bg-text/30 lg:hidden"
                onClick={() => setQaOpen(false)}
              >
                <div
                  className="h-full w-full max-w-md p-2 sm:p-3"
                  onClick={(e) => e.stopPropagation()}
                >
                  <DocumentQaPanel
                    documentId={documentId}
                    documentTitle={document.title}
                    onClose={() => setQaOpen(false)}
                  />
                </div>
              </div>
            </>
          )}
        </div>
      )}

      {dialog === "move" && document && (
        <DocumentMoveDialog
          document={document}
          subjects={subjects}
          categories={categories}
          onClose={() => setDialog(null)}
          onMoved={() => { setDialog(null); setRetry((value) => value + 1); }}
        />
      )}
      {dialog === "delete" && document && (
        <DocumentDeleteDialog
          document={document}
          onClose={() => setDialog(null)}
          onDeleted={() => { navigate(from, { replace: true }); }}
        />
      )}
      {dialog === "knowledge" && document && (
        <KnowledgeLinkDialog
          documentId={documentId}
          subjectId={document.subject_id ?? null}
          onClose={() => setDialog(null)}
          onSaved={() => setRetry((value) => value + 1)}
        />
      )}
    </>
  );
}
