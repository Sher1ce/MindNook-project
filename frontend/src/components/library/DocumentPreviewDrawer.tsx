import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Check, ExternalLink, FolderInput, GraduationCap, Pencil, RefreshCw, Sparkles, Trash2, X } from "lucide-react";
import { api, documentContent } from "../../api/client";
import type { Document, Subject } from "../../api/types";
import { Button } from "../Button";
import { MarkdownAnswer } from "../MarkdownAnswer";
import { Skeleton } from "../Skeleton";
import { useToast } from "../Toast";
import { DocumentProfileEditor } from "./DocumentProfileEditor";
import { PdfWeakPagePanel } from "./PdfWeakPagePanel";

interface DocumentPreviewDrawerProps {
  document: Document | null;
  subjects: Subject[];
  detailHref: string;
  detailState?: unknown;
  onClose: () => void;
  onUpdated: () => Promise<void> | void;
  onMove: (doc: Document) => void;
  onAssistant: (doc: Document) => void;
  onReparse: (doc: Document) => void;
  onReindex: (doc: Document) => void;
  onDelete: (doc: Document) => void;
}

/** 资料库右侧滑出预览抽屉：快速核对正文、改名/改学科/AI 整理，工程信息收在底部。 */
export function DocumentPreviewDrawer({
  document,
  subjects,
  detailHref,
  detailState,
  onClose,
  onUpdated,
  onMove,
  onAssistant,
  onReparse,
  onReindex,
  onDelete,
}: DocumentPreviewDrawerProps) {
  const toast = useToast();
  const [content, setContent] = useState<string>("");
  const [truncated, setTruncated] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [editingTitle, setEditingTitle] = useState(false);
  const [titleDraft, setTitleDraft] = useState("");
  const [saving, setSaving] = useState(false);
  const [closing, setClosing] = useState(false);
  const [contentRevision, setContentRevision] = useState(0);

  const requestClose = useCallback(() => {
    if (closing) return;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      onClose();
      return;
    }
    setClosing(true);
    window.setTimeout(() => {
      setClosing(false);
      onClose();
    }, 260);
  }, [closing, onClose]);

  useEffect(() => {
    if (!document) return;
    setClosing(false);
    setEditingTitle(false);
    setTitleDraft(document.title);
  }, [document]);

  useEffect(() => {
    if (!document) return;
    setContent("");
    setError("");
    setLoading(true);
    let active = true;
    void documentContent(document.id)
      .then((res) => {
        if (!active) return;
        setContent((res.text_clean ?? res.text ?? "").trim());
        setTruncated(Boolean(res.truncated));
      })
      .catch((cause) => {
        if (!active) return;
        setError(cause instanceof Error ? cause.message : "正文加载失败");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => { active = false; };
  }, [document, contentRevision]);

  useEffect(() => {
    if (!document) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") requestClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [document, requestClose]);

  if (!document) return null;

  const subjectName = subjects.find((s) => s.id === document.subject_id)?.name ?? "未分类";

  async function saveTitle() {
    if (!document) return;
    const next = titleDraft.trim();
    if (!next || next === document.title) {
      setEditingTitle(false);
      return;
    }
    setSaving(true);
    try {
      await api.updateDocument(document.id, { title: next });
      toast("标题已更新", "success");
      setEditingTitle(false);
      await onUpdated();
    } catch (cause) {
      toast(cause);
    } finally {
      setSaving(false);
    }
  }

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={`预览：${document.title}`}
      onClick={(event) => { if (event.target === event.currentTarget) requestClose(); }}
      className={`fixed inset-0 z-40 flex justify-end bg-text/25 backdrop-blur-[1px] transition-opacity duration-[260ms] ${closing ? "opacity-0" : "animate-fade-in opacity-100"}`}
    >
      <aside className={`${closing ? "animate-drawer-right-out" : "animate-drawer-right"} flex h-full w-full max-w-[560px] flex-col border-l border-line bg-right-pane shadow-float`}>
        {/* 顶部标题区 */}
        <div className="flex shrink-0 items-start justify-between gap-3 border-b border-line px-5 py-4">
          <div className="min-w-0 flex-1">
            {editingTitle ? (
              <div className="flex items-center gap-2">
                <input
                  autoFocus
                  value={titleDraft}
                  disabled={saving}
                  onChange={(e) => setTitleDraft(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") void saveTitle();
                    if (e.key === "Escape") setEditingTitle(false);
                  }}
                  className="h-9 min-w-0 flex-1 rounded-control border border-control bg-canvas px-2.5 text-sm font-medium"
                />
                <Button variant="secondary" className="!min-h-9 !px-2.5" busy={saving} onClick={() => void saveTitle()}>
                  <Check size={15} />
                </Button>
              </div>
            ) : (
              <div className="flex items-start gap-2">
                <h2 className="min-w-0 flex-1 break-words text-base font-semibold text-text">{document.title}</h2>
                <button
                  type="button"
                  title="重命名资料"
                  onClick={() => setEditingTitle(true)}
                  className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-row text-muted hover:bg-surface hover:text-text"
                >
                  <Pencil size={14} />
                </button>
              </div>
            )}
            <p className="mt-1 text-xs text-muted">所属学科：{subjectName}</p>
          </div>
          <div className="flex shrink-0 items-center gap-1">
            <Link
              to={detailHref}
              state={detailState}
              title="打开完整详情页"
              className="flex h-9 items-center gap-1 rounded-control px-2.5 text-xs font-medium text-muted hover:bg-surface hover:text-text"
            >
              详情 <ExternalLink size={13} />
            </Link>
            <button
              type="button"
              aria-label="关闭预览"
              onClick={requestClose}
              className="flex h-9 w-9 items-center justify-center rounded-control text-muted hover:bg-surface hover:text-text"
            >
              <X size={18} />
            </button>
          </div>
        </div>

        {/* 快捷操作条 */}
        <div className="flex shrink-0 flex-wrap items-center gap-2 border-b border-line bg-surface/40 px-5 py-2.5">
          <Button variant="secondary" className="!min-h-8 !px-3 text-xs" onClick={() => onAssistant(document)}>
            <Sparkles size={13} /> 智能整理 / 勘正
          </Button>
          <Button variant="secondary" className="!min-h-8 !px-3 text-xs" onClick={() => onMove(document)}>
            <FolderInput size={13} /> 移动学科
          </Button>
          <Link
            to={document.subject_id ? `/subjects/${encodeURIComponent(document.subject_id)}?tab=courses` : "/subjects"}
            className="inline-flex min-h-8 items-center gap-1.5 rounded-control border border-line bg-ground px-3 text-xs font-medium text-text hover:bg-surface"
          >
            <GraduationCap size={13} /> 去学习课程
          </Link>
          <button
            type="button"
            onClick={() => onDelete(document)}
            className="ml-auto inline-flex min-h-8 items-center gap-1 rounded-control px-2.5 text-xs text-muted hover:bg-surface hover:text-negative"
          >
            <Trash2 size={13} /> 删除
          </button>
        </div>

        {/* 智慧库资料用途与考试阶段备注 */}
        <DocumentProfileEditor documentId={document.id} />

        {/* 正文预览区 */}
        <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-5 py-4">
          {document.source_type === "pdf" && document.status !== "processing" && (
            <PdfWeakPagePanel
              key={document.id}
              documentId={document.id}
              hasWarnings={Boolean(document.warnings?.length)}
              onRepaired={() => {
                setContentRevision((revision) => revision + 1);
                return onUpdated();
              }}
            />
          )}
          {loading ? (
            <Skeleton rows={6} rowClassName="h-5" label="加载正文中…" />
          ) : error ? (
            <p className="text-sm text-negative">{error}</p>
          ) : !content ? (
            <p className="py-8 text-center text-sm text-muted">暂无可预览的正文内容</p>
          ) : (
            <div className="prose-sm max-w-none text-sm leading-relaxed text-text">
              <MarkdownAnswer content={content} />
              {truncated && (
                <p className="mt-4 border-t border-line pt-3 text-xs text-muted">
                  预览已截断，完整内容请点右上角「详情」查看。
                </p>
              )}
            </div>
          )}
        </div>

        {/* 底部低干扰工程信息 */}
        <footer className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-t border-line bg-surface/40 px-5 py-2.5 text-[11px] text-muted">
          <span className="num">
            {document.source_type.toUpperCase()} · {document.chunk_count} 片段 · {document.status === "ready" ? "已就绪" : document.status === "failed" ? "解析失败" : "处理中"}
          </span>
          <div className="flex items-center gap-3">
            <button type="button" onClick={() => onReparse(document)} className="inline-flex items-center gap-1 hover:text-text">
              <RefreshCw size={11} /> 重新解析
            </button>
            <button type="button" onClick={() => onReindex(document)} className="hover:text-text">
              重建索引
            </button>
          </div>
        </footer>
      </aside>
    </div>
  );
}
