import { ClassificationFlow } from "../components/ClassificationFlow";
import { CreateChapter, DocumentChapter } from "../components/ChapterControls";
import { lazy, Suspense, useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { UploadCloud, Search, RotateCw, Trash2, Eye, Globe, Plus, MoreHorizontal, Package } from "lucide-react";
import { api, documentRawUrl } from "../api/client";
import { imageFileError, isSupportedImage } from "../utils/imageFiles";
import type { Document, DocumentDetail, Subject, Chapter } from "../api/types";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { Badge } from "../components/Badge";
import { Skeleton } from "../components/Skeleton";
import { Spinner } from "../components/Spinner";
import { EmptyState } from "../components/EmptyState";
import { Modal } from "../components/Modal";
import { ImportModal, type ImportMode } from "../components/ImportModal";
import { useToast } from "../components/Toast";
import { SubjectModal } from "../components/SubjectModal";
import { DocumentSummarySection } from "../components/DocumentSummarySection";
import { MarkdownAnswer } from "../components/MarkdownAnswer";
const KnowledgePacksModal = lazy(() => import("../components/KnowledgePacksModal").then(module => ({ default: module.KnowledgePacksModal })));
export function LibraryPage() {
  const toast = useToast();
  const [showPacks, setShowPacks] = useState(false);
  const [params, setParams] = useSearchParams();
  const q = params.get("q") ?? "";
  const tag = params.get("tag") ?? "";
  const subjectId = params.get("subject") || undefined;
  const uploadSubjectId = subjectId === "none" ? undefined : subjectId;
  const chapterId = params.get("chapter") ?? "";
  const [chapters, setChapters] = useState<Chapter[]>([]);
  const [chapterError, setChapterError] = useState("");
  const [chapterRetry, setChapterRetry] = useState(0);
  const [creatingChapter, setCreatingChapter] = useState(false);
  const [classifiedDocuments, setClassifiedDocuments] = useState<Document[]>([]);
  const [resolvedClassifications, setResolvedClassifications] = useState<string[]>([]);
  const pendingClassification = classifiedDocuments.find((d) => (d.needs_confirmation || d.classification?.needs_confirmation) && !resolvedClassifications.includes(d.id));
  const visibleDocuments = (docs: Document[]) => docs.filter((doc) => !chapterId || doc.chapter_id === chapterId);
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [subjectsFailed, setSubjectsFailed] = useState(false);
  const [creatingSubject, setCreatingSubject] = useState(false);
  const [menu, setMenu] = useState<string | null>(null);
  const [moving, setMoving] = useState<Document | null>(null);
  const [destination, setDestination] = useState("");
  const activeSubject = subjects.find((subject) => subject.id === subjectId);
  const [documents, setDocuments] = useState<Document[]>([]);
  const [allTags, setAllTags] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [drag, setDrag] = useState(false);
  const [progress, setProgress] = useState<number | null>(null);
  const [mode, setMode] = useState<ImportMode | null>(null);
  const [preview, setPreview] = useState<DocumentDetail | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const generation = useRef(0);
  const loadSubjects = useCallback(async () => {
    try {
      setSubjects(await api.listSubjects());
      setSubjectsFailed(false);
    } catch (error) {
      setSubjectsFailed(true);
      toast(error);
    }
  }, [toast]);
  useEffect(() => { void loadSubjects(); }, [loadSubjects]);
  useEffect(() => {
    let active = true;
    setChapters([]); setChapterError("");
    if (!uploadSubjectId) return;
    void api.listChapters(uploadSubjectId).then((data) => { if (active) setChapters(data); }).catch((error: unknown) => { if (active) setChapterError(error instanceof Error ? error.message : "章节加载失败"); });
    return () => { active = false; };
  }, [uploadSubjectId, chapterRetry]);
  function received(document: Document) {
    if (document.classification || document.needs_confirmation) setClassifiedDocuments((old) => [document, ...old.filter((d) => d.id !== document.id)]);
  }
  const load = useCallback(async () => {
    const current = ++generation.current;
    setLoading(true);
    try {
      const docs = await api.listDocuments({ q, tag, subjectId });
      if (current !== generation.current) return;
      setDocuments([...docs].sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at)));
      setAllTags((old) => Array.from(new Set([...old, ...docs.flatMap((d) => d.tags)])));
      setFailed(false);
    } catch (error) {
      if (current === generation.current) {
        toast(error);
        setFailed(true);
      }
    } finally {
      if (current === generation.current) setLoading(false);
    }
  }, [q, tag, subjectId, toast]);
  useEffect(() => {
    const timer = setTimeout(() => void load(), 250);
    return () => {
      clearTimeout(timer);
      generation.current++;
    };
  }, [load]);
  useEffect(() => {
    if (!documents.some((d) => d.status === "processing")) return;
    const timer = setInterval(() => void load(), 5000);
    return () => clearInterval(timer);
  }, [documents, load]);
  function filter(key: string, value: string) {
    if (key === "subject") setCreatingChapter(false);
    setParams(
      (old) => {
        const next = new URLSearchParams(old);
        if (key === "subject") next.delete("chapter");
        if (value) next.set(key, value);
        else next.delete(key);
        return next;
      },
      { replace: true },
    );
  }
  async function upload(files: FileList | File[]) {
    if (busy) return;
    const list = Array.from(files);
    if (!list.length) return;
    if (list.some((f) => !/\.(pdf|docx|md|txt)$/i.test(f.name) && !isSupportedImage(f))) {
      toast("仅支持 PDF、Word（DOCX）、Markdown、TXT 和 PNG / JPEG / WebP / BMP 图片");
      return;
    }
    for (const file of list.filter(isSupportedImage)) {
      const error = imageFileError(file);
      if (error) { toast(`${file.name}：${error}`); return; }
    }
    setBusy(true);
    setProgress(0);
    try {
      for (let i = 0; i < list.length; i++) {
        try {
          received(await api.upload(list[i], "", uploadSubjectId, { auto_classify: true, ...(chapterId ? { chapter_id: chapterId } : {}) }));
        } catch (error) {
          toast(`${list[i].name}：${error instanceof Error ? error.message : "上传失败"}`);
        }
        setProgress(Math.round(((i + 1) / list.length) * 100));
      }
      await load();
      await loadSubjects();
    } finally {
      setBusy(false);
      setProgress(null);
      if (fileRef.current) fileRef.current.value = "";
    }
  }
  async function operate(action: () => Promise<unknown>) {
    setBusy(true);
    try {
      await action();
      await load();
      await loadSubjects();
    } catch (error) {
      toast(error);
    } finally {
      setBusy(false);
    }
  }
  async function view(key: string) {
    setBusy(true);
    try {
      setPreview(await api.document(key));
    } catch (error) {
      toast(error);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <div className="page-heading">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">资料库</h1>
          <p className="page-subtitle">收集资料，构建你的学习知识库</p>
        </div>
        <div className="flex flex-wrap gap-2">
        <Button variant="secondary" onClick={() => setShowPacks(true)}><Package size={16} />知识包</Button>
        <Button variant="secondary" onClick={() => setMode("web")}>
          <Globe size={16} />
          联网搜索
        </Button>
        </div>
      </div>
      {classifiedDocuments.map((document) => <div key={document.id}><p className="mb-1 text-xs text-slate-500">{document.title}</p><ClassificationFlow response={document} recordId={document.id} kind="document" automatic canConfirm={!mode && !busy && (!pendingClassification || pendingClassification.id === document.id)} onResolved={() => setResolvedClassifications((old) => [...old, document.id])} onUpdated={async () => { await load(); await loadSubjects(); setChapterRetry((n) => n + 1); }} /></div>)}
      {subjectId ? (
        <div className="mb-6 flex flex-wrap items-center gap-4 rounded-xl border border-slate-200 bg-slate-50 p-5">
          <span className="text-3xl">{subjectId === "none" ? "📂" : activeSubject?.icon ?? "📘"}</span>
          <div className="min-w-0 flex-1">
            <h2 className="break-words font-semibold">{subjectId === "none" ? "未分类资料" : activeSubject?.name ?? "学科资料"}</h2>
            <p className="mt-1 break-words text-sm text-slate-500">{subjectId === "none" ? "尚未归入学科的资料" : activeSubject?.description}</p>
          </div>
          <Button variant="secondary" onClick={() => filter("subject", "")}>返回全部</Button>
        </div>
      ) : (
        <div className="mb-6 flex items-center gap-2 overflow-x-auto pb-2" aria-label="按学科筛选">
          <Button className="shrink-0 rounded-full" onClick={() => filter("subject", "")}>全部资料</Button>
          {subjects.map((subject) => <Button key={subject.id} variant="secondary" className="num shrink-0 rounded-full" onClick={() => filter("subject", subject.id)}>{subject.icon} {subject.name}（{subject.document_count}）</Button>)}
          <Button variant="secondary" className="shrink-0 rounded-full" onClick={() => filter("subject", "none")}>未分类</Button>
          <Button variant="secondary" className="shrink-0 rounded-full" onClick={() => setCreatingSubject(true)}><Plus size={14} />新建</Button>
        </div>
      )}
      {uploadSubjectId && <div className="mb-5 flex flex-wrap gap-2" aria-label="按章节筛选">
        <Button variant={chapterId ? "secondary" : "primary"} className="rounded-full" onClick={() => filter("chapter", "")}>全部章节</Button>
        {chapters.map((chapter) => <Button key={chapter.id} variant={chapterId === chapter.id ? "primary" : "secondary"} className="rounded-full" onClick={() => filter("chapter", chapter.id)}>{chapter.name}</Button>)}
        <Button variant="secondary" className="rounded-full" onClick={() => setCreatingChapter(true)}>＋新建章节</Button>
        {chapterError && <p role="alert" className="text-sm text-red-600">{chapterError} <button className="transition-[transform,background-color,border-color,color,opacity] duration-150 ease-out active:scale-[0.98] motion-reduce:transition-none motion-reduce:active:scale-100 disabled:active:scale-100 underline" onClick={() => setChapterRetry((n) => n + 1)}>重试</button></p>}
      </div>}
      {creatingChapter && uploadSubjectId && <CreateChapter key={uploadSubjectId} subjectId={uploadSubjectId} onClose={() => setCreatingChapter(false)} onCreated={() => { setCreatingChapter(false); setChapterRetry((n) => n + 1); }} />}
      {subjectsFailed && <p className="mb-4 text-sm text-red-600">学科加载失败，<button className="transition-[transform,background-color,border-color,color,opacity] duration-150 ease-out active:scale-[0.98] motion-reduce:transition-none motion-reduce:active:scale-100 disabled:active:scale-100 underline" onClick={() => void loadSubjects()}>重试</button></p>}
      <div
        role="button"
        tabIndex={busy ? -1 : 0}
        aria-disabled={busy}
        aria-label="上传学习资料"
        onKeyDown={(e) => {
          if (!busy && (e.key === "Enter" || e.key === " ")) {
            e.preventDefault();
            fileRef.current?.click();
          }
        }}
        onClick={() => !busy && fileRef.current?.click()}
        onDragOver={(e) => {
          e.preventDefault();
          if (!busy) setDrag(true);
        }}
        onDragLeave={() => setDrag(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDrag(false);
          void upload(e.dataTransfer.files);
        }}
        className={`mb-6 cursor-pointer rounded-xl border-2 border-dashed p-8 text-center transition-colors duration-150 ease-out ${drag ? "border-indigo-400 bg-indigo-50" : "border-slate-300 bg-white"} ${busy ? "opacity-60" : "hover:border-indigo-400"}`}
      >
        <UploadCloud className="mx-auto mb-3 text-indigo-600" size={32} />
        <p className="font-medium">拖拽文件到这里，或点击上传</p>
        <p className="mt-2 text-xs text-slate-500">PDF / Word / Markdown / 图片 等 · 支持多选，单张图片 ≤ 10MB</p>
        <input
          ref={fileRef}
          type="file"
          multiple
          accept=".pdf,.docx,.md,.txt,.png,.jpg,.jpeg,.webp,.bmp"
          disabled={busy}
          className="hidden"
          onChange={(e) => e.target.files && void upload(e.target.files)}
        />
        {progress !== null && (
          <div className="mx-auto mt-4 max-w-sm">
            <p className="num mb-2 text-sm">上传并解析中… {progress}%（按文件计）</p>
            <div
              role="progressbar"
              aria-valuenow={progress}
              aria-valuemin={0}
              aria-valuemax={100}
              className="h-2 overflow-hidden rounded bg-slate-100"
            >
              <div className="h-full bg-slate-500 transition-colors duration-150 ease-out" style={{ width: `${progress}%` }} />
            </div>
          </div>
        )}
      </div>
      <div className="mb-6 flex flex-wrap items-center gap-2">
        <label className="relative min-w-48 flex-1">
          <Search size={16} className="absolute left-3 top-3 text-slate-400" />
          <input
            aria-label="搜索资料"
            className="w-full !pl-9"
            placeholder="搜索资料…"
            value={q}
            onChange={(e) => filter("q", e.target.value)}
          />
        </label>
        <select aria-label="标签筛选" value={tag} onChange={(e) => filter("tag", e.target.value)}>
          <option value="">全部标签</option>
          {allTags.map((t) => (
            <option key={t}>{t}</option>
          ))}
        </select>
        {(["text", "url", "arxiv"] as const).map((m, i) => (
          <Button key={m} variant="secondary" disabled={busy} onClick={() => setMode(m)}>
            <Plus size={14} />
            {["粘贴文本", "网页链接", "arXiv 检索"][i]}
          </Button>
        ))}
      </div>
      {loading ? (
        <Skeleton rowClassName="h-48" label="加载资料中…" />
      ) : failed ? (
        <EmptyState title="资料加载失败" action={<Button onClick={() => void load()}>重试</Button>} />
      ) : !visibleDocuments(documents).length ? (
        <EmptyState
          title={q || tag ? "没有匹配的资料" : "开始建立你的资料库"}
          description="上传文件或导入文本与网页，开始学习"
          action={<Button onClick={() => fileRef.current?.click()}>上传资料</Button>}
        />
      ) : (
        <div className="grid grid-cols-2 gap-4 xl:grid-cols-3">
          {visibleDocuments(documents).map((doc) => (
            <Card key={doc.id} className="flex min-w-0 flex-col">
              <div className="mb-3 flex items-start justify-between gap-2">
                <h2 className="min-w-0 flex-1 truncate font-semibold" title={doc.title}>{doc.title}</h2>
                <div className="flex max-w-[60%] flex-wrap items-center justify-end gap-1">
                  {doc.source_type === "archive" ? <span className="rounded bg-slate-100 px-2 py-1 text-xs text-slate-500">归档</span> : <Badge>{doc.source_type === "image" ? "图片" : doc.source_type}</Badge>}
                  {doc.chapter_name && <Badge>{doc.chapter_name}</Badge>}
                  {doc.subject_name && (() => {
                    const color = subjects.find((subject) => subject.id === doc.subject_id)?.color ?? "#6366f1";
                    return <span className="max-w-full truncate rounded px-2 py-0.5 text-xs" title={doc.subject_name} style={{ color, backgroundColor: `${color}1a` }}>{doc.subject_name}</span>;
                  })()}
                </div>
                <div className="relative shrink-0" onBlur={(event) => { if (!event.currentTarget.contains(event.relatedTarget)) setMenu(null); }} onKeyDown={(event) => { if (event.key === "Escape") setMenu(null); }}>
                  <Button variant="secondary" className="!p-1" disabled={busy} aria-label={`${doc.title} 的操作`} aria-expanded={menu === doc.id} onClick={() => setMenu(menu === doc.id ? null : doc.id)}><MoreHorizontal size={16} /></Button>
                  {menu === doc.id && <div className="absolute right-0 z-10 mt-1 w-36 rounded-lg bg-white p-1 shadow-float">
                    <button className="transition-[transform,background-color,border-color,color,opacity] duration-150 ease-out active:scale-[0.98] motion-reduce:transition-none motion-reduce:active:scale-100 disabled:active:scale-100 w-full rounded px-3 py-2 text-left text-sm hover:bg-slate-50" onClick={() => { setMoving(doc); setDestination(doc.subject_id ?? ""); setMenu(null); }}>移动到学科</button>
                  </div>}
                </div>
              </div>
              <div className="mb-3 flex items-center gap-2 text-xs">
                <Badge danger={doc.status === "failed"}>
                  {doc.status === "processing" ? (
                    <>
                      <Spinner />
                      处理中
                    </>
                  ) : doc.status === "failed" ? (
                    "处理失败"
                  ) : (
                    "已就绪"
                  )}
                </Badge>
                <span className="num text-slate-500">{doc.chunk_count} 个片段</span>
              </div>
              {doc.error && <p className="mb-2 text-xs text-red-600">{doc.error}</p>}
              <div className="mb-3 flex flex-wrap gap-1">
                {doc.tags.map((t) => (
                  <Badge key={t}>{t}</Badge>
                ))}
              </div>
              <p className="num mb-4 mt-auto text-xs text-slate-500">{new Date(doc.created_at).toLocaleString("zh-CN")}</p>
              <div className="flex flex-wrap gap-2 border-t border-slate-200/70 pt-3">
                <Button variant="secondary" className="!gap-1 !px-2 !py-1 !text-xs" disabled={busy} onClick={() => void view(doc.id)}>
                  <Eye size={14} />
                  查看
                </Button>
                <Button
                  variant="secondary"
                  className="!gap-1 !px-2 !py-1 !text-xs"
                  disabled={busy || doc.status === "processing"}
                  onClick={() => void operate(() => api.reindex(doc.id))}
                >
                  <RotateCw size={14} />
                  重建
                </Button>
                <Button
                  variant="secondary"
                  className="!gap-1 !px-2 !py-1 !text-xs hover:!border-red-200 hover:!bg-red-50 hover:!text-red-600"
                  disabled={busy}
                  aria-label={`删除 ${doc.title}`}
                  onClick={() => {
                    if (window.confirm(`确定删除“${doc.title}”？此操作无法撤销。`)) void operate(() => api.deleteDocument(doc.id));
                  }}
                >
                  <Trash2 size={14} />
                  删除
                </Button>
              </div>
            </Card>
          ))}
        </div>
      )}
      {busy && progress === null && (
        <p role="status" className="my-3 text-sm text-slate-500">
          <Spinner /> 操作中…
        </p>
      )}
      {mode && <ImportModal mode={mode} subjectId={uploadSubjectId} onClose={() => setMode(null)} onImported={async (document) => { received(document); await load(); await loadSubjects(); setChapterRetry((n) => n + 1); }} />}
      {showPacks && <Suspense fallback={<p role="status">正在打开知识包…</p>}><KnowledgePacksModal onClose={() => setShowPacks(false)} onInstalled={async () => { await load(); await loadSubjects(); setChapterRetry(n => n + 1); }} /></Suspense>}
      {creatingSubject && <SubjectModal onClose={() => setCreatingSubject(false)} onSaved={() => void loadSubjects()} />}
      {moving && <Modal title={`移动“${moving.title}”到学科`} onClose={() => !busy && setMoving(null)}>
        <form className="space-y-4" onSubmit={(event) => {
          event.preventDefault();
          void operate(async () => {
            await api.updateDocument(moving.id, { subjectId: destination || null, chapter_id: null });
            setMoving(null);
          });
        }}>
          <label className="block text-sm">目标学科
            <select className="mt-2 w-full" disabled={busy} value={destination} onChange={(event) => setDestination(event.target.value)}>
              <option value="">未分类</option>
              {subjects.map((subject) => <option key={subject.id} value={subject.id}>{subject.icon} {subject.name}</option>)}
            </select>
          </label>
          <div className="flex justify-end gap-2"><Button variant="secondary" disabled={busy} onClick={() => setMoving(null)}>取消</Button><Button type="submit" busy={busy}>移动</Button></div>
        </form>
      </Modal>}
      {preview && (
        <Modal title={preview.title} onClose={() => setPreview(null)}>
          <DocumentChapter key={preview.id} document={preview} onUpdated={(updated) => { setPreview(updated); void load(); setChapterRetry((n) => n + 1); }} />
          <p className="num mb-3 text-xs text-slate-500">预览 · {preview.char_count.toLocaleString()} 字</p>
          {preview.source_type === "image" && preview.raw_available && (
            <img src={documentRawUrl(preview.id)} alt={preview.title} className="mb-4 max-h-96 max-w-full rounded object-contain" />
          )}
          {preview.source_type === "archive" ? <MarkdownAnswer content={preview.preview || "暂无可预览内容"} /> : <div className="whitespace-pre-wrap break-words text-sm leading-7">{preview.preview || "暂无可预览内容"}</div>}
          <DocumentSummarySection key={preview.id} document={preview} onStatus={(status) => {
            setDocuments((old) => old.map((doc) => doc.id === preview.id ? { ...doc, summary_status: status } : doc));
            setPreview((old) => old?.id === preview.id ? { ...old, summary_status: status } : old);
          }} />
        </Modal>
      )}
    </>
  );
}
