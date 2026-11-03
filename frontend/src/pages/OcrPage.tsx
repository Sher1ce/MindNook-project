import { ClassificationFlow } from "../components/ClassificationFlow";
import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { ImageUp } from "lucide-react";
import { api, ocrPreview } from "../api/client";
import type { ChatMessage, Document, OcrPreview, Subject } from "../api/types";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { MarkdownAnswer } from "../components/MarkdownAnswer";
import { Spinner } from "../components/Spinner";
import { useToast } from "../components/Toast";
import { imageAccept, imageFileError } from "../utils/imageFiles";

export function OcrPage() {
  const toast = useToast();
  const fileInput = useRef<HTMLInputElement>(null);
  const operation = useRef(false);
  const alive = useRef(true);
  const uploaded = useRef<{ file: File; subject: string; tags: string; document: Document } | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [imageUrl, setImageUrl] = useState("");
  const [drag, setDrag] = useState(false);
  const [recognizing, setRecognizing] = useState(false);
  const [ocr, setOcr] = useState<OcrPreview | null>(null);
  const [ocrFailed, setOcrFailed] = useState(false);
  const [retry, setRetry] = useState(0);
  const [text, setText] = useState("");
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [subjectsFailed, setSubjectsFailed] = useState(false);
  const [subjectId, setSubjectId] = useState("");
  const [questionSubjectId, setQuestionSubjectId] = useState("");
  const [tags, setTags] = useState("");
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState<"save" | "ask" | null>(null);
  const [saved, setSaved] = useState(false);
  const [classifiedDocument, setClassifiedDocument] = useState<Document | null>(null);
  const [answer, setAnswer] = useState<ChatMessage | null>(null);
  const [askedQuestion, setAskedQuestion] = useState("");
  const locked = busy !== null;

  useEffect(() => {
    alive.current = true;
    return () => { alive.current = false; };
  }, []);

  const loadSubjects = useCallback(async () => {
    try {
      const result = await api.listSubjects();
      if (alive.current) { setSubjects(result); setSubjectsFailed(false); }
    } catch (error) {
      if (alive.current) { setSubjectsFailed(true); toast(error); }
    }
  }, [toast]);
  useEffect(() => { void loadSubjects(); }, [loadSubjects]);

  const selectFile = useCallback((next?: File) => {
    if (!next || operation.current) return;
    const error = imageFileError(next);
    if (error) { toast(error); return; }
    uploaded.current = null;
    setFile(next);
    setOcr(null);
    setText("");
    setRecognizing(true);
    setOcrFailed(false);
    setAnswer(null);
    setAskedQuestion("");
    setSaved(false);
    setClassifiedDocument(null);
    setRetry((value) => value + 1);
  }, [toast]);

  useEffect(() => {
    function paste(event: ClipboardEvent) {
      const files = Array.from(event.clipboardData?.files ?? []);
      const image = files.find((item) => item.type.startsWith("image/"));
      if (image && !operation.current) {
        event.preventDefault();
        selectFile(image);
      }
    }
    window.addEventListener("paste", paste);
    return () => window.removeEventListener("paste", paste);
  }, [selectFile]);

  useEffect(() => {
    if (!file) return;
    const url = URL.createObjectURL(file);
    setImageUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);

  useEffect(() => {
    if (!file) return;
    let cancelled = false;
    setRecognizing(true);
    setOcrFailed(false);
    void ocrPreview(file).then((result) => {
      if (cancelled) return;
      setOcr(result);
      setText(result.text);
    }).catch((error: unknown) => {
      if (cancelled) return;
      setOcrFailed(true);
      toast(error);
    }).finally(() => {
      if (!cancelled) setRecognizing(false);
    });
    return () => { cancelled = true; };
  }, [file, retry, toast]);

  async function persist(selectedSubject: string) {
    if (!file) throw new Error("请先选择图片");
    const normalizedTags = tags.split(/[,，]/).map((tag) => tag.trim()).filter(Boolean).join(",");
    const previous = uploaded.current;
    if (previous?.file === file && previous.subject === selectedSubject && previous.tags === normalizedTags) return previous.document;
    const document = await api.upload(file, normalizedTags, selectedSubject || undefined, { auto_classify: true });
    if (document.status === "failed") throw new Error(document.error || "图片入库失败");
    uploaded.current = { file, subject: selectedSubject, tags: normalizedTags, document };
    return document;
  }

  async function useImage(action: "save" | "ask") {
    if (!file || recognizing || operation.current || (action === "ask" && !question.trim())) return;
    operation.current = true;
    setBusy(action);
    const content = question.trim();
    if (action === "ask") { setAnswer(null); setAskedQuestion(content); }
    try {
      const document = await persist(action === "save" ? subjectId : questionSubjectId);
      if (!alive.current) return;
      setSaved(true);
      if (action === "save") {
        setClassifiedDocument(document);
        toast("已保存到资料库", "success", <Link to="/library" className="underline">去资料库查看</Link>);
      } else {
        const session = await api.createSession([document.id], file.name);
        if (!alive.current) return;
        const result = await api.send(session.id, content, [document.id]);
        if (alive.current) setAnswer(result.assistant_message);
      }
    } catch (error) {
      if (alive.current) toast(error);
    } finally {
      operation.current = false;
      if (alive.current) setBusy(null);
    }
  }

  const subjectOptions = <>
    <option value="">未分类</option>
    {subjects.map((subject) => <option key={subject.id} value={subject.id}>{subject.icon} {subject.name}</option>)}
  </>;

  return (
    <>
      <div className="page-heading">
        <div><h1>识图</h1><p className="page-subtitle">截图转文字，保存学习资料或直接提问 · 本地识别</p></div>
      </div>
      {classifiedDocument && <ClassificationFlow key={classifiedDocument.id} response={classifiedDocument} recordId={classifiedDocument.id} kind="document" onUpdated={loadSubjects} />}
      <div className="space-y-6">
        <Card>
          <h2 className="mb-4 text-lg font-semibold">① 选图</h2>
          <input ref={fileInput} aria-label="选择图片" type="file" accept={imageAccept} disabled={locked} className="hidden" onChange={(event) => {
            selectFile(event.target.files?.[0]);
            event.target.value = "";
          }} />
          <button type="button" disabled={locked} className={`active:scale-[0.98] motion-reduce:transition-none motion-reduce:active:scale-100 disabled:active:scale-100 w-full rounded-xl border-2 border-dashed p-8 text-center transition-[transform,background-color,border-color,color] duration-150 ease-out disabled:cursor-not-allowed disabled:opacity-50 ${drag ? "border-indigo-400 bg-indigo-50" : "border-slate-300 hover:border-indigo-400"}`}
            onClick={() => fileInput.current?.click()}
            onDragOver={(event) => { event.preventDefault(); if (!operation.current) setDrag(true); }}
            onDragLeave={() => setDrag(false)}
            onDrop={(event) => {
              event.preventDefault(); setDrag(false);
              if (event.dataTransfer.files.length > 1) toast("每次请选择一张图片");
              else selectFile(event.dataTransfer.files[0]);
            }}>
            <ImageUp size={32} className="mx-auto mb-3 text-indigo-600" />
            <span className="block font-medium">点击选择、拖拽图片，或 Ctrl+V 粘贴截图</span>
            <span className="mt-2 block text-xs text-slate-500">PNG / JPEG / WebP / BMP · 单张 ≤ 10MB</span>
          </button>
          {file && <div className="mt-4 flex flex-wrap items-center gap-4">
            {imageUrl && <img src={imageUrl} alt="所选图片预览" className="max-h-48 max-w-full rounded object-contain" />}
            <div className="min-w-0 flex-1"><p className="break-all text-sm font-medium">{file.name}</p><p className="num mt-1 text-xs text-slate-500">{(file.size / 1024).toLocaleString("zh-CN", { maximumFractionDigits: 1 })} KB</p></div>
            <Button variant="secondary" disabled={locked} onClick={() => fileInput.current?.click()}>重新选择</Button>
          </div>}
        </Card>

        <Card>
          <h2 className="mb-4 text-lg font-semibold">② 识别</h2>
          {!file ? <p className="text-sm text-slate-500">选择图片后自动开始本地识别。</p> : <>
            <div aria-live="polite">
              {recognizing && <p role="status" className="mb-3 text-sm text-indigo-600"><Spinner /> 本地识别中…</p>}
              {ocr && !recognizing && <p className="num mb-3 text-sm text-slate-500">耗时 {ocr.elapsed_ms.toLocaleString()} ms · {ocr.line_count} 行 · {ocr.width} × {ocr.height} 像素</p>}
              {ocr && !ocr.text.trim() && !recognizing && <p className="mb-3 text-sm text-amber-700">没有识别到文字，试试更清晰的截图或手动输入</p>}
              {ocrFailed && <div className="mb-3 flex items-center gap-3 text-sm text-red-600">识别失败，可重试或手动输入。<Button variant="secondary" disabled={locked} onClick={() => setRetry((value) => value + 1)}>重新识别</Button></div>}
            </div>
            <label className="block text-sm">识别文本（可编辑）
              <textarea className="mt-2 min-h-56 w-full" value={text} disabled={recognizing || locked} onChange={(event) => setText(event.target.value)} placeholder="可在这里手动修正或输入文字" />
            </label>
            <p className="num mt-2 text-xs text-slate-500">文本修改仅保留在本页；保存与提问会上传原图，由本地 OCR 重新识别入库。</p>
          </>}
        </Card>

        <Card>
          <h2 className="mb-4 text-lg font-semibold">③ 使用</h2>
          {subjectsFailed && <p className="mb-4 text-sm text-red-600">学科加载失败，<button className="transition-[transform,background-color,border-color,color,opacity] duration-150 ease-out active:scale-[0.98] motion-reduce:transition-none motion-reduce:active:scale-100 disabled:active:scale-100 underline" onClick={() => void loadSubjects()}>重试</button></p>}
          <div className="grid gap-6 lg:grid-cols-2">
            <form className="space-y-4" onSubmit={(event) => { event.preventDefault(); void useImage("save"); }}>
              <h3 className="font-medium">保存到资料库</h3>
              <label className="block text-sm">学科<select className="mt-2 w-full" value={subjectId} disabled={locked} onChange={(event) => setSubjectId(event.target.value)}>{subjectOptions}</select></label>
              <label className="block text-sm">标签（可选，逗号分隔）<input className="mt-2 w-full" value={tags} disabled={locked} onChange={(event) => setTags(event.target.value)} /></label>
              <Button type="submit" busy={busy === "save"} disabled={!file || recognizing || locked}>保存到资料库</Button>
            </form>
            <form className="space-y-4" onSubmit={(event) => { event.preventDefault(); void useImage("ask"); }}>
              <h3 className="font-medium">直接用这张图提问</h3>
              <label className="block text-sm">学科（可选）<select className="mt-2 w-full" value={questionSubjectId} disabled={locked} onChange={(event) => setQuestionSubjectId(event.target.value)}>{subjectOptions}</select></label>
              <label className="block text-sm">问题<textarea required className="mt-2 min-h-24 w-full" value={question} disabled={locked} onChange={(event) => setQuestion(event.target.value)} placeholder="例如：请解释图中这道题的解题步骤" /></label>
              <Button type="submit" busy={busy === "ask"} disabled={!file || recognizing || locked || !question.trim()}>直接用这张图提问</Button>
            </form>
          </div>
          {saved && <p role="status" className="mt-4 text-sm text-emerald-700">图片已保存。<Link to="/library" className="ml-2 underline">去资料库查看</Link></p>}
        </Card>
        {(busy === "ask" || answer) && <Card>
          <h2 className="mb-3 text-lg font-semibold">回答</h2>
          <p className="mb-4 whitespace-pre-wrap break-words text-sm text-slate-500">{askedQuestion}</p>
          {busy === "ask" ? <p role="status" className="text-sm text-indigo-600"><Spinner /> 正在保存图片并生成回答…</p> : answer && <MarkdownAnswer key={answer.id} content={answer.content} citations={answer.citations} />}
        </Card>}
      </div>
    </>
  );
}
