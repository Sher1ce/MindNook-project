import { useState } from "react";
import { api, ApiError } from "../api/client";
import type { ArxivResult, WebResult, Document } from "../api/types";
import { Modal } from "./Modal";
import { Button } from "./Button";
import { Card } from "./Card";
import { EmptyState } from "./EmptyState";
import { useToast } from "./Toast";
import { AiEnhanceCheckbox, documentFileAccept, documentFileFormats } from "./library/LibraryUploadZone";
export type ImportMode = "text" | "url" | "arxiv" | "web";
const titles = { text: "粘贴文本", url: "网页链接", arxiv: "arXiv 检索", web: "联网搜索" };
function domain(url: string) {
  try {
    return new URL(url).hostname;
  } catch {
    return url;
  }
}
export function ImportModal({ mode, onClose, onImported, subjectId }: { mode: ImportMode; onClose: () => void; onImported: (document: Document) => Promise<void>; subjectId?: string }) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const [aiEnhance, setAiEnhance] = useState(false);
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const [tags, setTags] = useState("");
  const [query, setQuery] = useState("");
  const [web, setWeb] = useState<WebResult[]>([]);
  const [arxiv, setArxiv] = useState<ArxivResult[]>([]);
  const [searched, setSearched] = useState(false);
  const [guidance, setGuidance] = useState("");
  const [imported, setImported] = useState<string[]>([]);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const tagList = () =>
    tags
      .split(/[,，]/)
      .map((t) => t.trim())
      .filter(Boolean);
  async function submit() {
    setBusy(true);
    setGuidance("");
    setErrors((old) => ({ ...old, form: "" }));
    try {
      if (mode === "text") {
        const document = await api.text(title.trim(), text, tagList(), subjectId, { auto_classify: true });
        await onImported(document);
        onClose();
      } else if (mode === "url") {
        const document = await api.ingestUrl(query.trim(), tagList(), subjectId, { auto_classify: true });
        await onImported(document);
        onClose();
      } else if (mode === "web") {
        setWeb((await api.searchWeb(query.trim())).results);
        setSearched(true);
      } else {
        setArxiv((await api.searchArxiv(query.trim())).results);
        setSearched(true);
      }
    } catch (error) {
      if (mode === "web" && error instanceof ApiError && error.status === 503) setGuidance(error.detail);
      else {
        if (mode === "text" || mode === "url") setErrors((old) => ({ ...old, form: error instanceof Error ? error.message : "导入失败，请重试。" }));
        toast(error);
      }
    } finally {
      setBusy(false);
    }
  }
  async function ingest(key: string, action: () => Promise<Document>) {
    setBusy(true);
    setErrors((old) => ({ ...old, [key]: "" }));
    try {
      const document = await action();
      setImported((v) => [...v, key]);
      toast("已导入资料", "success");
      await onImported(document);
    } catch (error) {
      setErrors((old) => ({ ...old, [key]: error instanceof Error ? error.message : "导入失败，请重试。" }));
      toast(error);
    } finally {
      setBusy(false);
    }
  }
  async function uploadLocalFile(file: File) {
    setBusy(true);
    setErrors((old) => ({ ...old, file: "" }));
    try {
      const document = await api.uploadDocument(file, tags, subjectId, { auto_classify: true, aiEnhance });
      await onImported(document);
      onClose();
    } catch (error) {
      setErrors((old) => ({ ...old, file: error instanceof Error ? error.message : "上传失败，请重试。" }));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal title={titles[mode]} onClose={onClose}>
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          void submit();
        }}
      >
        {mode === "text" ? (
          <>
            <label className="block text-sm">
              标题
              <input required className="mt-1 w-full" value={title} onChange={(e) => setTitle(e.target.value)} disabled={busy} />
            </label>
            <label className="block text-sm">
              正文
              <textarea required className="mt-1 min-h-48 w-full" value={text} onChange={(e) => setText(e.target.value)} disabled={busy} />
            </label>
          </>
        ) : (
          <label className="block text-sm">
            {mode === "url" ? "网页 URL" : "关键词"}
            <input
              required
              type={mode === "url" ? "url" : "text"}
              className="mt-1 w-full"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              disabled={busy}
              placeholder={mode === "url" ? "https://example.com/article" : "输入检索关键词"}
            />
          </label>
        )}
        {(mode === "text" || mode === "url") && (
          <label className="block text-sm">
            标签（逗号分隔）
            <input className="mt-1 w-full" value={tags} onChange={(e) => setTags(e.target.value)} disabled={busy} />
          </label>
        )}
        {errors.form && <p role="alert" className="break-words text-sm text-negative">{errors.form}</p>}
        <Button type="submit" busy={busy} disabled={mode === "text" ? !title.trim() || !text.trim() : !query.trim()}>
          {mode === "text" || mode === "url" ? errors.form ? "重试导入" : "导入资料" : "搜索"}
        </Button>
      </form>
      {mode === "text" && (
        <div className="mt-5 space-y-2 border-t border-line pt-4">
          <label className="block text-sm">
            上传本地资料
            <input
              type="file"
              className="mt-1 block w-full text-sm"
              accept={documentFileAccept}
              disabled={busy}
              aria-describedby="import-file-formats"
              onChange={(event) => {
                const file = event.currentTarget.files?.[0];
                event.currentTarget.value = "";
                if (file) void uploadLocalFile(file);
              }}
            />
          </label>
          <p id="import-file-formats" className="text-sm text-muted">支持 {documentFileFormats}。</p>
          <AiEnhanceCheckbox checked={aiEnhance} disabled={busy} onChange={setAiEnhance} />
          {errors.file && <p role="alert" className="break-words text-sm text-negative">{errors.file}</p>}
        </div>
      )}
      {guidance && (
        <div className="mt-4 rounded-lg bg-surface p-4 text-sm text-accent">
          {guidance}
          <p className="mt-2">
            请到{" "}
            <a href="https://tavily.com" target="_blank" rel="noreferrer" className="underline">
              Tavily 官网
            </a>{" "}
            申请 Key，在后端 .env 中配置 TAVILY_API_KEY 后重启。
          </p>
        </div>
      )}
      <div className="mt-5 space-y-3">
        {web.map((r) => (
          <Card key={r.url}>
            <a className="font-medium text-accent" href={r.url} target="_blank" rel="noreferrer">
              {r.title}
            </a>
            <p className="my-2 text-[13px] text-muted">{domain(r.url)}</p>
            <p className="mb-3 text-sm text-muted">{r.snippet}</p>
            {errors[r.url] && <p role="alert" className="mb-3 break-words text-sm text-negative">{errors[r.url]}</p>}
            <Button disabled={busy || imported.includes(r.url)} onClick={() => void ingest(r.url, () => api.ingestUrl(r.url, [], subjectId, { auto_classify: true }))}>
              {imported.includes(r.url) ? "已导入" : errors[r.url] ? "重试导入" : "导入"}
            </Button>
          </Card>
        ))}
        {arxiv.map((r) => (
          <Card key={r.pdf_url}>
            <a className="font-medium text-accent" href={r.abs_url} target="_blank" rel="noreferrer">
              {r.title}
            </a>
            <p className="my-2 text-[13px] text-muted">
              {r.authors.join("、")} · {r.published}
            </p>
            <p className="mb-3 text-sm text-muted">{r.summary}</p>
            {errors[r.pdf_url] && <p role="alert" className="mb-3 break-words text-sm text-negative">{errors[r.pdf_url]}</p>}
            <Button
              disabled={busy || imported.includes(r.pdf_url)}
              onClick={() => void ingest(r.pdf_url, () => api.ingestArxiv(r.pdf_url, r.title, subjectId))}
            >
              {imported.includes(r.pdf_url) ? "已导入" : errors[r.pdf_url] ? "重试导入" : "导入"}
            </Button>
          </Card>
        ))}
      </div>
      {searched && !web.length && !arxiv.length && !guidance && (
        <EmptyState
          title="没有找到结果"
          description="尝试其他关键词"
          action={
            <Button variant="secondary" onClick={() => setSearched(false)}>
              重新搜索
            </Button>
          }
        />
      )}
    </Modal>
  );
}
