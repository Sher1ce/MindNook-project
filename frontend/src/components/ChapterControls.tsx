import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { Chapter, DocumentDetail } from "../api/types";
import { Button } from "./Button";
import { Modal } from "./Modal";
import { useToast } from "./Toast";

export function CreateChapter({ subjectId, onClose, onCreated }: { subjectId: string; onClose: () => void; onCreated: (chapter: Chapter) => void }) {
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  return <Modal title="新建章节" onClose={() => { if (!busy) onClose(); }}><form className="space-y-4" onSubmit={(e) => {
    e.preventDefault(); if (!name.trim() || busy) return;
    setBusy(true); setError("");
    void api.createChapter({ subject_id: subjectId, name: name.trim() }).then(onCreated).catch((e: unknown) => setError(e instanceof Error ? e.message : "新建章节失败")).finally(() => setBusy(false));
  }}><label className="block text-sm">章节名称<input required autoFocus className="mt-2 w-full" value={name} disabled={busy} onChange={(e) => setName(e.target.value)} /></label>{error && <p role="alert" className="text-sm text-red-600">{error}</p>}<div className="flex justify-end gap-2"><Button variant="secondary" disabled={busy} onClick={onClose}>取消</Button><Button type="submit" busy={busy} disabled={!name.trim()}>创建</Button></div></form></Modal>;
}

export function DocumentChapter({ document, onUpdated }: { document: DocumentDetail; onUpdated: (document: DocumentDetail) => void }) {
  const toast = useToast();
  const [chapters, setChapters] = useState<Chapter[]>([]);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    let active = true;
    setChapters([]); setLoading(true);
    if (!document.subject_id) { setLoading(false); return; }
    void api.listChapters(document.subject_id).then((data) => { if (active) { setChapters(data); setError(""); } }).catch((e: unknown) => { if (active) setError(e instanceof Error ? e.message : "章节加载失败"); }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [document.subject_id, retry]);
  return <div className="mb-4 space-y-2 text-sm"><p>所属章节：{document.chapter_name || "未指定"}</p><label>修改章节<select aria-label="修改章节" className="ml-3" disabled={!document.subject_id || busy || loading || !!error} value={document.chapter_id ?? ""} onChange={(e) => {
    setBusy(true);
    void api.updateDocument(document.id, { chapter_id: e.target.value || null }).then((updated) => onUpdated({ ...document, ...updated })).catch(toast).finally(() => setBusy(false));
  }}><option value="">不指定章节</option>{chapters.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</select></label>{!document.subject_id && <p className="text-slate-500">先将资料移入学科，即可选择章节。</p>}{error && <p role="alert" className="text-red-600">{error} <button className="transition-[transform,background-color,border-color,color,opacity] duration-150 ease-out active:scale-[0.98] motion-reduce:transition-none motion-reduce:active:scale-100 disabled:active:scale-100 underline" onClick={() => setRetry((n) => n + 1)}>重试</button></p>}</div>;
}
