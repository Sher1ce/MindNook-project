// Domain: shared. 考试封卷结果：L1 得分卡 + 四格统计，L2 逐题明细默认折叠（仅展开错题与待判分）。
// 铁律：pending / unanswered 绝不渲染为“错误”或“0 分”，也不使用 negative 色。
import type { ExamProgress, ExamResultItem } from "../../api/types";
import { Button } from "../Button";
import { Card } from "../Card";
import { MathText } from "../MathText";

type ExamQuestion = NonNullable<ExamProgress["questions"]>[number];

export function resultBadge(item: ExamResultItem | undefined): { text: string; className: string } | null {
  if (!item) return null;
  if (item.grading_status === "unanswered") return { text: "未作答", className: "border border-line text-muted" };
  if (item.grading_status === "pending") return { text: "待判分", className: "badge-warning" };
  return item.correct ? { text: "✓ 正确", className: "badge-positive" } : { text: "✕ 错误", className: "badge-negative" };
}

function Stat({ label, value, tone }: { label: string; value: number; tone: string }) {
  return (
    <div className="min-w-0 rounded-row border border-line bg-surface px-3 py-2.5 text-center">
      <p className={`num text-2xl font-semibold leading-tight ${tone}`}>{value}</p>
      <p className="mt-0.5 text-[13px] text-muted">{label}</p>
    </div>
  );
}

export function ExamResultSummary({ progress, busy, onReveal, onRestart }: { progress: ExamProgress; busy: boolean; onReveal: () => void; onRestart: () => void }) {
  const pending = progress.pending_count ?? 0;
  const unanswered = progress.unanswered_count ?? 0;
  const timeout = progress.submitted_mode === "timeout";
  const graded = progress.graded_count ?? 0;
  const showScore = graded > 0 && typeof progress.score === "number";
  const revealed = progress.results?.some((r) => r.correct_answer !== undefined || r.reference_answer !== undefined) ?? false;
  return (
    <Card className="mb-5 space-y-4" data-exam-result>
      <div className="text-center">
        <p className="text-sm text-muted">{timeout ? "时间到，已自动封卷" : "已交卷"} · 共 {progress.total ?? 0} 题</p>
        <p className="num my-2 text-[40px] font-normal leading-tight text-text">
          {showScore ? <>{progress.score}<span className="ml-1.5 text-lg text-muted">分</span></> : <span className="text-2xl">{pending > 0 ? "等待判分" : "暂无得分"}</span>}
        </p>
        {progress.accuracy != null && (
          <p className="num text-sm text-muted">
            已判题正确率 {Math.round(progress.accuracy * 100)}%
            {unanswered > 0 ? `（已答 ${progress.answered_count ?? Math.max(0, (progress.total ?? 0) - unanswered)}/${progress.total ?? 0}，未答 ${unanswered} 题不计分）` : ""}
          </p>
        )}
        {timeout && <p className="num mt-1 text-sm font-medium text-warning">超时未答 {progress.timeout_unanswered ?? unanswered} 题</p>}
      </div>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4" aria-label="作答统计">
        <Stat label="答对" value={progress.correct_count ?? 0} tone="text-positive" />
        <Stat label="答错" value={progress.wrong_count ?? 0} tone="text-negative" />
        <Stat label="待判分" value={pending} tone="text-warning" />
        <Stat label="未作答" value={unanswered} tone="text-muted" />
      </div>
      {pending > 0 && <p className="text-center text-[13px] leading-6 text-muted">{pending} 道主观题等待判分，暂不计入得分，稍后刷新可查看。</p>}
      {progress.message && !timeout && <p className="text-center text-[13px] text-muted">{progress.message}</p>}
      <div className="flex flex-wrap justify-center gap-3">
        {!revealed && <Button busy={busy} onClick={onReveal}>查看参考答案与解析</Button>}
        <Button variant="secondary" disabled={busy} onClick={onRestart}>再考一次</Button>
      </div>
    </Card>
  );
}

function ExamQuestionResult({ item, answer }: { item: ExamResultItem; answer?: string }) {
  const given = item.your_answer ?? answer ?? "";
  const reference = item.correct_answer ?? item.reference_answer;
  return (
    <div className="space-y-2 text-sm leading-7">
      <p className="min-w-0 break-words"><span className="text-muted">你的答案：</span>{given.trim() ? <MathText content={given} /> : <span className="text-muted">未作答</span>}</p>
      {item.grading_status === "pending" && <p className="text-[13px] text-muted">主观题等待判分，暂不计分。</p>}
      {item.grading_status === "graded" && typeof item.score === "number" && <p className="num text-[13px] text-muted">本题得分 {item.score}</p>}
      {reference !== undefined ? (
        <div className="space-y-1.5 rounded-row border border-line bg-surface p-3">
          <p className="min-w-0 break-words"><span className="text-muted">参考答案：</span><MathText content={reference || "暂无"} /></p>
          {item.explanation && <p className="min-w-0 break-words text-muted"><MathText content={item.explanation} /></p>}
          {item.source_quote && <p className="min-w-0 break-words text-[13px] text-muted">原文：{item.source_quote}</p>}
        </div>
      ) : (
        <p className="text-[13px] text-muted">参考答案与解析需点上方「查看参考答案与解析」后显示。</p>
      )}
    </div>
  );
}

/** 逐题明细：以服务端 results 为准；题干缺失（刷新后的 summative）时用“第 N 题”兜底。 */
export function ExamResultList({ progress, questions, answers }: { progress: ExamProgress; questions: ExamQuestion[]; answers: Record<string, string> }) {
  const rows = progress.results ?? [];
  if (!rows.length) return null;
  const byId = new Map(questions.map((q) => [q.id, q]));
  return (
    <section aria-label="逐题明细" className="space-y-2">
      <h2 className="text-[17px] font-semibold">逐题明细</h2>
      <p className="text-[13px] text-muted">已默认展开答错与待判分的题，其余点击展开。</p>
      {rows.map((item, index) => {
        const q = byId.get(item.question_id);
        const badge = resultBadge(item);
        const needsLook = item.grading_status === "pending" || (item.grading_status === "graded" && item.correct === false);
        return (
          <details key={`${progress.attempt_id}-${item.question_id}`} id={`question-${item.question_id}`} open={needsLook} className="group rounded-panel border border-line bg-ground">
            <summary className="flex min-h-[48px] cursor-pointer list-none items-start justify-between gap-3 px-4 py-3">
              <span className="min-w-0 max-w-[68ch] break-words font-sans text-sm font-medium leading-relaxed text-text">
                {q ? <><span className="num text-muted">{q.ordinal}. </span><MathText content={q.stem} /></> : `第 ${index + 1} 题`}
              </span>
              {badge && <span className={`mt-1 h-fit shrink-0 rounded-row px-2 py-0.5 text-[12px] ${badge.className}`}>{badge.text}</span>}
            </summary>
            <div className="border-t border-line px-4 py-3">
              <ExamQuestionResult item={item} answer={answers[item.question_id]} />
            </div>
          </details>
        );
      })}
    </section>
  );
}
