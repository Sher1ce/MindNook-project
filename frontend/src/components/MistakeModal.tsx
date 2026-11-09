import { ClassificationFlow } from "./ClassificationFlow";
import { Link } from "react-router-dom";
import { useEffect, useRef, useState } from "react";
import { api, ocrPreview } from "../api/client";
import type { MistakeResult, Subject } from "../api/types";
import { imageAccept, imageFileError } from "../utils/imageFiles";
import { Modal } from "./Modal";
import { Button } from "./Button";
import { MarkdownAnswer } from "./MarkdownAnswer";
import { KnowledgeChips } from "./KnowledgeDetails";
import { useToast } from "./Toast";

export function MistakeModal({ onClose, onSaved }: { onClose: () => void; onSaved: () => void }) {
  const toast = useToast();
  const [stem, setStem] = useState("");
  const [myAnswer, setMyAnswer] = useState("");
  const [correctAnswer, setCorrectAnswer] = useState("");
  const [subject, setSubject] = useState("");
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [subjectError, setSubjectError] = useState("");
  const [retry, setRetry] = useState(0);
  const [busy, setBusy] = useState(false);
  const [recognizing, setRecognizing] = useState(false);
  const [result, setResult] = useState<MistakeResult | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  useEffect(() => {
    let active = true;
    api.listSubjects().then((data) => { if (active) { setSubjects(data); setSubjectError(""); } }).catch((error: unknown) => { if (active) setSubjectError(error instanceof Error ? error.message : "学科加载失败"); });
    return () => { active = false; };
  }, [retry]);
  async function recognize(file: File) {
    const error = imageFileError(file);
    if (error) { toast(error); return; }
    setRecognizing(true);
    try {
      const data = await ocrPreview(file);
      if (data.text.trim()) setStem(data.text);
      else toast("未识别到文字，请换一张图片或手动输入题干");
    } catch (error) { toast(error); }
    finally { setRecognizing(false); if (fileRef.current) fileRef.current.value = ""; }
  }
  async function submit() {
    if (!stem.trim() || busy || recognizing) return;
    setBusy(true);
    try {
      const data = await api.createMistake({ question_text: stem.trim(), my_answer: myAnswer.trim(), correct_answer: correctAnswer.trim(), ...(subject ? { subject_id: subject } : {}) });
      setResult(data);
      toast("已加入错题本", "success");
      onSaved();
    } catch (error) { toast(error); }
    finally { setBusy(false); }
  }
  return <Modal title={result ? "错题已录入" : "录入错题"} onClose={() => { if (!busy && !recognizing) onClose(); }}>
    {result ? <div className="space-y-5">
      {!!result.good_question_scan?.suggested && <p role="status" className="text-sm">此题已建议加入好题库。<Link className="underline" to="/good-questions" onClick={onClose}>查看并采纳</Link></p>}
      <ClassificationFlow key={result.question.id} response={result} recordId={result.question.id} kind="question" onUpdated={onSaved} />
      <p className="whitespace-pre-wrap break-words font-medium">{result.question.stem}</p><p className="text-positive">正确答案：{result.question.answer}</p>
      <section><h3 className="mb-2 font-semibold">答案解析</h3><MarkdownAnswer content={result.question.explanation || "暂无答案解析"} /></section>
      <section><h3 className="mb-2 font-semibold">知识点解析</h3><MarkdownAnswer content={result.question.kp_analysis || "暂无知识点解析"} /></section>
      <section><h3 className="mb-2 font-semibold">归属知识点</h3><KnowledgeChips points={result.knowledge_points} /></section><Button onClick={onClose}>完成</Button>
    </div> : <form className="space-y-4" onSubmit={(event) => { event.preventDefault(); void submit(); }}>
      <div><Button variant="secondary" busy={recognizing} disabled={busy} onClick={() => fileRef.current?.click()}>上传截图识别</Button><input ref={fileRef} type="file" accept={imageAccept} className="hidden" aria-label="选择错题截图" disabled={busy || recognizing} onChange={(event) => { const file = event.target.files?.[0]; if (file) void recognize(file); }} /><p className="mt-2 text-[13px] text-muted">支持 PNG / JPEG / WebP / BMP，单张 ≤ 10MB；识别后可编辑题干。</p></div>
      <label className="block text-sm">题干（必填）<textarea required rows={5} className="mt-2 w-full" value={stem} disabled={busy || recognizing} onChange={(event) => setStem(event.target.value)} /></label>
      <label className="block text-sm">我的答案（选填）<textarea rows={2} className="mt-2 w-full" value={myAnswer} disabled={busy} onChange={(event) => setMyAnswer(event.target.value)} /></label>
      <label className="block text-sm">正确答案（选填）<textarea rows={2} className="mt-2 w-full" value={correctAnswer} disabled={busy} onChange={(event) => setCorrectAnswer(event.target.value)} /></label>
      <label className="block text-sm">学科（选填）<select className="mt-2 w-full" value={subject} disabled={busy} onChange={(event) => setSubject(event.target.value)}><option value="">不指定学科</option>{subjects.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></label>
      {subjectError && <p role="alert" className="text-sm text-negative">{subjectError} <button type="button" className="transition-[transform,background-color,border-color,color,opacity] duration-150 ease-out active:scale-[0.98] disabled:active:scale-100 underline" onClick={() => setRetry((n) => n + 1)}>重试</button></p>}
      <div className="flex justify-end gap-2"><Button variant="secondary" disabled={busy || recognizing} onClick={onClose}>取消</Button><Button type="submit" busy={busy} disabled={recognizing || !stem.trim()}>{busy ? "正在生成 AI 解析…" : "录入并解析"}</Button></div>
    </form>}
  </Modal>;
}
