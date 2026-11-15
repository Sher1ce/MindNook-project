import { useEffect, useState } from "react";
import { Link, useLocation, useParams } from "react-router-dom";
import { AlertTriangle, ArrowLeft, FileText } from "lucide-react";
import { api } from "../api/client";
import type { DocumentDetail } from "../api/types";
import { Badge } from "../components/Badge";
import { Button } from "../components/Button";
import { PageHeader } from "../components/PageHeader";
import { Skeleton } from "../components/Skeleton";

const statusLabel: Record<DocumentDetail["status"], string> = { ready: "已就绪", processing: "处理中", failed: "解析失败" };
const statusTone: Record<DocumentDetail["status"], "positive" | "warning" | "negative"> = {
  ready: "positive", processing: "warning", failed: "negative",
};

/**
 * 资料详情（独立路由 /library/document/:id）。
 * 本批只做「路由 + 基本信息 + 返回保留筛选」；体检报告与结构化内容在 Q3 下一批补。
 */
export function DocumentDetailPage() {
  const { documentId = "" } = useParams();
  const location = useLocation();
  // 从列表点进来时带 from（含 q/tag/学科/章节），返回原样复原筛选。
  const from = typeof (location.state as { from?: unknown } | null)?.from === "string"
    ? (location.state as { from: string }).from
    : "/library";
  const [document, setDocument] = useState<DocumentDetail | null>(null);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);

  useEffect(() => {
    let live = true;
    setError("");
    setDocument(null);
    void api.document(documentId)
      .then((data) => { if (live) setDocument(data); })
      .catch((cause: unknown) => { if (live) setError(cause instanceof Error ? cause.message : "资料加载失败，请重试。"); });
    return () => { live = false; };
  }, [documentId, retry]);

  return (
    <>
      <PageHeader
        title={document?.title ?? "资料详情"}
        description="一份资料的基本信息；体检报告与结构化内容下一批补齐"
        backTo={from}
      />
      <nav aria-label="面包屑" className="mb-4 flex min-w-0 flex-wrap items-center gap-2 text-[13px] text-muted">
        <Link to={from} className="inline-flex min-h-9 items-center gap-1 text-accent hover:underline">
          <ArrowLeft size={14} aria-hidden="true" />返回资料库
        </Link>
        <span aria-hidden="true">/</span>
        <span className="min-w-0 break-words">{document?.title ?? documentId}</span>
      </nav>

      {error ? (
        <div role="alert" className="flex flex-wrap items-center gap-3 rounded-panel border border-line bg-ground px-4 py-3 text-sm text-negative">
          <p className="min-w-0 flex-1 break-words">{error}</p>
          <Button variant="secondary" onClick={() => setRetry((value) => value + 1)}>重试</Button>
        </div>
      ) : !document ? (
        <div role="status" aria-label="正在加载资料详情"><Skeleton rows={3} /></div>
      ) : (
        <div className="space-y-4">
          <section aria-label="资料信息" className="rounded-panel border border-line bg-ground p-4">
            <div className="flex min-w-0 flex-wrap items-center gap-2">
              <FileText size={18} className="shrink-0 text-muted" aria-hidden="true" />
              <h2 className="min-w-0 flex-1 break-words text-base font-medium text-text">{document.title}</h2>
              <Badge tone={statusTone[document.status]}>{statusLabel[document.status]}</Badge>
              <Badge>{document.source_type}</Badge>
            </div>
            <dl className="mt-3 grid min-w-0 grid-cols-1 gap-x-6 gap-y-2 text-[13px] sm:grid-cols-2">
              <div className="flex min-w-0 gap-2"><dt className="shrink-0 text-muted">学科</dt><dd className="min-w-0 break-words">{document.subject_name ?? "未分类"}</dd></div>
              <div className="flex min-w-0 gap-2"><dt className="shrink-0 text-muted">讲次 / 章节</dt><dd className="min-w-0 break-words">{document.chapter_name ?? "未分讲次"}</dd></div>
              <div className="flex min-w-0 gap-2"><dt className="shrink-0 text-muted">片段</dt><dd className="num min-w-0">{document.chunk_count}</dd></div>
              <div className="flex min-w-0 gap-2"><dt className="shrink-0 text-muted">字数</dt><dd className="num min-w-0">{document.char_count.toLocaleString()}</dd></div>
              <div className="flex min-w-0 gap-2"><dt className="shrink-0 text-muted">导入时间</dt><dd className="num min-w-0">{new Date(document.created_at).toLocaleString("zh-CN")}</dd></div>
              <div className="flex min-w-0 gap-2"><dt className="shrink-0 text-muted">章节</dt><dd className="min-w-0 break-words">{document.chapter_name ?? "未归章节"}</dd></div>
            </dl>
            {document.tags.length > 0 && (
              <div className="mt-3 flex flex-wrap gap-1">{document.tags.map((tag) => <Badge key={tag}>{tag}</Badge>)}</div>
            )}
          </section>

          {document.error && (
            <p role="alert" className="rounded-panel border border-line bg-ground px-4 py-3 text-[13px] text-negative">{document.error}</p>
          )}
          {!!document.warnings?.length && (
            <section aria-label="解析质量警告" className="rounded-panel border border-line bg-ground px-4 py-3">
              <h2 className="flex items-center gap-2 text-[13px] font-medium text-warning">
                <AlertTriangle size={15} aria-hidden="true" />解析质量警告（{document.warnings.length}）
              </h2>
              <ul className="mt-2 list-disc space-y-1 break-words pl-5 text-[13px] text-muted">
                {document.warnings.map((warning, index) => <li key={index}>{warning}</li>)}
              </ul>
            </section>
          )}

          <section aria-label="待补内容" className="rounded-panel border border-dashed border-line bg-ground px-4 py-5">
            <h2 className="text-sm font-medium text-text">体检报告与结构化内容</h2>
            <p className="mt-1 break-words text-[13px] leading-6 text-muted">
              这里将放：资料体检（OCR 可信度、疑似重复、知识点覆盖）+ 净化后的结构化正文（可切原文）+ 操作区。
              本批先落路由与返回保留筛选，内容在下一批提交。
            </p>
          </section>
        </div>
      )}
    </>
  );
}
