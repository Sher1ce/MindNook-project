import { useEffect, useState } from "react";
import { api } from "../../api/client";
import type { AutoOrganizePreviewOut, Document } from "../../api/types";
import { Button } from "../Button";
import { Modal } from "../Modal";
import { useToast } from "../Toast";

export function AutoOrganizeModal({
  subjectId,
  subjectName,
  documents,
  onClose,
  onApplied,
}: {
  subjectId?: string;
  subjectName?: string;
  documents: Document[];
  onClose: () => void;
  onApplied: () => void;
}) {
  const toast = useToast();
  const [loading, setLoading] = useState(true);
  const [applying, setApplying] = useState(false);
  const [preview, setPreview] = useState<AutoOrganizePreviewOut | null>(null);
  const [selectedMerges, setSelectedMerges] = useState<Set<number>>(new Set());
  const [selectedTitles, setSelectedTitles] = useState<Set<string>>(new Set());
  const [selectedErrata, setSelectedErrata] = useState<Record<string, Set<number>>>({});

  const docMap = new Map(documents.map((d) => [d.id, d]));

  useEffect(() => {
    let live = true;
    setLoading(true);
    void api.autoOrganizePreview({
      subject_id: subjectId && subjectId !== "none" ? subjectId : null,
      max_analyze: 6,
    })
      .then((data) => {
        if (!live) return;
        setPreview(data);
        setSelectedMerges(new Set(data.duplicate_groups.map((_, idx) => idx)));
        const titles = new Set<string>();
        const errataMap: Record<string, Set<number>> = {};
        for (const item of data.doc_suggestions) {
          if (item.suggested_title && item.suggested_title !== item.current_title) {
            titles.add(item.document_id);
          }
          if (item.errata.length > 0) {
            errataMap[item.document_id] = new Set(item.errata.map((_, idx) => idx));
          }
        }
        setSelectedTitles(titles);
        setSelectedErrata(errataMap);
      })
      .catch((error) => {
        if (live) toast(error);
      })
      .finally(() => {
        if (live) setLoading(false);
      });
    return () => {
      live = false;
    };
  }, [subjectId, toast]);

  function toggleMerge(index: number) {
    setSelectedMerges((prev) => {
      const next = new Set(prev);
      if (next.has(index)) next.delete(index);
      else next.add(index);
      return next;
    });
  }

  function toggleTitle(docId: string) {
    setSelectedTitles((prev) => {
      const next = new Set(prev);
      if (next.has(docId)) next.delete(docId);
      else next.add(docId);
      return next;
    });
  }

  function toggleErratum(docId: string, idx: number) {
    setSelectedErrata((prev) => {
      const current = new Set(prev[docId] ?? []);
      if (current.has(idx)) current.delete(idx);
      else current.add(idx);
      return { ...prev, [docId]: current };
    });
  }

  async function applyAll() {
    if (!preview) return;
    const mergeGroups = preview.duplicate_groups
      .filter((_, idx) => selectedMerges.has(idx))
      .map((group) => ({
        primary_id: group.recommended_primary_id,
        duplicate_ids: group.document_ids.filter((id) => id !== group.recommended_primary_id),
      }))
      .filter((group) => group.duplicate_ids.length > 0);

    const docFixes = preview.doc_suggestions
      .map((item) => {
        const applyTitle = selectedTitles.has(item.document_id) && Boolean(item.suggested_title);
        const indices = Array.from(selectedErrata[item.document_id] ?? []).sort((a, b) => a - b);
        if (!applyTitle && indices.length === 0) return null;
        return {
          document_id: item.document_id,
          base_hash: item.base_hash,
          suggested_title: applyTitle ? item.suggested_title : null,
          apply_title: applyTitle,
          errata_indices: indices,
        };
      })
      .filter((item): item is NonNullable<typeof item> => item !== null);

    if (mergeGroups.length === 0 && docFixes.length === 0) {
      toast("当前没有勾选需要执行的合并或勘正项");
      return;
    }

    setApplying(true);
    try {
      const res = await api.autoOrganizeApply({ merge_groups: mergeGroups, doc_fixes: docFixes });
      toast(
        `整理完成：合并 ${res.merged_groups} 组（折叠 ${res.folded_documents} 份），勘正 ${res.fixed_documents} 份（应用 ${res.applied_errata_count} 处）${res.skipped.length ? `，跳过 ${res.skipped.length} 项` : ""}。`,
        "success",
      );
      onApplied();
    } catch (error) {
      toast(error);
    } finally {
      setApplying(false);
    }
  }

  const actionableFixes = (preview?.doc_suggestions ?? []).filter(
    (item) => (item.suggested_title && item.suggested_title !== item.current_title) || item.errata.length > 0 || item.warnings.length > 0,
  );

  return (
    <Modal title={`一键智能整理${subjectName ? ` · ${subjectName}` : ""}`} onClose={onClose}>
      <div className="space-y-4 text-sm">
        {loading ? (
          <div className="py-8 text-center text-xs text-muted">
            正在对资料库进行跨格式重复扫描与 AI 内容自检（最多分析 6 份异常/待整理资料）…
          </div>
        ) : !preview ? (
          <p className="text-xs text-negative">自检预览失败，请稍后重试。</p>
        ) : (
          <>
            <section className="space-y-2">
              <h3 className="text-xs font-semibold text-text">
                1. 同内容 / 多格式合并（{preview.duplicate_groups.length} 组）
              </h3>
              {preview.duplicate_groups.length === 0 ? (
                <p className="rounded-row border border-line bg-surface px-3 py-2 text-xs text-muted">
                  当前范围未发现可自动合并的重复资料组。
                </p>
              ) : (
                <div className="max-h-44 space-y-2 overflow-y-auto">
                  {preview.duplicate_groups.map((group, idx) => {
                    const primary = docMap.get(group.recommended_primary_id);
                    const dupNames = group.document_ids
                      .filter((id) => id !== group.recommended_primary_id)
                      .map((id) => docMap.get(id)?.title ?? id.slice(0, 8));
                    return (
                      <label key={idx} className="flex cursor-pointer items-start gap-2.5 rounded-row border border-line bg-surface p-2.5 text-xs">
                        <input
                          type="checkbox"
                          className="mt-0.5"
                          checked={selectedMerges.has(idx)}
                          onChange={() => toggleMerge(idx)}
                        />
                        <div className="min-w-0 flex-1">
                          <div className="font-medium text-text">保留主文档：{primary?.title ?? group.recommended_primary_id}</div>
                          <div className="mt-0.5 text-muted">折叠并入：{dupNames.join("、")}（合并切片至主版本，暂不支持界面拆回）</div>
                        </div>
                      </label>
                    );
                  })}
                </div>
              )}
            </section>

            <section className="space-y-2">
              <h3 className="text-xs font-semibold text-text">
                2. 资料自检、乱码改名与错误勘正（{actionableFixes.length} 份待关注）
              </h3>
              {actionableFixes.length === 0 ? (
                <p className="rounded-row border border-line bg-surface px-3 py-2 text-xs text-muted">
                  抽检资料标题与正文均正常，暂无需要勘正的条目。
                </p>
              ) : (
                <div className="max-h-60 space-y-2 overflow-y-auto">
                  {actionableFixes.map((item) => (
                    <div key={item.document_id} className="rounded-row border border-line bg-surface p-2.5 text-xs">
                      <div className="font-medium text-text">{item.current_title}</div>
                      {item.suggested_title && item.suggested_title !== item.current_title && (
                        <label className="mt-1.5 flex cursor-pointer items-center gap-2 text-accent">
                          <input
                            type="checkbox"
                            checked={selectedTitles.has(item.document_id)}
                            onChange={() => toggleTitle(item.document_id)}
                          />
                          <span>规范标题 → {item.suggested_title}</span>
                        </label>
                      )}
                      {item.errata.map((err, eIdx) => (
                        <label key={eIdx} className="mt-1.5 flex cursor-pointer items-start gap-2 text-muted">
                          <input
                            type="checkbox"
                            className="mt-0.5"
                            checked={Boolean(selectedErrata[item.document_id]?.has(eIdx))}
                            onChange={() => toggleErratum(item.document_id, eIdx)}
                          />
                          <span>
                            <span className="text-negative line-through">{err.original}</span>
                            {" → "}
                            <span className="font-medium text-positive">{err.correction}</span>
                            {err.reason ? `（${err.reason}）` : ""}
                          </span>
                        </label>
                      ))}
                      {item.warnings.length > 0 && item.errata.length === 0 && (
                        <p className="mt-1 text-warning">{item.warnings[0]}</p>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </section>
          </>
        )}

        <div className="flex justify-end gap-2 border-t border-line pt-3">
          <Button variant="secondary" onClick={onClose}>取消</Button>
          <Button
            busy={applying}
            disabled={loading || !preview || (preview.duplicate_groups.length === 0 && actionableFixes.length === 0)}
            onClick={() => void applyAll()}
          >
            一键执行合并与勘正
          </Button>
        </div>
      </div>
    </Modal>
  );
}
