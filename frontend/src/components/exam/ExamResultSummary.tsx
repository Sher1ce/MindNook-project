// Domain: shared. 考试封卷后的成绩概览与逐题状态；pending / unanswered 绝不渲染为“错误”或“0 分”。
import type { ExamProgress, ExamResultItem } from "../../api/types";
import { Button } from "../Button";
import { Card } from "../Card";
import { MathText } from "../MathText";

export function resultBadge(item: ExamResultItem | undefined): { text: string; className: string } | null {
  if (!item) return null;
  if (item.grading_status === "unanswered") return { text: "未作答", className: "bg-ground text-muted" };
  if (item.grading_status === "pending") return { text: "待人工判分", className: "badge-warning" };
  return item.correct ? { text: "✓ 正确", className: "badge-positive" } : { text: "✕ 错误", className: "badge-negative" };
}

export function ExamResultSummary({ progress, busy, onReveal, onRestart }: { progress: ExamProgress; busy: boolean; onReveal: () => void; onRestart: () => void }) {
  const pending = progress.pending_count ?? 0;
  const timeout = progress.submitted_mode === "timeout";
  const graded = progress.graded_count ?? 0;
  const showScore = graded > 0 && typeof progress.score === "number";
  const revealed = progress.results?.some((r) => r.correct_answer !== undefined || r.reference_answer !== undefined) ?? false;
  return (
    <Card className="mb-5 text-center" data-exam-result>
      <p className="text-sm text-muted">{timeout ? "时间到，已自动封卷" : "已交卷"}</p>
      <p className="num my-3 text-[32px] font-normal text-text">
        {showScore ? <>{progress.score}<span className="ml-2 text-lg">分</span></> : <span className="text-lg">{pending > 0 ? "待人工判分" : "暂无得分"}</span>}
      </p>
      <p className="num text-sm text-muted">
        共 {progress.total ?? 0} 题 · 答对 {progress.correct_count ?? 0} · 答错 {progress.wrong_count ?? 0}
        {pending > 0 ? ` · 待判分 ${pending}` : ""} · 未作答 {progress.unanswered_count ?? 0}
        {progress.accuracy != null ? ` · 正确率 ${Math.round(progress.accuracy * 100)}%` : ""}
      </p>
      {timeout && <p className="num mt-2 text-sm text-text">超时未答 {progress.timeout_unanswered ?? progress.unanswered_count ?? 0} 题</p>}
      {pending > 0 && <p className="mt-2 text-sm text-muted">另有 {pending} 题主观题等待判分，未计入得分，稍后可刷新查看。</p>}
      {progress.message && !timeout && <p className="mt-2 text-sm text-muted">{progress.message}</p>}
      <div className="mt-4 flex flex-wrap justify-center gap-3">
        {!revealed && <Button variant="secondary" busy={busy} onClick={onReveal}>查看参考答案与解析</Button>}
        <Button variant="secondary" disabled={busy} onClick={onRestart}>再考一次</Button>
      </div>
    </Card>
  );
}

export function ExamQuestionResult({ item, answer }: { item: ExamResultItem | undefined; answer?: string }) {
  if (!item) return null;
  const given = item.your_answer ?? answer ?? "";
  const reference = item.correct_answer ?? item.reference_answer;
  return (
    <div className="mt-3 space-y-2 text-sm">
      <p className="min-w-0 break-words text-muted">你的答案：{given.trim() ? <MathText content={given} /> : "未作答"}</p>
      {item.grading_status === "pending" && <p className="text-muted">主观题等待判分，暂不计分。</p>}
      {item.grading_status === "graded" && typeof item.score === "number" && <p className="num text-muted">得分 {item.score}</p>}
      {reference !== undefined && (
        <div className="space-y-1 rounded-row border border-line bg-ground p-3">
          <p className="min-w-0 break-words">参考答案：<MathText content={reference || "暂无"} /></p>
          {item.explanation && <p className="min-w-0 break-words text-muted"><MathText content={item.explanation} /></p>}
          {item.source_quote && <p className="min-w-0 break-words text-[13px] text-muted">原文：{item.source_quote}</p>}
        </div>
      )}
    </div>
  );
}
