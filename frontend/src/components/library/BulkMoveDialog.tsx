import { useEffect, useState } from "react";
import { api } from "../../api/client";
import type { Chapter, Document } from "../../api/types";
import type { CategorizedSubject } from "../../api/categories";
import { Button } from "../Button";
import { Modal } from "../Modal";
import { useToast } from "../Toast";

/**
 * 批量移动：把选中的资料一起换成同一学科（可选同一章节）。
 * 后端没有批量接口，这里逐份 PATCH，失败项单独汇报，不假装全成功。
 */
export function BulkMoveDialog({
  documents, subjects, onClose, onMoved,
}: {
  documents: Document[];
  subjects: CategorizedSubject[];
  onClose: () => void;
  onMoved: () => void | Promise<void>;
}) {
  const toast = useToast();
  const [subjectId, setSubjectId] = useState("");
  const [chapterId, setChapterId] = useState("");
  const [chapters, setChapters] = useState<Chapter[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let live = true;
    setChapters([]);
    setChapterId("");
    if (!subjectId) return;
    void api.listChapters(subjectId)
      .then((data) => { if (live) setChapters(data); })
      .catch(() => { if (live) setChapters([]); });
    return () => { live = false; };
  }, [subjectId]);

  async function move() {
    if (!subjectId || busy) return;
    setBusy(true);
    setError("");
    const results = await Promise.allSettled(documents.map((doc) => api.updateDocument(doc.id, {
      subjectId,
      ...(chapterId ? { chapter_id: chapterId } : {}),
    })));
    const ok = results.filter((result) => result.status === "fulfilled").length;
    setBusy(false);
    if (ok === documents.length) {
      toast(`已移动 ${ok} 份资料`, "success");
      await onMoved();
      onClose();
      return;
    }
    setError(`${ok} / ${documents.length} 份移动成功，其余失败，可重试或单份处理。`);
    if (ok > 0) await onMoved();
  }

  return (
    <Modal title={`移动 ${documents.length} 份资料`} onClose={onClose}>
      <div className="space-y-3">
        <label className="block text-[13px] text-muted">
          目标学科
          <select
            className="mt-1 w-full"
            aria-label="目标学科"
            value={subjectId}
            onChange={(event) => setSubjectId(event.target.value)}
          >
            <option value="">选择学科…</option>
            {subjects.map((subject) => <option key={subject.id} value={subject.id}>{subject.name}</option>)}
          </select>
        </label>
        <label className="block text-[13px] text-muted">
          目标讲次 / 章节（可选）
          <select
            className="mt-1 w-full"
            aria-label="目标章节"
            value={chapterId}
            disabled={!subjectId || chapters.length === 0}
            onChange={(event) => setChapterId(event.target.value)}
          >
            <option value="">{subjectId && chapters.length === 0 ? "该学科还没有章节" : "不指定章节"}</option>
            {chapters.map((chapter) => <option key={chapter.id} value={chapter.id}>{chapter.name}</option>)}
          </select>
        </label>
        <p className="text-[13px] text-muted">学科与讲次同时生效；只选学科时保留各自原讲次归属。</p>
        {error && <p role="alert" className="text-[13px] text-negative">{error}</p>}
      </div>
      <div className="mt-5 flex flex-wrap justify-end gap-2 border-t border-line pt-4">
        <Button variant="secondary" onClick={onClose} disabled={busy}>取消</Button>
        <Button disabled={!subjectId || busy} onClick={() => void move()}>{busy ? "移动中…" : "确认移动"}</Button>
      </div>
    </Modal>
  );
}
