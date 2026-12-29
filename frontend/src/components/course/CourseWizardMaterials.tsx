import { useMemo, useRef, useState } from "react";
import { api } from "../../api/client";
import { AiEnhanceCheckbox } from "../library/LibraryUploadZone";
import { Search } from "lucide-react";
import type { Document } from "../../api/types";
import { isUsableDocument, materialWarning } from "../../utils/courseWizard";
import { Badge } from "../Badge";
import { Button } from "../Button";
import { Skeleton } from "../Skeleton";

const SEARCH_THRESHOLD = 6;
const MAX_COURSE_DOCUMENTS = 24;
const canUseForCourse = (document: Document) => isUsableDocument(document) && !document.superseded_by;

type Props = {
  subjectId?: string;
  uploading: boolean;
  onUploading: (busy: boolean) => void;
  onImported: (doc: Document, select: boolean) => void;
  documents: Document[];
  state: "loading" | "ready" | "failed";
  selected: string[];
  onChange: (ids: string[]) => void;
  onRetry: () => void;
  onUseTopic: () => void;
};

export function CourseWizardMaterials({ subjectId, uploading, onUploading, onImported, documents, state, selected, onChange, onRetry, onUseTopic }: Props) {
  const [query, setQuery] = useState("");
  const filtered = useMemo(() => {
    const keyword = query.trim().toLocaleLowerCase();
    if (!keyword) return documents;
    return documents.filter((document) => [document.title, document.subject_name ?? "", ...(document.tags ?? [])]
      .some((value) => value.toLocaleLowerCase().includes(keyword)));
  }, [documents, query]);
  const selectable = filtered.filter(canUseForCourse);
  const allSelected = selectable.length > 0 && selectable.every((document) => selected.includes(document.id));
  const atLimit = selected.length >= MAX_COURSE_DOCUMENTS;
  const unusable = documents.length - documents.filter(canUseForCourse).length;

  const input = useRef<HTMLInputElement>(null);
  const [enhance, setEnhance] = useState(false);
  const [notice, setNotice] = useState("");

  async function upload(file: File) {
    if (uploading || atLimit) return;
    onUploading(true);
    setNotice("正在解析 " + file.name + "，请保持窗口打开。");
    try {
      const doc = await api.upload(file, "", subjectId, { auto_classify: false, aiEnhance: enhance });
      const existing = documents.some(item => item.id === doc.id);
      const use = canUseForCourse(doc) && !materialWarning(doc);
      onImported(doc, use);
      setQuery("");
      setNotice((existing ? "已复用资料库中的" : "已导入") + "《" + doc.title + "》" +
        (use ? "，已勾选。" : "，请先检查解析状态，再手动勾选。"));
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "上传失败，请重试或在资料库中导入。");
    } finally {
      onUploading(false);
    }
  }

  function toggle(id: string) {
    onChange(selected.includes(id) ? selected.filter((item) => item !== id) : [...selected, id]);
  }
  function toggleAll() {
    onChange(allSelected
      ? selected.filter((id) => !selectable.some((document) => document.id === id))
      : [...new Set([...selected, ...selectable.map((document) => document.id)])].slice(0, MAX_COURSE_DOCUMENTS));
  }

  if (state === "loading") return <Skeleton rows={4} rowClassName="h-10" label="正在加载资料" />;
  if (state === "failed") {
    return (
      <div role="alert" className="py-4">
        <p className="text-sm text-text">资料暂时没能加载出来。</p>
        <p className="mt-1 text-[13px] text-muted">可以重试，或不依赖资料，直接写主题建课。</p>
        <div className="mt-4 flex flex-wrap gap-2">
          <Button variant="secondary" onClick={onRetry}>重试加载</Button>
          <Button variant="ghost" onClick={onUseTopic}>改为只写主题</Button>
        </div>
      </div>
    );
  }

  return (
    <section aria-labelledby="wizard-material-title">
      <div className="mb-4 space-y-2 rounded-row bg-surface p-3">
        <input ref={input} type="file" hidden accept=".pdf,.docx,.pptx,.md,.txt"
          onChange={event => {
            const file = event.currentTarget.files?.[0];
            event.currentTarget.value = "";
            if (file) void upload(file);
          }} />
        <Button variant="secondary" disabled={uploading || atLimit} onClick={() => input.current?.click()}>
          {uploading ? "解析中…" : "上传课程资料"}
        </Button>
        <p className="text-[13px] text-muted">选一份课件或讲义（PDF、DOCX、PPTX、MD、TXT），再写下想独立完成的题型。资料会保存在资料库。</p>
        <AiEnhanceCheckbox checked={enhance} disabled={uploading} onChange={setEnhance} />
        {notice && <p role="status" className="break-words text-sm text-text">{notice}</p>}
      </div>
      <fieldset disabled={uploading}>
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
        <div>
          <h3 id="wizard-material-title" className="text-[15px] font-medium text-text">勾选要学的资料</h3>
          <p className="mt-1 text-[13px] text-muted">课程会按资料内容编排课时，多份资料会合并成一条学习路径。</p>
        </div>
        <div className="flex items-center gap-3 text-[13px]">
          <span className="num text-muted" aria-live="polite">已选 {selected.length} / {documents.length}</span>
          <button type="button" onClick={toggleAll} disabled={!selectable.length || (atLimit && !allSelected)} className="text-accent disabled:opacity-40">
            {allSelected ? "取消全选" : selectable.length > MAX_COURSE_DOCUMENTS ? "选满 24 份" : "全选"}
          </button>
          {selected.length > 0 && <button type="button" onClick={() => onChange([])} className="text-muted hover:text-text">清空</button>}
        </div>
      </div>
      {documents.length > SEARCH_THRESHOLD && (
        <div className="relative mt-3">
          <Search size={16} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted" aria-hidden="true" />
          <input type="search" aria-label="搜索资料" placeholder="按标题、学科或标签筛选" value={query} onChange={(event) => setQuery(event.target.value)} className="w-full !pl-9" />
        </div>
      )}
      <div role="group" aria-label="选择资料" className="-mx-1 mt-3 max-h-72 overflow-y-auto px-1">
        {filtered.map((document) => {
          const checked = selected.includes(document.id);
          const usable = canUseForCourse(document) && (!atLimit || checked);
          return (
            <label key={document.id} className={`flex min-h-11 items-center gap-3 rounded-row border px-2.5 py-2.5 text-sm transition-colors duration-150 motion-reduce:transition-none sm:min-h-10 ${usable ? "cursor-pointer hover:bg-surface" : "cursor-default opacity-60"} ${checked ? "border-accent/40 bg-surface" : "border-transparent"}`}>
              <input type="checkbox" disabled={!usable && !checked} checked={checked} onChange={() => toggle(document.id)} className="shrink-0" />
              <span className="min-w-0 flex-1">
                <span className="block truncate text-text" title={document.title}>{document.title}</span>
                <span className="mt-0.5 block truncate text-[13px] text-muted">
                  {document.subject_name ? `${document.subject_name} · ` : ""}{document.source_type}
                  {document.chunk_count > 0 ? ` · ${document.chunk_count} 片段` : ""}
                </span>
                {materialWarning(document) && <span className="block break-words text-[13px] text-amber">{materialWarning(document)}</span>}
              </span>
              {document.status === "processing" && <Badge tone="warning">解析中</Badge>}
              {document.status === "failed" && <Badge tone="negative">不可用</Badge>}
              {document.status === "ready" && !document.chunk_count && <Badge tone="warning">无正文</Badge>}
            </label>
          );
        })}
        {documents.length > 0 && !filtered.length && <p className="px-2 py-8 text-center text-sm text-muted">没有匹配「{query.trim()}」的资料</p>}
      </div>
      {atLimit && <p className="mt-2 text-[13px] text-muted">每门课程最多选择 {MAX_COURSE_DOCUMENTS} 份资料。</p>}
      {unusable > 0 && <p className="mt-2 text-[13px] text-muted">有 {unusable} 份资料还在解析或无法使用，暂不能选择。</p>}
      </fieldset>
    </section>
  );
}
