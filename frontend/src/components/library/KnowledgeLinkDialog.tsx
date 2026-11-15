import { useEffect, useMemo, useState } from "react";
import { api } from "../../api/client";
import type { KnowledgePoint } from "../../api/types";
import { Button } from "../Button";
import { Modal } from "../Modal";
import { Skeleton } from "../Skeleton";
import { useToast } from "../Toast";

/**
 * 关联知识点：把这份资料挂到若干知识点上（资料目前"未关联知识点"时最需要它）。
 * 走现有 PATCH /documents/{id} 的 knowledge_point_ids，不新增接口。
 */
export function KnowledgeLinkDialog({
  documentId, subjectId, onClose, onSaved,
}: {
  documentId: string;
  subjectId: string | null;
  onClose: () => void;
  onSaved: () => void | Promise<void>;
}) {
  const toast = useToast();
  const [points, setPoints] = useState<KnowledgePoint[]>([]);
  const [selected, setSelected] = useState<Set<string>>(() => new Set());
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [query, setQuery] = useState("");

  useEffect(() => {
    let live = true;
    setLoading(true);
    setError("");
    void api.listKnowledgePoints(subjectId ? { subject_id: subjectId } : {})
      .then((list) => {
        if (!live) return;
        setPoints(list);
        setSelected(new Set(list.filter((point) => (point.document_ids ?? []).includes(documentId)).map((point) => point.id)));
      })
      .catch((cause: unknown) => { if (live) setError(cause instanceof Error ? cause.message : "知识点加载失败，请重试。"); })
      .finally(() => { if (live) setLoading(false); });
    return () => { live = false; };
  }, [documentId, subjectId]);

  const filtered = useMemo(() => {
    const keyword = query.trim();
    return keyword ? points.filter((point) => point.name.includes(keyword)) : points;
  }, [points, query]);

  function toggle(id: string) {
    setSelected((old) => {
      const next = new Set(old);
      if (next.has(id)) next.delete(id); else next.add(id);
      return next;
    });
  }

  async function save() {
    if (busy) return;
    setBusy(true);
    try {
      await api.updateDocument(documentId, { knowledge_point_ids: [...selected] });
      toast(`已关联 ${selected.size} 个知识点`, "success");
      await onSaved();
      onClose();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "保存失败，请重试。");
    } finally { setBusy(false); }
  }

  return (
    <Modal title="关联知识点" onClose={onClose}>
      <p className="mb-3 text-[13px] leading-6 text-muted">
        关联后，这份资料会出现在对应知识点的证据与复习里。只列{subjectId ? "本学科" : "全部"}知识点。
      </p>
      <input
        aria-label="搜索知识点"
        className="mb-3 w-full"
        placeholder="搜索知识点…"
        value={query}
        onChange={(event) => setQuery(event.target.value)}
      />
      {loading ? (
        <Skeleton rows={4} />
      ) : error ? (
        <p role="alert" className="text-[13px] text-negative">{error}</p>
      ) : filtered.length === 0 ? (
        <p className="text-[13px] text-muted">没有匹配的知识点。可以先去掌握热力图里生成知识点。</p>
      ) : (
        <ul className="max-h-72 space-y-1 overflow-y-auto rounded-row border border-line bg-ground p-2">
          {filtered.map((point) => (
            <li key={point.id}>
              <label className="flex min-h-11 cursor-pointer items-start gap-2 rounded-row px-2 py-1.5 hover:bg-surface">
                <input
                  type="checkbox"
                  className="mt-1 h-4 w-4 shrink-0 accent-accent"
                  checked={selected.has(point.id)}
                  onChange={() => toggle(point.id)}
                  aria-label={`关联知识点「${point.name}」`}
                />
                <span className="min-w-0 flex-1">
                  <span className="block break-words text-[13px] text-text">{point.name}</span>
                  <span className="num block text-[13px] text-muted">
                    {point.chapter_name ?? "未分讲次"} · {point.evidence_count ?? 0} 条证据
                  </span>
                </span>
              </label>
            </li>
          ))}
        </ul>
      )}
      <div className="mt-5 flex flex-wrap items-center justify-between gap-2 border-t border-line pt-4">
        <span className="num text-[13px] text-muted">已选 {selected.size} 个</span>
        <div className="flex gap-2">
          <Button variant="secondary" onClick={onClose} disabled={busy}>取消</Button>
          <Button onClick={() => void save()} disabled={busy || loading}>{busy ? "保存中…" : "保存关联"}</Button>
        </div>
      </div>
    </Modal>
  );
}
