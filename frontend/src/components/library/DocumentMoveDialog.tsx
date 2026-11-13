// Domain: assets — move one document through the existing category / subject model.
import { useEffect, useRef, useState, type FormEvent } from "react";
import { api } from "../../api/client";
import { categoryTree, type CategoryNode, type CategorizedSubject } from "../../api/categories";
import type { Chapter, Document } from "../../api/types";
import { categoryPath, flattenCategories } from "../../utils/categories";
import { Button } from "../Button";
import { Modal } from "../Modal";
import { useToast } from "../Toast";

export function DocumentMoveDialog({ document, subjects: initialSubjects, categories: initialCategories, onClose, onMoved }: {
  document: Document;
  subjects?: CategorizedSubject[];
  categories?: CategoryNode[];
  onClose: () => void;
  onMoved: () => void | Promise<void>;
}) {
  const toast = useToast();
  const [subjects, setSubjects] = useState<CategorizedSubject[]>(initialSubjects ?? []);
  const [categories, setCategories] = useState<CategoryNode[]>(initialCategories ?? []);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const [category, setCategory] = useState("");
  const [subjectId, setSubjectId] = useState(document.subject_id ?? "");
  const [chapterId, setChapterId] = useState(document.chapter_id ?? "");
  const [chapters, setChapters] = useState<Chapter[]>([]);
  const [chaptersLoading, setChaptersLoading] = useState(false);
  const [chapterError, setChapterError] = useState("");
  const [confirming, setConfirming] = useState(false);
  const [busy, setBusy] = useState(false);
  const lock = useRef(false);
  useEffect(() => {
    let live = true;
    setLoading(true);
    setError("");
    void Promise.all([
      initialSubjects ? Promise.resolve(initialSubjects) : api.listSubjects() as Promise<CategorizedSubject[]>,
      initialCategories ? Promise.resolve(initialCategories) : categoryTree().then(tree => tree.items),
    ]).then(([nextSubjects, nextCategories]) => {
      if (!live) return;
      setSubjects(nextSubjects);
      setCategories(nextCategories);
      setCategory(nextSubjects.find(subject => subject.id === document.subject_id)?.category_id ?? "");
    }).catch(cause => { if (live) setError(cause instanceof Error ? cause.message : "分类加载失败，请重试。"); })
      .finally(() => { if (live) setLoading(false); });
    return () => { live = false; };
  }, [document.subject_id, initialSubjects, initialCategories, retry]);
  useEffect(() => {
    let live = true;
    setChapters([]);
    setChapterError("");
    setChaptersLoading(Boolean(subjectId));
    if (subjectId) void api.listChapters(subjectId).then(items => { if (live) setChapters(items); })
      .catch(cause => { if (live) setChapterError(cause instanceof Error ? cause.message : "章节加载失败，请重试。"); })
      .finally(() => { if (live) setChaptersLoading(false); });
    return () => { live = false; };
  }, [subjectId, retry]);
  const targets = subjects.filter(subject => (subject.category_id ?? "") === category);
  const destination = subjects.find(subject => subject.id === subjectId);
  const destinationPath = destination ? [...categoryPath(categories, destination.category_id ?? "").map(node => node.name), destination.name,
    ...(chapterId ? [chapters.find(chapter => chapter.id === chapterId)?.name ?? ""] : [])].join(" / ") : "未归属学科";
  const changed = subjectId !== (document.subject_id ?? "") || chapterId !== (document.chapter_id ?? "");
  async function submit(event: FormEvent) {
    event.preventDefault();
    if (loading || chaptersLoading || chapterError || !changed || lock.current) return;
    if (!confirming) { setConfirming(true); return; }
    lock.current = true;
    setBusy(true);
    setError("");
    try {
      await api.updateDocument(document.id, { subjectId: subjectId || null, chapter_id: chapterId || null });
      toast("资料分类已更新", "success");
      await onMoved();
      onClose();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "移动失败，请重试。");
    } finally { lock.current = false; setBusy(false); }
  }
  return <Modal compact title={confirming ? "确认移动资料" : "移动到分类"} onClose={() => !busy && onClose()}>
    <form className="space-y-4 text-sm" onSubmit={event => void submit(event)}>
      <p className="break-words text-muted">资料：{document.title}</p>
      {loading ? <p role="status">正在加载分类与学科…</p> : confirming ? <>
        <p className="break-words leading-6">将这份资料移动到「{destinationPath}」。</p>
        <p className="text-muted">仅移动这份资料；{!subjectId ? "资料将移出原学科，原章节归属会清除。" : "资料将按目标学科归类，原学科的其他内容保持不变。"}</p>
      </> : <>
        <label className="block">目标分类
          <select aria-label="目标分类" className="mt-2 w-full" value={category} disabled={busy} onChange={event => {
            const next = event.target.value;
            setCategory(next);
            setSubjectId(subjects.find(subject => (subject.category_id ?? "") === next)?.id ?? "");
            setChapterId("");
          }}>
            <option value="">未分类学科</option>
            {flattenCategories(categories).map(({ node, depth }) => <option key={node.id} value={node.id}>{"　".repeat(depth)}{node.name}</option>)}
          </select>
        </label>
        <label className="block">目标学科
          <select aria-label="目标学科" className="mt-2 w-full" value={subjectId} disabled={busy} onChange={event => { setSubjectId(event.target.value); setChapterId(""); }}>
            <option value="" disabled={!!category}>移出学科（不归属学科）</option>
            {targets.map(subject => <option key={subject.id} value={subject.id}>{subject.name}</option>)}
          </select>
        </label>
        {!!category && !targets.length && <p role="status" className="text-warning">该分类暂无学科，请先在分类中建立或归入学科，再移动资料。</p>}
        {!!subjectId && <label className="block">目标章节（可选）
          <select aria-label="目标章节" className="mt-2 w-full" value={chapterId} disabled={busy || chaptersLoading || !!chapterError} onChange={event => setChapterId(event.target.value)}>
            <option value="">不指定章节</option>
            {chapters.map(chapter => <option key={chapter.id} value={chapter.id}>{chapter.name}</option>)}
          </select>
        </label>}
        <p className="text-[13px] leading-6 text-muted">资料随目标学科归类。选择分类后，再选择该分类中的目标学科。</p>
      </>}
      {(error || chapterError) && <div role="alert" className="space-y-2 break-words text-negative"><p>{error || chapterError}</p><Button variant="ghost" disabled={busy} onClick={() => setRetry(value => value + 1)}>重试加载</Button></div>}
      <div className="flex flex-wrap justify-end gap-2">
        <Button variant="secondary" disabled={busy} onClick={() => confirming ? setConfirming(false) : onClose()}>{confirming ? "返回修改" : "取消"}</Button>
        <Button type="submit" busy={busy} disabled={loading || chaptersLoading || !!chapterError || !changed || (!!category && !subjectId)}>{confirming ? "确认移动" : "下一步"}</Button>
      </div>
    </form>
  </Modal>;
}
