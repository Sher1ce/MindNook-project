import { useState } from "react";
import { Download } from "lucide-react";
import { api } from "../api/client";
import type { Subject, SubjectMergeOut } from "../api/types";
import { Button } from "./Button";
import { Modal } from "./Modal";
import { useToast } from "./Toast";

/** 合成学科大笔记弹窗：选学科 → 预览章节清单与 Front Matter → 一键导出 .md。 */
export function SubjectMergeDialog({ subjects, onClose }: { subjects: Subject[]; onClose: () => void }) {
  const toast = useToast();
  const [subjectId, setSubjectId] = useState(subjects[0]?.id ?? "");
  const [includeDrafts, setIncludeDrafts] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<SubjectMergeOut | null>(null);

  async function handleMerge() {
    if (!subjectId || busy) return;
    setBusy(true);
    setError("");
    try {
      const merged = await api.mergeSubjectNotes({ subject_id: subjectId, include_drafts: includeDrafts });
      setResult(merged);
      toast(`已合并 ${merged.chapter_count} 份章节笔记`, "success");
    } catch (err) {
      setError(err instanceof Error ? err.message : "合并失败，请稍后重试。");
    } finally {
      setBusy(false);
    }
  }

  function handleDownload() {
    if (!result) return;
    const blob = new Blob([result.markdown], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${result.subject_name}-学科大笔记.md`;
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <Modal title="合成学科大笔记" onClose={onClose}>
      <div className="space-y-3">
        <label className="block text-[13px] text-muted">
          选择学科
          <select
            aria-label="选择合并学科"
            className="mt-1 w-full"
            value={subjectId}
            disabled={busy}
            onChange={(e) => { setSubjectId(e.target.value); setResult(null); }}
          >
            {subjects.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
        </label>
        <label className="flex items-center gap-2 text-[13px] text-text">
          <input
            type="checkbox"
            checked={includeDrafts}
            disabled={busy}
            onChange={(e) => { setIncludeDrafts(e.target.checked); setResult(null); }}
          />
          包含草稿笔记（默认仅合并已定稿）
        </label>
        <p className="text-[13px] leading-6 text-muted">
          纯本地整理：保留每章来源、版本号与 YAML Front Matter，不剧透自测答案，也不重复写入掌握度证据。
        </p>
        {error && <p role="alert" className="text-[13px] text-negative">{error}</p>}
        {result && (
          <div className="space-y-2 rounded-row border border-line bg-surface p-3 text-[13px]">
            <p className="font-medium text-text">
              {result.title} · 共 {result.chapter_count} 章 · {result.citations.length} 条引用
            </p>
            <ul className="max-h-32 space-y-1 overflow-y-auto text-muted">
              {result.chapters.map((ch) => (
                <li key={ch.note_id} title={ch.title} className="truncate">
                  · {ch.title}（v{ch.version} · {ch.status === "confirmed" ? "定稿" : "草稿"}）
                </li>
              ))}
            </ul>
            <pre className="max-h-40 overflow-auto rounded-row bg-ground p-2 text-xs text-text">{result.markdown.slice(0, 600)}{result.markdown.length > 600 ? "\n…" : ""}</pre>
          </div>
        )}
      </div>
      <div className="mt-5 flex flex-wrap justify-end gap-2 border-t border-line pt-4">
        <Button variant="secondary" onClick={onClose} disabled={busy}>关闭</Button>
        {result && (
          <Button variant="secondary" onClick={handleDownload}>
            <Download size={15} aria-hidden="true" />导出 .md
          </Button>
        )}
        <Button disabled={!subjectId || busy} busy={busy} onClick={() => void handleMerge()}>
          {result ? "重新合并" : "生成大笔记"}
        </Button>
      </div>
    </Modal>
  );
}
