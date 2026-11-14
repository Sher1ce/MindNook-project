// Domain: 教 (learning).
import { Link } from "react-router-dom";
import { Check, CheckCircle2 } from "lucide-react";
import type { LearningBlockSummary, LearningSubmitResult } from "../../api/types";
import { Badge } from "../../components/Badge";
import { Button } from "../../components/Button";
import { Card } from "../../components/Card";
import type { LearningSessionState } from "./helpers";

export function LearningSummary({
  session,
  visitedIds,
  results,
  elapsedMs,
  onSummarize,
  allCompleted,
  onBack,
  nextBlock,
  onNext,
}: {
  session: LearningSessionState;
  visitedIds: string[];
  results: LearningSubmitResult[];
  elapsedMs: number;
  onSummarize: () => void;
  allCompleted: boolean;
  onBack: () => void;
  nextBlock: LearningBlockSummary | null;
  onNext: () => void;
}) {
  const answers = results;
  const correct = answers.filter((item) => item.correct === true).length;
  const wrong = answers.filter((item) => item.correct === false).length;
  const pending = answers.filter((item) => item.correct === null).length;
  const learnedBlocks = session.blocks.filter((block) => visitedIds.includes(block.id));

  return (
    <Card className="min-w-0 animate-fade-up">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="flex items-center gap-2 text-[13px] text-muted">
            <CheckCircle2 size={16} aria-hidden="true" className="text-positive" />
            本次学习小结
          </p>
          <h2 className="mt-2 max-w-[32ch] break-words text-2xl font-normal text-text">
            {session.lesson?.title || "这一段学习完成了"}
          </h2>
          <p className="mt-2 text-[13px] leading-6 text-muted">
            学完 {learnedBlocks.length} 块，提交了 {answers.length} 次作答。
            {answers.length > 0 ? "作答已经写入学科学习档案。" : "还没有提交练习，记录里只会保留已提交的作答。"}
          </p>
        </div>
        <Badge tone={allCompleted ? "positive" : "neutral"}>{allCompleted ? "全部块完成" : "本次结束"}</Badge>
      </div>

      <dl className="mt-6 grid grid-cols-2 gap-2 sm:grid-cols-4 sm:gap-3">
        {[
          { label: "学了几块", value: learnedBlocks.length, tone: "text-text" },
          { label: "答对", value: correct, tone: "text-positive" },
          { label: "答错", value: wrong, tone: "text-negative" },
          { label: "用时", value: `${Math.floor(elapsedMs / 60000)}分${Math.floor(elapsedMs / 1000) % 60}秒`, tone: "text-text" },
        ].map((item) => (
          <div key={item.label} className="min-w-0 rounded-row bg-surface px-3 py-4 text-center">
            <dt className="text-[12px] text-muted">{item.label}</dt>
            <dd className={`num mt-1 text-2xl ${item.value ? item.tone : "text-text"}`}>
              {item.value}
            </dd>
          </div>
        ))}
      </dl>
      {pending > 0 && <p className="mt-3 text-[13px] text-muted">另有 {pending} 次作答待批改。</p>}

      <section aria-labelledby="learned-blocks-title" className="mt-6">
        <h3 id="learned-blocks-title" className="text-sm font-medium text-text">学完的块</h3>
        {learnedBlocks.length ? (
          <ol className="mt-2 space-y-2">
            {learnedBlocks.map((block) => (
              <li key={block.id} className="flex min-w-0 items-start gap-2.5 text-sm">
                <Check
                  size={15}
                  aria-hidden="true"
                  className="mt-1 shrink-0 text-positive"
                />
                <span className="min-w-0 break-words leading-6">{block.title}</span>
              </li>
            ))}
          </ol>
        ) : (
          <p className="mt-2 text-[13px] text-muted">这次还没有留下讲义块记录。</p>
        )}
      </section>

      <div className="mt-6 flex flex-wrap gap-2">
        <Button className="min-h-11" onClick={onSummarize}>让归纳师整理本次</Button>
        <Link
          to={`/subjects/${encodeURIComponent(session.subject.id)}?tab=records`}
          className="button-secondary inline-flex min-h-11 items-center justify-center rounded-control px-4 text-sm font-medium text-text"
        >
          去记录页看学情
        </Link>
        <Button className="min-h-11" variant="ghost" onClick={onBack}>回到讲义</Button>
        {nextBlock && <Button className="min-h-11" variant="secondary" onClick={onNext}>继续下一块</Button>}
      </div>
      <p className="mt-6 rounded-row bg-surface px-4 py-3 text-sm text-muted">明天学情师会给建议</p>
      <p className="num mt-4 text-[12px] text-muted">
        课时进度：服务器记录 {session.progress.done} / {session.progress.total} 课时
      </p>
    </Card>
  );
}
