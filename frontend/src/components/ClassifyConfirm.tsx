import { useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import type { Classification, ClassificationCandidates, ClassificationSelection } from "../api/types";
import { Modal } from "./Modal";
import { Button } from "./Button";

export const emptyCandidates: ClassificationCandidates = { subjects: [], chapters: [], knowledge_points: [] };
const merge = <T extends { id: string }>(a: T[], b: T[]) => Array.from(new Map([...a, ...b].map((item) => [item.id, item])).values());

export function ClassifyConfirm({ candidates, initial, currentSelection, onConfirm, onCancel }: {
  candidates: ClassificationCandidates;
  initial?: Classification;
  currentSelection?: { subject_id?: string | null; chapter_id?: string | null };
  onConfirm: (value: ClassificationSelection) => void | Promise<void>;
  onCancel: () => void;
}) {
  const initialSubject = currentSelection?.subject_id ?? initial?.subject_id ?? "";
  const initialChapter = currentSelection?.chapter_id
    ?? (currentSelection?.subject_id && initial?.subject_id && currentSelection.subject_id !== initial.subject_id ? "" : initial?.chapter_id)
    ?? "";
  const [options, setOptions] = useState(candidates);
  const [subject, setSubject] = useState(initialSubject);
  const [chapter, setChapter] = useState(initialChapter);
  const [selected, setSelected] = useState(initial?.knowledge_point_ids ?? initial?.knowledge_points?.map((p) => p.id) ?? []);
  const touched = useRef(false);
  const [search, setSearch] = useState("");
  const [creating, setCreating] = useState<"subject" | "chapter" | null>(null);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    let active = true;
    setLoading(true);
    void Promise.all([api.listSubjects(), api.listChapters(), api.listKnowledgePoints()]).then(([subjects, chapters, points]) => {
      if (active) { setOptions((old) => ({ subjects: merge(old.subjects, subjects), chapters: merge(old.chapters, chapters), knowledge_points: merge(old.knowledge_points, points) })); setError(""); }
    }).catch((e: unknown) => { if (active) setError(e instanceof Error ? e.message : "分类选项加载失败"); }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [retry]);
  function changeSubject(value: string) {
    touched.current = true;
    setSubject(value); setChapter(""); setSelected([]); setSearch(""); setCreating(null);
  }
  async function create() {
    if (!name.trim() || busy) return;
    setBusy(true); setError("");
    try {
      if (creating === "subject") {
        const item = await api.createSubject({ name: name.trim() });
        setOptions((old) => ({ ...old, subjects: merge(old.subjects, [item]) }));
        changeSubject(item.id);
      } else {
        const item = await api.createChapter({ subject_id: subject, name: name.trim() });
        setOptions((old) => ({ ...old, chapters: merge(old.chapters, [item]) }));
        touched.current = true;
        setChapter(item.id);
      }
      setCreating(null); setName("");
    } catch (e) { setError(e instanceof Error ? e.message : "创建失败"); }
    finally { setBusy(false); }
  }
  const points = options.knowledge_points.filter((p) => p.subject_id === subject);
  const chapters = options.chapters.filter((c) => c.subject_id === subject);
  const subjectName = initial?.subject_name || options.subjects.find((s) => s.id === initial?.subject_id)?.name;
  const chapterName = initial?.chapter_name || options.chapters.find((c) => c.id === initial?.chapter_id)?.name;
  const courseRec = initial?.course_recommendation;
  const hasSuggestion = Boolean(initial?.subject_id || initial?.chapter_id);
  return <Modal title="你想分类到哪？" onClose={() => { if (!busy) onCancel(); }}>
    <form className="space-y-4" onSubmit={(event) => {
      event.preventDefault();
      if (busy || loading || creating) return;
      setBusy(true); setError("");
      void Promise.resolve().then(() => onConfirm({ subject_id: subject || null, chapter_id: chapters.some((c) => c.id === chapter) ? chapter : null, knowledge_point_ids: selected.filter((key) => points.some((p) => p.id === key)) })).catch((e: unknown) => setError(e instanceof Error ? e.message : "分类保存失败")).finally(() => setBusy(false));
    }}>
      <label className="block text-sm">学科<select className="mt-2 w-full" disabled={busy} value={creating === "subject" ? "__new" : subject} onChange={(e) => {
        if (e.target.value === "__new") { setCreating("subject"); setName(""); } else changeSubject(e.target.value);
      }}><option value="">未分类</option>{options.subjects.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}<option value="__new">＋新建学科</option></select></label>
      <label className="block text-sm">章节<select className="mt-2 w-full" disabled={busy || !subject || creating === "subject"} value={creating === "chapter" ? "__new" : chapter} onChange={(e) => {
        if (e.target.value === "__new") { setCreating("chapter"); setName(""); } else { touched.current = true; setChapter(e.target.value); setCreating(null); }
      }}><option value="">不指定章节</option>{chapters.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}<option value="__new">＋新建章节</option></select></label>
      {creating && <div className="flex gap-2"><input aria-label={creating === "subject" ? "新学科名称" : "新章节名称"} className="min-w-0 flex-1" value={name} disabled={busy} onChange={(e) => setName(e.target.value)} /><Button disabled={!name.trim()} busy={busy} onClick={() => void create()}>创建</Button><Button variant="secondary" disabled={busy} onClick={() => setCreating(null)}>取消新建</Button></div>}
      <fieldset disabled={busy}><legend className="mb-2 text-sm">知识点（多选）</legend><input aria-label="搜索知识点" className="mb-3 w-full" placeholder="搜索知识点…" value={search} onChange={(e) => setSearch(e.target.value)} />
        <div className="flex max-h-44 flex-wrap gap-2 overflow-auto">{!points.length ? <p className="text-sm text-muted">暂无可选知识点</p> : !points.some((p) => p.name.toLowerCase().includes(search.toLowerCase())) ? <p className="text-sm text-muted">没有匹配的知识点</p> : points.filter((p) => p.name.toLowerCase().includes(search.toLowerCase())).map((p) => <button type="button" key={p.id} aria-pressed={selected.includes(p.id)} className={`transition-[transform,background-color,border-color,color,opacity] duration-150 ease-out active:scale-[0.98] disabled:active:scale-100 rounded-full border px-3 py-1 text-sm ${selected.includes(p.id) ? "border-accent bg-surface text-accent" : "border-line bg-ground text-text"}`} onClick={() => { touched.current = true; setSelected((old) => old.includes(p.id) ? old.filter((key) => key !== p.id) : [...old, p.id]); }}>{p.name}</button>)}</div>
      </fieldset>
      {initial && <div className="space-y-1.5 rounded-lg bg-surface p-3 text-sm">
        <p className="break-words">AI 猜测：{[subjectName, chapterName].filter(Boolean).join(" · ") || "暂无明确建议"}</p>
        {initial.reason && <p className="break-words text-muted">{initial.reason}</p>}
        {courseRec !== undefined && (
          <p className="break-words text-xs text-muted">
            {courseRec?.course_id
              ? `推荐课程：${courseRec.course_title || "对应课程"}${courseRec.lesson_id ? ` · 课时：${courseRec.lesson_title || "对应课时"}` : " · 暂无匹配课时"}`
              : "课程建议：暂无匹配的课程或课时"}
          </p>
        )}
        <Button className="mt-1" variant="secondary" disabled={busy || loading || !hasSuggestion} onClick={() => {
          touched.current = true;
          setSubject(initial.subject_id ?? "");
          setChapter(initial.chapter_id ?? "");
          setSelected(initial.knowledge_point_ids ?? initial.knowledge_points?.map((p) => p.id) ?? []);
          setCreating(null);
        }}>采用建议</Button>
      </div>}
      {loading && <p role="status" className="text-sm text-muted">加载分类选项…</p>}
      {error && <p role="alert" className="text-sm text-negative">{error} <button type="button" className="transition-[transform,background-color,border-color,color,opacity] duration-150 ease-out active:scale-[0.98] disabled:active:scale-100 underline" disabled={busy || loading} onClick={() => setRetry((n) => n + 1)}>重新加载选项</button></p>}
      <div className="flex justify-end gap-2"><Button variant="secondary" disabled={busy} onClick={onCancel}>取消</Button><Button type="submit" busy={busy} disabled={loading || !!creating}>确认</Button></div>
    </form>
  </Modal>;
}
