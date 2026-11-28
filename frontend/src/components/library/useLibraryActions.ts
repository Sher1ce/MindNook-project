import { useState } from "react";
import { api } from "../../api/client";
import type { Document } from "../../api/types";
import { imageFileError, isSupportedImage } from "../../utils/imageFiles";
import type { useToast } from "../Toast";
import { excludeLegacyPpt } from "./LibraryUploadZone";

interface LibraryActionOptions {
  uploadSubjectId?: string;
  chapterId: string;
  toast: ReturnType<typeof useToast>;
  refresh: () => void;
  loadSubjects: () => Promise<void>;
}

export function useLibraryActions({ uploadSubjectId, chapterId, toast, refresh, loadSubjects }: LibraryActionOptions) {
  const [busy, setBusy] = useState(false);
  const [uploadState, setUploadState] = useState<{ pct: number; label: string } | null>(null);
  const [uploadFailures, setUploadFailures] = useState<{ file: File; error: string }[]>([]);
  const [selected, setSelected] = useState<Set<string>>(() => new Set());
  const [classifiedDocuments, setClassifiedDocuments] = useState<Document[]>([]);
  const [resolvedClassifications, setResolvedClassifications] = useState<string[]>([]);
  const pendingClassification = classifiedDocuments.find((d) => (d.needs_confirmation || d.classification?.needs_confirmation) && !resolvedClassifications.includes(d.id));

  function received(document: Document) {
    if (document.classification || document.needs_confirmation) setClassifiedDocuments((old) => [document, ...old.filter((d) => d.id !== document.id)]);
  }

  async function upload(files: FileList | File[]) {
    if (busy) return;
    const list = excludeLegacyPpt(files, toast);
    if (!list.length) return;
    if (list.some((f) => !/\.(pdf|docx|pptx|md|txt|html?)$/i.test(f.name) && !isSupportedImage(f))) {
      toast("仅支持 PDF、Word（DOCX）、PPTX、Markdown、TXT、HTML 和 PNG / JPEG / WebP / BMP 图片");
      return;
    }
    for (const file of list.filter(isSupportedImage)) {
      const error = imageFileError(file);
      if (error) { toast(`${file.name}：${error}`); return; }
    }
    setBusy(true);
    setUploadFailures((old) => old.filter((failure) => !list.includes(failure.file)));
    let queued = 0;
    try {
      for (let i = 0; i < list.length; i++) {
        setUploadState({ pct: Math.round((i / list.length) * 100), label: `正在上传第 ${i + 1}/${list.length} 份：${list[i].name}` });
        try {
          const uploaded = await api.upload(list[i], "", uploadSubjectId, {
            auto_classify: true, background: true, ...(chapterId ? { chapter_id: chapterId } : {}),
          });
          received(uploaded);
          if (uploaded.status === "processing") queued += 1;
        } catch (error) {
          const message = error instanceof Error ? error.message : "上传失败，请重试。";
          setUploadFailures((old) => [...old, { file: list[i], error: message }]);
          toast(`${list[i].name}：${message}`);
        }
        setUploadState({ pct: Math.round(((i + 1) / list.length) * 100), label: `已提交 ${i + 1}/${list.length} 份` });
      }
      if (queued > 0) toast(`已将 ${queued} 份资料加入后台解析队列，完成后将自动刷新`, "success");
      refresh();
      await loadSubjects();
    } finally {
      setBusy(false); setUploadState(null);
    }
  }
  async function operate(action: () => Promise<unknown>) {
    setBusy(true);
    try {
      await action();
      refresh();
      await loadSubjects();
    } catch (error) {
      toast(error);
    } finally {
      setBusy(false);
    }
  }
  function repairWeakPages(doc: Document) {
    return operate(async () => {
      const { repaired_pages, remaining_weak_pages, warnings } = await api.repairWeakPages(doc.id);
      const remaining = remaining_weak_pages.length;
      const result = repaired_pages.length
        ? `已补识 ${repaired_pages.length} 页（第 ${repaired_pages.join("、")} 页）`
        : remaining ? "本次补识未修复任何页面" : "未发现需补识的缺字或空白弱页";
      const cleared = !warnings.length && doc.warnings?.length ? "，解析警告已消除" : "";
      toast(`${result}，剩余 ${remaining} 页弱页${cleared}`, "success");
    });
  }

  function toggleSelect(id: string, checked: boolean) {
    setSelected((old) => {
      const next = new Set(old);
      if (checked) next.add(id); else next.delete(id);
      return next;
    });
  }
  function selectMany(ids: string[], checked: boolean) {
    setSelected((old) => {
      const next = new Set(old);
      for (const id of ids) { if (checked) next.add(id); else next.delete(id); }
      return next;
    });
  }
  async function runBulk(kind: "reparse" | "reindex") {
    const ids = [...selected];
    if (!ids.length || busy) return;
    setBusy(true);
    try {
      const results = await Promise.allSettled(ids.map((id) => kind === "reparse" ? api.reparse(id) : api.reindex(id)));
      const ok = results.filter((result) => result.status === "fulfilled").length;
      toast(`${ok} / ${ids.length} 份${kind === "reparse" ? "已重新解析" : "已重建索引"}`, ok === ids.length ? "success" : "error");
      setSelected(new Set());
      refresh();
      await loadSubjects();
    } finally { setBusy(false); }
  }
  async function runBulkDelete() {
    const ids = [...selected];
    if (!ids.length) return;
    setBusy(true);
    try {
      const results = await Promise.allSettled(ids.map((id) => api.deleteDocument(id)));
      const ok = results.filter((result) => result.status === "fulfilled").length;
      toast(ok === ids.length ? `已删除 ${ok} 份资料` : `${ok} / ${ids.length} 份已删除，其余失败`, ok === ids.length ? "success" : "error");
      setSelected(new Set());
      refresh();
      await loadSubjects();
    } finally { setBusy(false); }
  }

  return {
    busy, uploadState, uploadFailures, upload, operate, repairWeakPages,
    classifiedDocuments, pendingClassification, setResolvedClassifications, received,
    selected, setSelected, toggleSelect, selectMany, runBulk, runBulkDelete,
  };
}
