import { useRef, useState, type ChangeEvent, type DragEvent } from "react";
import { Link } from "react-router-dom";
import { FileText, Loader2, Upload } from "lucide-react";
import { api } from "../../api/client";
import type { SubjectWorkspaceDocument, SubjectWorkspaceMaterial } from "../../api/types";
import { useToast } from "../Toast";

interface NotebookMaterialsStripProps {
  subjectId: string;
  materials?: SubjectWorkspaceMaterial[];
  documents?: SubjectWorkspaceDocument[];
  onUploaded: () => void;
}

interface NormalizedMaterial {
  id: string;
  title: string;
  status: string;
  pageCount?: number | null;
}

const MAX_VISIBLE = 5;

function toMaterialList(
  materials?: SubjectWorkspaceMaterial[],
  documents?: SubjectWorkspaceDocument[],
): NormalizedMaterial[] {
  if (materials && materials.length > 0) {
    return materials.map((m) => ({
      id: m.id,
      title: m.title,
      status: m.status,
      pageCount: m.page_count,
    }));
  }
  if (documents && documents.length > 0) {
    return documents.map((d) => ({
      id: d.id,
      title: d.title,
      status: d.status,
      pageCount: null,
    }));
  }
  return [];
}

/**
 * 「本笔记本资料」紧凑条：
 * 展示前几份归属资料胶囊 + `+N` 查看全部，并支持点击上传或直接拖入 PDF/文档就地归属本笔记本。
 */
export function NotebookMaterialsStrip({
  subjectId,
  materials,
  documents,
  onUploaded,
}: NotebookMaterialsStripProps) {
  const toast = useToast();
  const inputRef = useRef<HTMLInputElement>(null);
  const [uploading, setUploading] = useState(false);
  const [dragging, setDragging] = useState(false);

  const items = toMaterialList(materials, documents);
  const visible = items.slice(0, MAX_VISIBLE);
  const overflowCount = Math.max(0, items.length - visible.length);

  async function handleFiles(fileList: FileList | File[]) {
    const files = Array.from(fileList);
    if (!files.length || uploading) return;
    setUploading(true);
    let successCount = 0;
    try {
      for (const file of files) {
        try {
          await api.upload(file, "", subjectId, { auto_classify: false });
          successCount += 1;
        } catch (cause) {
          toast(cause);
        }
      }
      if (successCount > 0) {
        toast(
          successCount === 1
            ? `已上传「${files[0].name}」并归属本笔记本`
            : `已上传 ${successCount} 份资料并归属本笔记本`,
          "success",
        );
        onUploaded();
      }
    } finally {
      setUploading(false);
      if (inputRef.current) inputRef.current.value = "";
    }
  }

  function onInputChange(event: ChangeEvent<HTMLInputElement>) {
    if (event.target.files?.length) {
      void handleFiles(event.target.files);
    }
  }

  function onDragOver(event: DragEvent<HTMLElement>) {
    event.preventDefault();
    if (!dragging) setDragging(true);
  }

  function onDragLeave(event: DragEvent<HTMLElement>) {
    if (!event.currentTarget.contains(event.relatedTarget as Node | null)) {
      setDragging(false);
    }
  }

  function onDrop(event: DragEvent<HTMLElement>) {
    event.preventDefault();
    setDragging(false);
    if (event.dataTransfer.files?.length) {
      void handleFiles(event.dataTransfer.files);
    }
  }

  return (
    <section
      aria-label="本笔记本资料"
      onDragOver={onDragOver}
      onDragLeave={onDragLeave}
      onDrop={onDrop}
      className={`rounded-panel border px-3.5 py-2.5 transition-colors ${
        dragging
          ? "border-accent bg-accent-soft/45"
          : "border-line bg-right-pane"
      }`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-[12px] font-medium text-text">
          <FileText size={14} className="text-jade" aria-hidden="true" />
          <span>本笔记本资料</span>
          <span className="num rounded-full bg-surface px-1.5 py-0.5 text-[11px] font-normal text-muted">
            {items.length}
          </span>
          {dragging && (
            <span className="text-[11px] font-medium text-accent">松开即可上传并归属本笔记本</span>
          )}
        </div>

        <div className="flex items-center gap-2">
          <input
            ref={inputRef}
            type="file"
            multiple
            accept=".pdf,.md,.txt,.docx,.pptx"
            onChange={onInputChange}
            className="hidden"
          />
          <button
            type="button"
            disabled={uploading}
            onClick={() => inputRef.current?.click()}
            className="inline-flex h-7 items-center gap-1.5 rounded-control border border-control bg-ground px-2.5 text-[12px] font-medium text-text transition-colors hover:border-accent/50 hover:text-accent disabled:opacity-60"
          >
            {uploading ? (
              <Loader2 size={12} className="animate-spin" aria-hidden="true" />
            ) : (
              <Upload size={12} aria-hidden="true" />
            )}
            <span>{uploading ? "上传中…" : "上传 / 拖入 PDF"}</span>
          </button>
          <Link
            to={`/library?subject_id=${encodeURIComponent(subjectId)}`}
            className="text-[12px] text-muted transition-colors hover:text-accent"
          >
            资料库
          </Link>
        </div>
      </div>

      {visible.length > 0 ? (
        <div className="mt-2 flex flex-wrap items-center gap-1.5">
          {visible.map((item) => (
            <Link
              key={item.id}
              to={`/library/document/${encodeURIComponent(item.id)}`}
              title={item.title}
              className="inline-flex max-w-[220px] items-center gap-1.5 rounded-full border border-rule bg-ground px-2.5 py-1 text-[12px] text-text transition-colors hover:border-accent/40 hover:text-accent"
            >
              <span className="min-w-0 truncate">{item.title}</span>
              {item.status === "processing" && (
                <span className="shrink-0 text-[10px] text-amber">解析中</span>
              )}
              {item.status === "failed" && (
                <span className="shrink-0 text-[10px] text-cinnabar">失败</span>
              )}
              {typeof item.pageCount === "number" && item.pageCount > 0 && (
                <span className="num shrink-0 text-[10px] text-muted">{item.pageCount}p</span>
              )}
            </Link>
          ))}
          {overflowCount > 0 && (
            <Link
              to={`/library?subject_id=${encodeURIComponent(subjectId)}`}
              className="num inline-flex items-center rounded-full bg-surface px-2.5 py-1 text-[12px] font-medium text-muted transition-colors hover:bg-accent-soft hover:text-accent"
            >
              +{overflowCount} 查看全部
            </Link>
          )}
        </div>
      ) : (
        <p className="mt-1.5 text-[12px] text-muted">
          暂未绑定资料，点击右侧按钮或直接将 PDF 讲义拖入此处，后续本笔记本提问会自动检索依据。
        </p>
      )}
    </section>
  );
}
