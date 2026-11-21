import { useEffect, useState } from "react";
import { api } from "../../api/client";
import type { Document, DocumentAssistantAnalyze } from "../../api/types";
import { Button } from "../Button";
import { Modal } from "../Modal";
import { Spinner } from "../Spinner";
import { useToast } from "../Toast";

const ROLE_OPTIONS = [
  { value: "lecture", label: "正课讲义" },
  { value: "exercise", label: "习题 / 练习" },
  { value: "answer", label: "参考答案" },
  { value: "vocabulary", label: "词汇 / 背诵表" },
  { value: "archive", label: "归档产物" },
  { value: "other", label: "其他资料" },
] as const;

/** AI 文档助手：优化标题、识别资料角色、核实错漏并生成快照保护的局部勘误。 */
export function DocumentAssistantModal({
  document, onClose, onApplied,
}: {
  document: Document;
  onClose: () => void;
  onApplied: () => void | Promise<void>;
}) {
  const toast = useToast();
  const [loading, setLoading] = useState(true);
  const [applying, setApplying] = useState(false);
  const [analysis, setAnalysis] = useState<DocumentAssistantAnalyze | null>(null);
  const [title, setTitle] = useState(document.title);
  const [applyTitle, setApplyTitle] = useState(true);
  const [docRole, setDocRole] = useState(document.doc_role ?? "");
  const [applyRole, setApplyRole] = useState(true);
  const [selectedErrata, setSelectedErrata] = useState<Set<number>>(() => new Set());

  useEffect(() => {
    let live = true;
    setLoading(true);
    void api.assistantAnalyzeDocument(document.id)
      .then((res) => {
        if (!live) return;
        setAnalysis(res);
        if (res.suggested_title) setTitle(res.suggested_title);
        if (res.suggested_role) setDocRole(res.suggested_role);
        setSelectedErrata(new Set(res.errata_findings.map((_, i) => i)));
      })
      .catch((error: unknown) => {
        if (live) toast(error);
      })
      .finally(() => {
        if (live) setLoading(false);
      });
    return () => { live = false; };
  }, [document.id, toast]);

  async function handleApply() {
    if (!analysis) return;
    setApplying(true);
    try {
      const patches = analysis.errata_findings
        .filter((_, idx) => selectedErrata.has(idx))
        .map(({ locator, original, correction }) => ({ locator, original, correction }));
      await api.assistantApplyDocument(document.id, {
        base_hash: analysis.base_hash,
        title: applyTitle && title.trim() ? title.trim() : null,
        doc_role: applyRole && docRole ? docRole : null,
        errata_patches: patches,
      });
      toast("已保存历史快照并应用文档整理", "success");
      await onApplied();
      onClose();
    } catch (error) {
      toast(error);
    } finally {
      setApplying(false);
    }
  }

  return (
    <Modal title="AI 文档助手整理" onClose={onClose}>
      <div className="space-y-4">
        {loading ? (
          <p className="flex items-center gap-2 py-6 text-sm text-muted"><Spinner />正在核实资料内容、标题与潜在勘误…</p>
        ) : !analysis ? (
          <p className="text-sm text-negative">分析失败，请稍后重试。</p>
        ) : (
          <>
            {analysis.degraded && (
              <p className="rounded-row border border-warning/40 bg-surface px-3 py-2 text-xs text-warning">
                模型分析超时或未配置，已降级展示本地规则建议；你仍可手动调整标题与资料角色。
              </p>
            )}
            <div className="space-y-3 rounded-panel border border-line bg-surface p-3.5 text-sm">
              <label className="flex items-center gap-2 font-medium text-text">
                <input type="checkbox" checked={applyTitle} onChange={(e) => setApplyTitle(e.target.checked)} className="accent-accent" />
                优化文档标题
              </label>
              <input
                type="text"
                value={title}
                disabled={!applyTitle}
                onChange={(e) => setTitle(e.target.value)}
                className="w-full"
                placeholder="输入清晰的文档标题"
              />
              <label className="flex items-center gap-2 pt-1 font-medium text-text">
                <input type="checkbox" checked={applyRole} onChange={(e) => setApplyRole(e.target.checked)} className="accent-accent" />
                归类资料角色
              </label>
              <select value={docRole} disabled={!applyRole} onChange={(e) => setDocRole(e.target.value)} className="w-full">
                <option value="">不指定角色</option>
                {ROLE_OPTIONS.map((opt) => <option key={opt.value} value={opt.value}>{opt.label}</option>)}
              </select>
            </div>

            {analysis.layout_summary && (
              <p className="text-xs leading-relaxed text-muted">排版与内容诊断：{analysis.layout_summary}</p>
            )}

            <div className="space-y-2">
              <p className="text-sm font-medium text-text">
                内容核实与勘误建议（{analysis.errata_findings.length} 条）
              </p>
              {!analysis.errata_findings.length ? (
                <p className="rounded-row border border-line bg-ground px-3 py-2.5 text-xs text-muted">
                  未检测到需要修订的拼写、释义或格式错误。
                </p>
              ) : (
                <ul className="max-h-56 space-y-2 overflow-y-auto pr-1">
                  {analysis.errata_findings.map((item, idx) => (
                    <li key={idx} className="rounded-row border border-line bg-ground p-3 text-xs">
                      <label className="flex cursor-pointer items-start gap-2">
                        <input
                          type="checkbox"
                          checked={selectedErrata.has(idx)}
                          onChange={(e) => setSelectedErrata((old) => {
                            const next = new Set(old);
                            if (e.target.checked) next.add(idx);
                            else next.delete(idx);
                            return next;
                          })}
                          className="mt-0.5 accent-accent"
                        />
                        <div className="min-w-0 flex-1 space-y-1">
                          <p className="font-medium text-text">{item.locator} · {item.reason}</p>
                          <p className="break-words text-negative line-through">{item.original}</p>
                          <p className="break-words text-positive">{item.correction}</p>
                        </div>
                      </label>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </>
        )}
        <div className="flex justify-end gap-2 pt-2">
          <Button variant="secondary" disabled={applying} onClick={onClose}>取消</Button>
          <Button disabled={loading || applying || !analysis} onClick={() => void handleApply()}>
            {applying ? "应用中…" : "确认应用（自动留存快照）"}
          </Button>
        </div>
      </div>
    </Modal>
  );
}
