import { useEffect, useState } from "react";
import { api } from "../../api/client";
import type { Document, DuplicateCandidates } from "../../api/types";
import { Button } from "../Button";
import { Modal } from "../Modal";
import { Spinner } from "../Spinner";
import { useToast } from "../Toast";

/** 跨格式同源资料自检与可逆折叠弹窗。 */
export function DuplicateMergeModal({
  subjectId, documents, onClose, onMerged,
}: {
  subjectId?: string;
  documents: Document[];
  onClose: () => void;
  onMerged: () => void | Promise<void>;
}) {
  const toast = useToast();
  const [loading, setLoading] = useState(true);
  const [data, setData] = useState<DuplicateCandidates | null>(null);
  const [mergingIdx, setMergingIdx] = useState<number | null>(null);
  const byId = new Map(documents.map((doc) => [doc.id, doc]));

  const loadCandidates = () => {
    setLoading(true);
    void api.duplicateCandidates(subjectId)
      .then((res) => setData(res))
      .catch((err: unknown) => toast(err))
      .finally(() => setLoading(false));
  };

  useEffect(() => {
    loadCandidates();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [subjectId]);

  async function handleMerge(clusterIndex: number, primaryId: string, docIds: string[]) {
    const duplicateIds = docIds.filter((item) => item !== primaryId);
    if (!duplicateIds.length) return;
    setMergingIdx(clusterIndex);
    try {
      await api.mergeDocuments({ primary_id: primaryId, duplicate_ids: duplicateIds });
      toast(`已折叠 ${duplicateIds.length} 份重复资料（已归并至主版本；暂不支持在界面一键拆回）`, "success");
      await onMerged();
      loadCandidates();
    } catch (error) {
      toast(error);
    } finally {
      setMergingIdx(null);
    }
  }

  const clusters = data?.clusters ?? [];

  return (
    <Modal title="跨格式重复资料自检与折叠" onClose={onClose}>
      <div className="space-y-4">
        <p className="text-sm text-muted">
          系统按正文指纹与切片覆盖度跨格式（图片转写、PDF、Word、文本）自动检测同源资料。合并折叠后主列表仅保留主版本并合并切片引用；当前版本暂不支持在界面一键拆回，如需保留独立副本请先导出备份。
        </p>
        {loading ? (
          <p className="flex items-center gap-2 py-4 text-sm text-muted"><Spinner />正在比对资料正文相似度…</p>
        ) : !clusters.length ? (
          <p className="rounded-row border border-line bg-surface px-4 py-3 text-sm text-muted">
            当前未发现高度相似的重复资料组。
          </p>
        ) : (
          <ul className="max-h-96 space-y-3 overflow-y-auto pr-1">
            {clusters.map((cluster, idx) => {
              const primary = byId.get(cluster.recommended_primary_id);
              const pair = data?.pairs.find((p) => (
                cluster.document_ids.includes(p.left_id) && cluster.document_ids.includes(p.right_id)
              ));
              const sim = pair ? Math.round(Math.max(pair.jaccard_similarity, pair.sequence_similarity) * 100) : null;
              return (
                <li key={cluster.recommended_primary_id} className="rounded-panel border border-line bg-surface p-3.5">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0 flex-1">
                      <p className="text-xs font-medium text-accent">
                        建议保留为主版本{sim !== null ? ` · 最高相似度 ${sim}%` : ""}
                      </p>
                      <p className="mt-1 break-words text-sm font-semibold text-text">
                        {primary?.title ?? cluster.recommended_primary_id}
                      </p>
                    </div>
                    <Button
                      disabled={mergingIdx !== null}
                      onClick={() => void handleMerge(idx, cluster.recommended_primary_id, cluster.document_ids)}
                    >
                      {mergingIdx === idx ? "折叠中…" : "合并折叠"}
                    </Button>
                  </div>
                  <div className="mt-2.5 border-t border-line pt-2 text-xs text-muted">
                    将折叠归档的同源版本：
                    <ul className="mt-1 space-y-1">
                      {cluster.document_ids.filter((id) => id !== cluster.recommended_primary_id).map((id) => {
                        const doc = byId.get(id);
                        return (
                          <li key={id} className="truncate" title={doc?.title ?? id}>
                            · {doc?.title ?? id}（{doc?.source_type ?? "未知"} · {doc?.chunk_count ?? 0} 片段）
                          </li>
                        );
                      })}
                    </ul>
                  </div>
                </li>
              );
            })}
          </ul>
        )}
        <div className="flex justify-end gap-2 pt-2">
          <Button variant="secondary" onClick={onClose}>关闭</Button>
        </div>
      </div>
    </Modal>
  );
}
