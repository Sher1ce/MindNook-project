import { useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { UploadCloud, Search, RotateCw, Trash2, Eye, Globe, Plus } from "lucide-react";
import { api } from "../api/client";
import type { Document, DocumentDetail } from "../api/types";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { Badge } from "../components/Badge";
import { Spinner } from "../components/Spinner";
import { EmptyState } from "../components/EmptyState";
import { Modal } from "../components/Modal";
import { ImportModal, type ImportMode } from "../components/ImportModal";
import { useToast } from "../components/Toast";
export function LibraryPage() {
  const toast = useToast();
  const [params, setParams] = useSearchParams();
  const q = params.get("q") ?? "";
  const tag = params.get("tag") ?? "";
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
  const load = useCallback(async () => {
    const current = ++generation.current;
    setLoading(true);
    try {
      const docs = await api.documents(q, tag);
      if (current !== generation.current) return;
      setDocuments(docs);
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
  }, [q, tag, toast]);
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
    setParams(
      (old) => {
        const next = new URLSearchParams(old);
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
    if (list.some((f) => !/\.(pdf|docx|md|txt)$/i.test(f.name))) {
      toast("仅支持 PDF、DOCX、MD、TXT 文件");
      return;
    }
    setBusy(true);
    setProgress(0);
    try {
      for (let i = 0; i < list.length; i++) {
        try {
          await api.upload(list[i]);
        } catch (error) {
          toast(`${list[i].name}：${error instanceof Error ? error.message : "上传失败"}`);
        }
        setProgress(Math.round(((i + 1) / list.length) * 100));
      }
      await load();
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
          <h1>资料库</h1>
          <p className="mt-2 text-sm text-slate-500">收集资料，构建你的学习知识库</p>
        </div>
        <Button variant="secondary" onClick={() => setMode("web")}>
          <Globe size={16} />
          联网搜索
        </Button>
      </div>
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
        className={`mb-6 cursor-pointer rounded-xl border-2 border-dashed p-8 text-center transition ${drag ? "border-indigo-500 bg-indigo-50" : "border-slate-300 bg-white"} ${busy ? "opacity-60" : "hover:border-indigo-400"}`}
      >
        <UploadCloud className="mx-auto mb-3 text-indigo-600" size={32} />
        <p className="font-medium">拖拽文件到这里，或点击上传</p>
        <p className="mt-2 text-xs text-slate-500">PDF / DOCX / Markdown / TXT · 支持多选</p>
        <input
          ref={fileRef}
          type="file"
          multiple
          accept=".pdf,.docx,.md,.txt"
          disabled={busy}
          className="hidden"
          onChange={(e) => e.target.files && void upload(e.target.files)}
        />
        {progress !== null && (
          <div className="mx-auto mt-4 max-w-sm">
            <p className="mb-2 text-sm">上传并解析中… {progress}%（按文件计）</p>
            <div
              role="progressbar"
              aria-valuenow={progress}
              aria-valuemin={0}
              aria-valuemax={100}
              className="h-2 overflow-hidden rounded bg-slate-100"
            >
              <div className="h-full bg-indigo-600 transition-all" style={{ width: `${progress}%` }} />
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
        <div className="py-12 text-center">
          <Spinner /> 加载资料中…
        </div>
      ) : failed ? (
        <EmptyState title="资料加载失败" action={<Button onClick={() => void load()}>重试</Button>} />
      ) : !documents.length ? (
        <EmptyState
          title={q || tag ? "没有匹配的资料" : "开始建立你的资料库"}
          description="上传文件或导入文本与网页，开始学习"
          action={<Button onClick={() => fileRef.current?.click()}>上传资料</Button>}
        />
      ) : (
        <div className="grid grid-cols-2 gap-4 xl:grid-cols-3">
          {documents.map((doc) => (
            <Card key={doc.id} className="flex flex-col">
              <div className="mb-3 flex items-start justify-between gap-2">
                <h2 className="break-words font-semibold">{doc.title}</h2>
                <Badge>{doc.source_type}</Badge>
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
                <span className="text-slate-500">{doc.chunk_count} 个片段</span>
              </div>
              {doc.error && <p className="mb-2 text-xs text-red-600">{doc.error}</p>}
              <div className="mb-3 flex flex-wrap gap-1">
                {doc.tags.map((t) => (
                  <Badge key={t}>{t}</Badge>
                ))}
              </div>
              <p className="mb-4 mt-auto text-xs text-slate-400">{new Date(doc.created_at).toLocaleString("zh-CN")}</p>
              <div className="flex flex-wrap gap-2 border-t pt-3">
                <Button variant="secondary" disabled={busy} onClick={() => void view(doc.id)}>
                  <Eye size={14} />
                  查看
                </Button>
                <Button
                  variant="secondary"
                  disabled={busy || doc.status === "processing"}
                  onClick={() => void operate(() => api.reindex(doc.id))}
                >
                  <RotateCw size={14} />
                  重建
                </Button>
                <Button
                  variant="danger"
                  disabled={busy}
                  aria-label={`删除 ${doc.title}`}
                  onClick={() => {
                    if (window.confirm(`确定删除“${doc.title}”？此操作无法撤销。`)) void operate(() => api.deleteDocument(doc.id));
                  }}
                >
                  <Trash2 size={14} />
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
      {mode && <ImportModal mode={mode} onClose={() => setMode(null)} onImported={load} />}
      {preview && (
        <Modal title={preview.title} onClose={() => setPreview(null)}>
          <p className="mb-3 text-xs text-slate-400">预览 · {preview.char_count.toLocaleString()} 字</p>
          <div className="whitespace-pre-wrap break-words text-sm leading-7">{preview.preview || "暂无可预览内容"}</div>
        </Modal>
      )}
    </>
  );
}
