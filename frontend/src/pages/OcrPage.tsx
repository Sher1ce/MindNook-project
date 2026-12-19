import { Badge } from "../components/Badge";
import { PageHeader } from "../components/PageHeader";
import { DomainSubNav, MATERIALS_NAV } from "../components/DomainSubNav";
import { ClassificationFlow } from "../components/ClassificationFlow";
import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Clock, Copy, ImageUp } from "lucide-react";
import { api, ocrCapabilities, ocrPreview } from "../api/client";
import type { ChatMessage, Document, OcrCapabilities, OcrMode, OcrPreview, Subject } from "../api/types";
import { Button } from "../components/Button";
import { MarkdownAnswer } from "../components/MarkdownAnswer";
import { Skeleton } from "../components/Skeleton";
import { Spinner } from "../components/Spinner";
import { useToast } from "../components/Toast";
import { imageAccept, imageFileError } from "../utils/imageFiles";
import { useQuickAskRegister } from "../components/quickAsk/QuickAskContext";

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
  const [ocrMode, setOcrMode] = useState<OcrMode>("fast");
  const [capabilities, setCapabilities] = useState<OcrCapabilities>({ vision_available: false, vision_model: null });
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
  const [busy, setBusy] = useState<"save" | "text" | "ask" | null>(null);
  const [saved, setSaved] = useState(false);
  const [classifiedDocument, setClassifiedDocument] = useState<Document | null>(null);
  const [answer, setAnswer] = useState<ChatMessage | null>(null);
  const [askedQuestion, setAskedQuestion] = useState("");
  const [askSessionId, setAskSessionId] = useState<string | null>(null);
  const locked = busy !== null;
  const contextSubject = classifiedDocument?.subject_id || questionSubjectId || subjectId;
  useQuickAskRegister(contextSubject ? { subject_id: contextSubject, label: subjects.find((item) => item.id === contextSubject)?.name } : null);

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

  useEffect(() => {
    ocrCapabilities()
      .then((res) => { if (alive.current) setCapabilities(res); })
      .catch(() => {});
  }, []);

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
    setAskSessionId(null);
    setSaved(false);
    setClassifiedDocument(null);
    setRetry((value) => value + 1);
  }, [toast]);

  useEffect(() => {
    function paste(event: ClipboardEvent) {
      if (document.querySelector("dialog[open]")) return;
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
    void ocrPreview(file, ocrMode).then((result) => {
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
  }, [file, ocrMode, retry, toast]);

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

  async function handleImageAction(action: "save" | "ask") {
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
        setAskSessionId(session.id);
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

  async function saveText() {
    if (!file || recognizing || operation.current || !text.trim()) return;
    operation.current = true;
    setBusy("text");
    try {
      const title = file.name.replace(/\.[^.]+$/, "") || file.name;
      const document = await api.text(title, text, tags.split(/[,，]/).map((tag) => tag.trim()).filter(Boolean), subjectId || undefined, { auto_classify: true });
      if (document.status === "failed") throw new Error(document.error || "文本入库失败");
      if (!alive.current) return;
      setSaved(true);
      setClassifiedDocument(document);
      toast("当前文本已保存到资料库", "success", <Link to="/library" className="underline">去资料库查看</Link>);
    } catch (error) {
      if (alive.current) toast(error);
    } finally {
      operation.current = false;
      if (alive.current) setBusy(null);
    }
  }

  async function copyBlock(content: string) {
    try {
      await navigator.clipboard.writeText(content);
      if (alive.current) toast("代码已复制", "success");
    } catch {
      if (alive.current) toast("复制失败，请选中代码手动复制");
    }
  }

  const subjectOptions = <>
    <option value="">未分类</option>
    {subjects.map((subject) => <option key={subject.id} value={subject.id}>{subject.icon} {subject.name}</option>)}
  </>;
  const modeButtonClass = "inline-flex h-8 items-center rounded-[7px] px-3 text-[13px] transition-colors disabled:cursor-not-allowed disabled:opacity-50 aria-pressed:bg-canvas aria-pressed:font-semibold aria-pressed:text-accent aria-pressed:shadow-card";

  return (
    <>
      <DomainSubNav label="资料与课程导航" items={MATERIALS_NAV} />
      <PageHeader title="识图" description="上传或粘贴题目、板书与公式截图，快速识别并入库提问" />
      {classifiedDocument && <ClassificationFlow key={classifiedDocument.id} response={classifiedDocument} recordId={classifiedDocument.id} kind="document" onUpdated={loadSubjects} />}
      <div className="space-y-4">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2 rounded-panel border border-line bg-ground px-4 py-2.5">
          <span id="ocr-mode-label" className="text-[13px] text-muted">识别模式</span>
          <div className="segmented-track min-w-0" role="group" aria-labelledby="ocr-mode-label">
            <button type="button" aria-pressed={ocrMode === "fast"} disabled={locked || recognizing}
              onClick={() => setOcrMode("fast")} className={`${modeButtonClass} font-medium text-muted hover:text-text`}>
              极速本地
            </button>
            <button type="button" aria-pressed={ocrMode === "vision"} disabled={locked || recognizing || !capabilities.vision_available}
              title={capabilities.vision_available ? `使用视觉模型：${capabilities.vision_model ?? "Vision"}` : "未配置 VISION_MODEL 环境变量，暂不可用"}
              onClick={() => setOcrMode("vision")} className={`${modeButtonClass} font-medium text-muted hover:text-text`}>
              公式高精度 (Vision){!capabilities.vision_available ? " · 未配置" : ""}
            </button>
          </div>
        </div>
        <div className="grid gap-5 rounded-panel border border-line bg-ground p-4 sm:p-5 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
          <section aria-labelledby="ocr-image-title" className="min-w-0 border-b border-rule pb-4 lg:border-b-0 lg:border-r lg:pb-0 lg:pr-5">
            <h2 id="ocr-image-title" className="mb-3 text-base font-semibold">选图</h2>
            <input ref={fileInput} aria-label="选择图片" type="file" accept={imageAccept} disabled={locked} className="hidden" onChange={(event) => {
              selectFile(event.target.files?.[0]);
              event.target.value = "";
            }} />
            <button type="button" aria-label={file ? "重新选择" : "上传图片"} aria-describedby="ocr-upload-help" disabled={locked}
              className={`upload-zone flex min-h-36 w-full flex-col items-center justify-center gap-2 rounded-panel border border-dashed px-3 py-5 text-center transition-colors disabled:cursor-not-allowed disabled:opacity-50 ${drag ? "border-accent bg-accent-soft" : "border-composer-border bg-right-pane"}`}
              onClick={() => fileInput.current?.click()}
              onDragOver={(event) => { event.preventDefault(); if (!operation.current) setDrag(true); }}
              onDragLeave={() => setDrag(false)}
              onDrop={(event) => {
                event.preventDefault(); setDrag(false);
                if (event.dataTransfer.files.length > 1) toast("每次请选择一张图片");
                else selectFile(event.dataTransfer.files[0]);
              }}>
              {imageUrl && <img src={imageUrl} alt="所选图片预览" className="max-h-72 max-w-full rounded-control object-contain" />}
              {file && <span className="w-full break-all text-sm text-text">{file.name}</span>}
              <span className="inline-flex items-center gap-2 text-sm font-medium text-accent">
                <ImageUp size={16} aria-hidden="true" />{file ? "重新选择" : "上传图片"}
              </span>
            </button>
            <p id="ocr-upload-help" className="mt-2 text-[13px] text-muted">支持拖拽或 Ctrl+V 粘贴截图。PNG / JPEG / WebP / BMP，单张 ≤ 10 MB。</p>
            {file && <p className="num mt-1 text-[13px] tabular-nums text-muted">{(file.size / 1024).toLocaleString("zh-CN", { maximumFractionDigits: 1 })} KB</p>}
          </section>
          <section aria-labelledby="ocr-text-title" className="min-w-0">
            <h2 id="ocr-text-title" className="mb-3 text-base font-semibold">识别结果</h2>
            {!file ? <p className="py-2 text-sm text-muted">选择图片后自动识别，识别文本可在这里编辑。</p> : <>
              <div aria-live="polite">
                {recognizing && <div role="status" className="mb-3 space-y-2 text-sm text-muted">
                  <p>{ocrMode === "vision" ? "视觉模型识图中…" : "本地识别中…"}</p>
                  <Skeleton rows={2} />
                </div>}
                {ocr && !recognizing && <div className="mb-3 flex flex-wrap items-center gap-3">
                  <Badge tone={ocr.mode_used === "vision" ? "jade" : ocr.calibrated ? "jade" : "neutral"}>
                    {ocr.mode_used === "vision" ? "Vision 公式识图" : ocr.calibrated ? "已 AI 校准" : "本地极速"}
                  </Badge>
                  <p className="num text-sm tabular-nums text-muted">
                    耗时 {ocr.elapsed_ms.toLocaleString()} ms · {ocr.line_count} 行 · {ocr.width} × {ocr.height} 像素
                    {ocr.avg_confidence != null ? ` · 置信度 ${Math.round(ocr.avg_confidence * 100)}%` : ""}
                  </p>
                </div>}
                {ocr?.low_confidence && !recognizing && ocr.text.trim() && (
                  <p className="mb-3 rounded-row border border-amber/35 bg-amber-soft px-3 py-2 text-sm text-amber">
                    图片局部较模糊或含复杂符号，建议核对结果{capabilities.vision_available ? "，或切换到「公式高精度 (Vision)」重试" : ""}。
                  </p>
                )}
                {ocr && !ocr.text.trim() && !recognizing && <p className="mb-3 rounded-row border border-amber/35 bg-amber-soft px-3 py-2 text-sm text-amber">没有识别到文字，试试更清晰的截图或手动输入</p>}
                {ocrFailed && <div role="alert" className="mb-3 flex flex-wrap items-center gap-3 rounded-row border border-cinnabar/40 bg-cinnabar-soft px-3.5 py-2.5 text-sm text-cinnabar">识别失败，可重试或手动输入。<Button variant="secondary" disabled={locked} onClick={() => setRetry((value) => value + 1)}>重新识别</Button></div>}
              </div>
              <label className="block text-sm">识别文本（可编辑）
                <textarea className="mt-2 min-h-56 w-full" value={text} disabled={recognizing || locked} onChange={(event) => setText(event.target.value)} placeholder="可在这里手动修正或输入文字" />
              </label>
              <p className="mt-2 text-[13px] text-muted">修正后请选择「保存当前文本」。保存原图与提问会上传原图，由本地 OCR 重新识别入库。</p>
              {ocr && !recognizing && <details className="mt-4 min-w-0 border-t border-line pt-3">
                <summary className="cursor-pointer text-sm font-medium">结构化预览</summary>
                <p className="mt-2 text-[13px] text-muted">以下为原始识别结果，不随文本编辑更新。代码截图建议对照结构化结果核对缩进；手写体识别率有限，请人工核对。</p>
                <div className="mt-3 min-w-0 space-y-4">
                  {ocr.mode_used === "vision" ? (
                    <MarkdownAnswer content={ocr.text || "没有可预览的识别文本。"} />
                  ) : (
                    (ocr.blocks?.length ? ocr.blocks : [{ type: "text" as const, text: ocr.text }]).map((block, index) => block.type === "code" ? <div key={index} className="min-w-0 rounded-row border border-line bg-surface">
                      <div className="flex justify-end px-2 pt-2">
                        <button type="button" aria-label={`复制第 ${index + 1} 块代码`} onClick={() => void copyBlock(block.text)} className="inline-flex items-center gap-2 rounded-control px-2 py-1 text-[13px] text-text hover:bg-active focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"><Copy size={14} aria-hidden="true" />复制</button>
                      </div>
                      <pre className="overflow-x-auto p-3 text-[13px] font-mono text-text"><code>{block.text}</code></pre>
                    </div> : <p key={index} className="whitespace-pre-wrap break-words text-sm">{block.text || "没有可预览的识别文本。"}</p>)
                  )}
                </div>
              </details>}
            </>}
          </section>
        </div>

        <details open={Boolean(file)} className="rounded-panel border border-line bg-ground px-4 py-3.5 sm:px-5">
          <summary className="cursor-pointer py-0.5 text-base font-semibold">保存与提问</summary>
          {subjectsFailed && <p className="mb-4 text-sm text-negative">学科加载失败，<button className="transition-[transform,background-color,border-color,color,opacity] duration-150 ease-out active:scale-[0.98] disabled:active:scale-100 underline" onClick={() => void loadSubjects()}>重试</button></p>}
          <div className="mt-3 grid gap-4 lg:grid-cols-2">
            <form className="min-w-0 space-y-3" onSubmit={(event) => { event.preventDefault(); void handleImageAction("save"); }}>
              <h3 className="font-medium">保存到资料库</h3>
              <label className="block text-sm">学科<select className="mt-2 w-full" value={subjectId} disabled={locked} onChange={(event) => setSubjectId(event.target.value)}>{subjectOptions}</select></label>
              <label className="block text-sm">标签（可选，逗号分隔）<input className="mt-2 w-full" value={tags} disabled={locked} onChange={(event) => setTags(event.target.value)} /></label>
              <div className="flex flex-wrap gap-2">
                <Button type="submit" variant="secondary" busy={busy === "save"} disabled={!file || recognizing || locked}>保存原图并入库</Button>
                <Button variant="secondary" busy={busy === "text"} disabled={!file || recognizing || locked || !text.trim()} onClick={() => void saveText()}>保存当前文本</Button>
              </div>
            </form>
            <form className="min-w-0 space-y-3 border-t border-line pt-4 lg:border-l lg:border-t-0 lg:pl-4 lg:pt-0" onSubmit={(event) => { event.preventDefault(); void handleImageAction("ask"); }}>
              <h3 className="font-medium">直接用这张图提问</h3>
              <label className="block text-sm">学科（可选）<select className="mt-2 w-full" value={questionSubjectId} disabled={locked} onChange={(event) => setQuestionSubjectId(event.target.value)}>{subjectOptions}</select></label>
              <label className="block text-sm">问题<textarea required className="mt-2 min-h-24 w-full" value={question} disabled={locked} onChange={(event) => setQuestion(event.target.value)} placeholder="例如：请解释图中这道题的解题步骤" /></label>
              <Button type="submit" busy={busy === "ask"} disabled={!file || recognizing || locked || !question.trim()}>直接用这张图提问</Button>
            </form>
          </div>
          {saved && <p role="status" className="mt-4 text-sm text-positive">资料已保存。<Link to="/library" className="ml-2 underline">去资料库查看</Link></p>}
        </details>
        {(busy === "ask" || answer) && <section aria-labelledby="ocr-answer-title" className="min-w-0 border-t border-line pt-4">
          <h2 id="ocr-answer-title" className="mb-2 text-base font-semibold">回答</h2>
          <p className="mb-4 whitespace-pre-wrap break-words text-sm text-muted">{askedQuestion}</p>
          {busy === "ask" ? (
            <p role="status" className="text-sm text-muted"><Spinner /> 正在保存图片并生成回答…</p>
          ) : answer && (
            <>
              <MarkdownAnswer key={answer.id} content={answer.content} citations={answer.citations} />
              {Boolean(
                answer.auto_retest_scheduled === true
                || (typeof answer.auto_retest_scheduled === "object" && answer.auto_retest_scheduled && answer.auto_retest_scheduled.scheduled !== false),
              ) && (
                <p role="status" className="mt-2.5 inline-flex items-center gap-1.5 text-[12px] text-muted">
                  <Clock size={12} className="text-jade" aria-hidden="true" />
                  <span>
                    {typeof answer.auto_retest_scheduled === "object" && answer.auto_retest_scheduled?.label
                      ? answer.auto_retest_scheduled.label
                      : "已自动排入 24h 复测"}
                  </span>
                </p>
              )}
              {askSessionId && (
                <p className="mt-3">
                  <Link to={`/chat?session=${encodeURIComponent(askSessionId)}`} className="inline-flex min-h-9 items-center text-sm font-medium text-accent underline">
                    在完整对话中继续追问 →
                  </Link>
                </p>
              )}
            </>
          )}
        </section>}
      </div>
    </>
  );
}
