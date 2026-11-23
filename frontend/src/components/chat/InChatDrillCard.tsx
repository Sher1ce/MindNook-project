import { useState } from "react";
import { CheckCircle2, ClipboardCheck, XCircle } from "lucide-react";
import { api } from "../../api/client";
import type { DrillGrade, InChatDrill } from "../../api/types";
import { MathText } from "../MathText";
import { useToast } from "../Toast";

/** 对话内错题重测/巩固作答卡片：提交后由服务端确定性判分并写入真实学习证据。 */
export function InChatDrillCard({ drill }: { drill: InChatDrill }) {
  const toast = useToast();
  const [answer, setAnswer] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [grade, setGrade] = useState<DrillGrade | null>(null);

  async function submit() {
    const trimmed = answer.trim();
    if (!trimmed || submitting || grade) return;
    setSubmitting(true);
    try {
      const res = await api.submitChatDrill(drill.drill_id, { answer: trimmed });
      setGrade(res);
    } catch (error) {
      toast(error);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="mt-3 rounded-panel border border-line bg-surface/65 p-3.5 text-sm">
      <div className="mb-2 flex items-center gap-1.5 text-xs font-medium text-accent">
        <ClipboardCheck size={14} aria-hidden="true" />
        <span>对话内错题重测</span>
      </div>

      <div className="mb-3 leading-relaxed text-text">
        <MathText content={drill.stem} />
      </div>

      {drill.options.length > 0 ? (
        <div className="mb-3 space-y-1.5" role="radiogroup" aria-label="选择答案">
          {drill.options.map((opt) => {
            const active = answer === opt.key;
            return (
              <button
                key={opt.key}
                type="button"
                disabled={Boolean(grade) || submitting}
                onClick={() => setAnswer(opt.key)}
                className={`flex w-full items-start gap-2 rounded-row border px-3 py-2 text-left text-xs transition-colors ${
                  active
                    ? "border-accent bg-accent/10 text-text"
                    : "border-line bg-ground text-text hover:border-accent/40"
                }`}
              >
                <span className="font-semibold text-accent">{opt.key}.</span>
                <span className="min-w-0 flex-1"><MathText content={opt.text} /></span>
              </button>
            );
          })}
        </div>
      ) : (
        <input
          type="text"
          value={answer}
          disabled={Boolean(grade) || submitting}
          onChange={(event) => setAnswer(event.target.value)}
          placeholder="输入你的答案…"
          className="mb-3 w-full rounded-control border border-line bg-ground px-3 py-1.5 text-sm text-text focus:border-accent focus:outline-none"
        />
      )}

      {grade ? (
        <div
          className={`flex items-center gap-2 rounded-row px-3 py-2 text-xs font-medium ${
            grade.correct ? "bg-accent/10 text-accent" : "bg-warning/10 text-warning"
          }`}
        >
          {grade.correct ? <CheckCircle2 size={14} /> : <XCircle size={14} />}
          <span>
            {grade.correct
              ? `回答正确${grade.redo_verified ? " · 错题已标记复测通过" : ""}（已记录 ${grade.evidence_ids.length} 条学习证据）`
              : "回答有误，已保留在待复测队列，可以继续让我帮你剖析卡点。"}
          </span>
        </div>
      ) : (
        <button
          type="button"
          disabled={!answer.trim() || submitting}
          onClick={() => void submit()}
          className="rounded-control bg-accent px-3.5 py-1.5 text-xs font-medium text-accent-ink transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-40"
        >
          {submitting ? "判分中…" : "提交答案"}
        </button>
      )}
    </div>
  );
}
