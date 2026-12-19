import { useEffect, useRef, useState } from "react";
import { api } from "../../api/client";
import type { Document, UploadInspectResult } from "../../api/types";
import { imageFileError, isSupportedImage } from "../../utils/imageFiles";
import type { useToast } from "../Toast";
import type { LargeUploadDecision } from "./LargeUploadDialog";
import { excludeLegacyPpt } from "./LibraryUploadZone";
import { notifyCourseDraftsChanged } from "../courses/CourseDraftBanner";

export interface UploadClassificationItem {
  document: Document;
  phase: "processing" | "loading_detail" | "ready" | "failed";
  submittedAtLoadSeq: number;
  manualLocked: boolean;
  error?: string;
}

interface LibraryActionOptions {
  uploadSubjectId?: string;
  chapterId: string;
  documents: Document[];
  loadSeq: number;
  hasProcessing: boolean;
  toast: ReturnType<typeof useToast>;
  refresh: () => void;
  loadSubjects: () => Promise<void>;
  onDetailResolved?: () => void;
}

export function useLibraryActions({
  uploadSubjectId,
  chapterId,
  documents,
  loadSeq,
  hasProcessing,
  toast,
  refresh,
  loadSubjects,
  onDetailResolved,
}: LibraryActionOptions) {
  const [busy, setBusy] = useState(false);
  const [uploadState, setUploadState] = useState<{ pct: number; label: string } | null>(null);
  const [uploadFailures, setUploadFailures] = useState<{ file: File; error: string }[]>([]);
  const [selected, setSelected] = useState<Set<string>>(() => new Set());
  const [uploadItems, setUploadItems] = useState<UploadClassificationItem[]>([]);
  const [resolvedClassifications, setResolvedClassifications] = useState<string[]>([]);
  const [largeUploadPrompt, setLargeUploadPrompt] = useState<{
    inspection: UploadInspectResult;
    resolve: (decision: LargeUploadDecision) => void;
  } | null>(null);
  const largePromptResolveRef = useRef<((decision: LargeUploadDecision) => void) | null>(null);
  const loadSeqRef = useRef(loadSeq);
  loadSeqRef.current = loadSeq;
  const mountedRef = useRef(true);
  const inFlightDetailRef = useRef<Set<string>>(new Set());
  const manualLockedIdsRef = useRef<Set<string>>(new Set());
  const onDetailResolvedRef = useRef(onDetailResolved);
  onDetailResolvedRef.current = onDetailResolved;

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      largePromptResolveRef.current?.("cancel");
      largePromptResolveRef.current = null;
    };
  }, []);

  function confirmLargeUpload(inspection: UploadInspectResult): Promise<LargeUploadDecision> {
    return new Promise((resolve) => {
      const done = (decision: LargeUploadDecision) => {
        largePromptResolveRef.current = null;
        setLargeUploadPrompt(null);
        resolve(decision);
      };
      largePromptResolveRef.current = done;
      setLargeUploadPrompt({ inspection, resolve: done });
    });
  }

  const classifiedDocuments = uploadItems
    .filter((item) => item.phase === "ready")
    .map((item) => item.document);
  const pendingClassification = uploadItems.find(
    (item) =>
      item.phase === "ready" &&
      !item.manualLocked &&
      (item.document.needs_confirmation || item.document.classification?.needs_confirmation) &&
      !resolvedClassifications.includes(item.document.id),
  )?.document;

  function received(document: Document) {
    const manualLocked = manualLockedIdsRef.current.has(document.id);
    if (document.status === "processing") {
      setUploadItems((old) => [
        { document, phase: "processing", submittedAtLoadSeq: loadSeqRef.current, manualLocked },
        ...old.filter((item) => item.document.id !== document.id),
      ]);
      return;
    }
    if (document.status === "failed") {
      setUploadItems((old) => [
        { document, phase: "failed", submittedAtLoadSeq: loadSeqRef.current, manualLocked: false, error: document.error || "导入失败，请重试。" },
        ...old.filter((item) => item.document.id !== document.id),
      ]);
      return;
    }
    if (document.classification || document.needs_confirmation) {
      setUploadItems((old) => {
        const existing = old.find((item) => item.document.id === document.id);
        if (existing?.manualLocked || manualLocked) return old;
        return [
          { document, phase: "ready", submittedAtLoadSeq: loadSeqRef.current, manualLocked: false },
          ...old.filter((item) => item.document.id !== document.id),
        ];
      });
    }
  }

  function markManualSelection(documentId: string, patch?: { subjectId?: string | null; chapterId?: string | null }) {
    manualLockedIdsRef.current.add(documentId);
    setResolvedClassifications((old) => (old.includes(documentId) ? old : [...old, documentId]));
    setUploadItems((old) => old.map((item) => {
      if (item.document.id !== documentId) return item;
      return {
        ...item,
        manualLocked: true,
        document: patch
          ? {
            ...item.document,
            ...(patch.subjectId !== undefined ? { subject_id: patch.subjectId } : {}),
            ...(patch.chapterId !== undefined ? { chapter_id: patch.chapterId } : {}),
            classification: null,
            needs_confirmation: false,
          }
          : item.document,
      };
    }));
  }

  function dismissUploadItem(documentId: string) {
    setResolvedClassifications((old) => (old.includes(documentId) ? old : [...old, documentId]));
    setUploadItems((old) => old.filter((item) => item.document.id !== documentId));
  }

  useEffect(() => {
    if (loadSeq === 0) return;
    const toFetch: UploadClassificationItem[] = [];
    for (const item of uploadItems) {
      if (item.phase !== "processing") continue;
      if (loadSeq <= item.submittedAtLoadSeq) continue;
      const latest = documents.find((doc) => doc.id === item.document.id);
      if (latest && latest.status === "processing") continue;
      if (latest && latest.status === "failed") continue;
      if (!inFlightDetailRef.current.has(item.document.id)) {
        toFetch.push(item);
      }
    }
    const fetchIds = new Set(toFetch.map((item) => item.document.id));
    setUploadItems((old) => {
      let changed = false;
      const next = old.map((item) => {
        const latest = documents.find((doc) => doc.id === item.document.id);
        if (item.phase === "ready" && item.manualLocked && latest && (
          latest.subject_id !== item.document.subject_id ||
          latest.chapter_id !== item.document.chapter_id
        )) {
          changed = true;
          return {
            ...item,
            document: { ...latest, classification: null, needs_confirmation: false },
          };
        }
        if (item.phase !== "processing" || loadSeq <= item.submittedAtLoadSeq) return item;
        if (latest && latest.status === "processing") return item;
        if (latest && latest.status === "failed") {
          changed = true;
          return { ...item, document: latest, phase: "failed" as const, error: latest.error || "后台解析失败，请重试" };
        }
        if (fetchIds.has(item.document.id)) {
          changed = true;
          return { ...item, ...(latest ? { document: latest } : {}), phase: "loading_detail" as const };
        }
        return item;
      });
      return changed ? next : old;
    });

    for (const item of toFetch) {
      const docId = item.document.id;
      inFlightDetailRef.current.add(docId);
      void api.document(docId)
        .then((detail) => {
          if (!mountedRef.current) return;
          setUploadItems((old) => old.map((cur) => {
            if (cur.document.id !== docId) return cur;
            if (cur.manualLocked || manualLockedIdsRef.current.has(docId)) {
              return {
                ...cur,
                phase: detail.status === "failed" ? "failed" : "ready",
                manualLocked: true,
                error: detail.status === "failed" ? (detail.error || "后台解析失败，请重试") : undefined,
                document: {
                  ...detail,
                  subject_id: cur.document.subject_id ?? detail.subject_id,
                  chapter_id: cur.document.chapter_id ?? detail.chapter_id,
                  classification: null,
                  needs_confirmation: false,
                },
              };
            }
            if (detail.status === "failed") {
              return { ...cur, document: detail, phase: "failed", error: detail.error || "后台解析失败，请重试" };
            }
            if (detail.status === "processing") {
              return hasProcessing
                ? { ...cur, document: detail, phase: "processing", submittedAtLoadSeq: loadSeq }
                : { ...cur, document: detail, phase: "ready" };
            }
            return { ...cur, document: detail, phase: "ready", error: undefined };
          }));
          if (detail.status === "ready") {
            onDetailResolvedRef.current?.();
            notifyCourseDraftsChanged();
          }
        })
        .catch((err) => {
          if (!mountedRef.current) return;
          const msg = err instanceof Error ? err.message : "获取归类结果失败";
          setUploadItems((old) => old.map((cur) => (
            cur.document.id === docId ? { ...cur, phase: "failed", error: msg } : cur
          )));
        })
        .finally(() => {
          inFlightDetailRef.current.delete(docId);
        });
    }
  }, [loadSeq, documents, hasProcessing, uploadItems]);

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
        const file = list[i];
        const isPdf = /\.pdf$/i.test(file.name);
        const options = { auto_classify: true, background: true, ...(chapterId ? { chapter_id: chapterId } : {}) };
        let decision: LargeUploadDecision = "single";
        if ((isPdf && file.size >= 512 * 1024) || file.size > 10 * 1024 * 1024) {
          setUploadState({ pct: Math.round((i / list.length) * 100), label: `正在预检第 ${i + 1}/${list.length} 份：${file.name}` });
          try {
            const inspection = await api.inspectUpload(file);
            if (inspection.large_warning || inspection.needs_split || inspection.exceeds_single_limit) {
              decision = await confirmLargeUpload(inspection);
              if (decision === "cancel") continue;
            }
          } catch (error) {
            if (file.size > 25 * 1024 * 1024) {
              const message = error instanceof Error ? error.message : "文件过大，预检失败。";
              setUploadFailures((old) => [...old, { file, error: message }]);
              toast(`${file.name}：${message}`);
              continue;
            }
          }
        }
        setUploadState({ pct: Math.round((i / list.length) * 100), label: `正在上传第 ${i + 1}/${list.length} 份：${file.name}` });
        try {
          if (decision === "split") {
            const split = await api.uploadSplit(file, "", uploadSubjectId, options);
            for (const part of split.parts) {
              received(part);
              if (part.status === "processing") queued += 1;
            }
            toast(`已将「${file.name}」按页拆分为 ${split.split_count} 份加入后台解析`, "success");
          } else {
            const uploaded = await api.upload(file, "", uploadSubjectId, options);
            received(uploaded);
            if (uploaded.status === "processing") queued += 1;
          }
        } catch (error) {
          const message = error instanceof Error ? error.message : "上传失败，请重试。";
          setUploadFailures((old) => [...old, { file, error: message }]);
          toast(`${file.name}：${message}`);
        }
        setUploadState({ pct: Math.round(((i + 1) / list.length) * 100), label: `已提交 ${i + 1}/${list.length} 份` });
      }
      if (queued > 0) toast(`已将 ${queued} 份资料加入后台解析队列，完成后将自动刷新`, "success");
      refresh();
      await loadSubjects();
      notifyCourseDraftsChanged();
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
    uploadItems, classifiedDocuments, pendingClassification, setResolvedClassifications,
    received, markManualSelection, dismissUploadItem, largeUploadPrompt,
    selected, setSelected, toggleSelect, selectMany, runBulk, runBulkDelete,
  };
}
