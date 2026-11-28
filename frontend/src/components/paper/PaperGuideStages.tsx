import type { MutableRefObject } from "react";
import { AlertTriangle, CheckCircle2, Eye, Lock, RotateCcw, XCircle } from "lucide-react";
import type { GuideAnswerResult, GuideRevealResult, GuideStage } from "../../api/types";
import { Badge } from "../Badge";
import { Button } from "../Button";
import { MarkdownAnswer } from "../MarkdownAnswer";
import { ProgressBar } from "../ProgressBar";

const LOCATOR_LABELS: Record<string, string> = {
  research_question: "研究问题",
  methods: "方法",
  data_and_experiments: "数据与实验",
  main_findings: "主要结论",
  limitations: "局限性",
  reproducibility: "可复现要点",
  glossary: "术语表",
  key_formulas: "关键公式",
};

function locatorLabel(locator: string): string {
  return LOCATOR_LABELS[locator] ?? locator;
}

/** 阶段讲解正文：text 块按 markdown 渲染，math 块按块公式渲染。 */
function StageBlocks({ blocks }: { blocks: { kind: "text" | "math"; text: string }[] }) {
  return (
    <div className="min-w-0 space-y-3">
      {blocks.map((block, index) =>
        block.kind === "math" ? (
          <div key={index} className="min-w-0 overflow-x-auto">
            <MarkdownAnswer content={`$$\n${block.text}\n$$`} />
          </div>
        ) : (
          <MarkdownAnswer key={index} content={block.text} />
        ),
      )}
    </div>
  );
}

export function StageStepper({ stages }: { stages: GuideStage[] }) {
  const passed = stages.filter(stage => stage.passed).length;
  const completed = stages.every(stage => stage.passed);
  return (
    <div className="min-w-0 space-y-3">
      <ProgressBar
        value={stages.length ? (passed / stages.length) * 100 : 0}
        label="四阶段导读进度"
      />
      <ol aria-label="四阶段导读进度" className="grid min-w-0 grid-cols-2 gap-2 sm:grid-cols-4">
        {stages.map(stage => {
          const isCurrent = !completed && !stage.passed && !stage.locked;
          return (
            <li key={stage.stage} aria-current={isCurrent ? "step" : undefined}
              className={`min-w-0 rounded-row border px-2.5 py-2 text-left ${
                stage.passed
                  ? "border-positive/50 bg-surface"
                  : isCurrent
                    ? "border-accent bg-surface"
                    : "border-line text-muted"
              }`}>
              <span className="flex min-w-0 items-center gap-1.5">
                <span className={`num shrink-0 text-[11px] ${isCurrent ? "text-accent" : ""}`}>
                  {stage.stage}
                </span>
                {stage.passed ? (
                  <CheckCircle2 size={13} aria-hidden="true" className="shrink-0 text-positive" />
                ) : stage.locked ? (
                  <Lock size={13} aria-hidden="true" className="shrink-0 text-muted" />
                ) : null}
                <span className="min-w-0 break-words text-[12px] leading-4">{stage.title}</span>
              </span>
            </li>
          );
        })}
      </ol>
    </div>
  );
}

function FeedbackBlock({ title, children, tone }: {
  title: string;
  children: string;
  tone?: "warning";
}) {
  if (!children.trim()) return null;
  return (
    <div
      className={`min-w-0 rounded-row border-l-2 bg-surface px-3 py-2.5 text-[13px] leading-6 ${
        tone === "warning" ? "border-warning" : "border-control"
      }`}
    >
      <p className={`text-[11px] font-medium ${tone === "warning" ? "text-warning" : "text-muted"}`}>
        {title}
      </p>
      <div className="mt-1 break-words">
        <MarkdownAnswer content={children} />
      </div>
    </div>
  );
}

export function StageSection({
  stage,
  isCurrent,
  drafts,
  setDrafts,
  submitting,
  submitError,
  review,
  reveals,
  revealing,
  revealError,
  redoing,
  rereadStage,
  stageRefs,
  explainRefs,
  onSubmit,
  onReveal,
  onRedo,
  onReread,
  onNext,
}: {
  stage: GuideStage;
  isCurrent: boolean;
  drafts: Record<number, string>;
  setDrafts: (update: (previous: Record<number, string>) => Record<number, string>) => void;
  submitting: boolean;
  submitError: string;
  review: GuideAnswerResult | null;
  reveals: Record<number, GuideRevealResult>;
  revealing: boolean;
  revealError: string;
  redoing: boolean;
  rereadStage: number | null;
  stageRefs: MutableRefObject<Record<number, HTMLElement | null>>;
  explainRefs: MutableRefObject<Record<number, HTMLElement | null>>;
  onSubmit: (stage: number) => void;
  onReveal: (stage: number) => void;
  onRedo: () => void;
  onReread: () => void;
  onNext: () => void;
}) {
  const checkpoint = stage.checkpoint;
  const myReview = review && review.stage === stage.stage ? review : null;
  const answeredNow = Boolean(myReview);
  const showComposer = isCurrent && !answeredNow && (!checkpoint?.answered || redoing);
  const revealed = Boolean(checkpoint?.revealed) || Boolean(reveals[stage.stage]);
  const reveal = reveals[stage.stage];
  const answerText = reveal?.answer ?? checkpoint?.answer;
  const explanationText = reveal?.explanation ?? checkpoint?.explanation;
  const body = (
    <div className="min-w-0 space-y-4 pt-1">
      {stage.goal && <p className="text-sm text-muted">目标：{stage.goal}</p>}
      <div
        ref={node => { explainRefs.current[stage.stage] = node; }}
        className={`min-w-0 rounded-row transition-shadow duration-300 ${
          rereadStage === stage.stage ? "ring-2 ring-accent" : ""
        }`}
        aria-label={`第 ${stage.stage} 阶段讲解`}
      >
        <StageBlocks blocks={stage.content_blocks ?? []} />
      </div>
      {stage.analogy && (
        <blockquote className="min-w-0 rounded-row border-l-2 border-accent bg-surface px-3 py-2.5">
          <p className="text-[11px] font-medium text-muted">生活类比</p>
          <div className="mt-1 break-words text-[13px] leading-6">
            <MarkdownAnswer content={stage.analogy} />
          </div>
        </blockquote>
      )}
      {stage.source_refs && stage.source_refs.length > 0 && (
        <div className="min-w-0 space-y-2">
          <p className="text-[11px] font-medium text-muted">原文引用</p>
          {stage.source_refs.map((ref, index) => (
            <blockquote key={index} className="min-w-0 rounded-row border border-line bg-ground px-3 py-2.5">
              <p className="break-words whitespace-pre-wrap text-[13px] leading-6">“{ref.quote}”</p>
              <footer className="mt-1 text-[11px] text-muted">出处：{locatorLabel(ref.locator)}</footer>
            </blockquote>
          ))}
        </div>
      )}
      {checkpoint && (
        <div className="min-w-0 space-y-3" aria-label={`第 ${stage.stage} 阶段检查点`}>
          <p className="flex items-start gap-1.5 text-sm font-medium leading-6">
            <AlertTriangle size={15} aria-hidden="true" className="mt-1 shrink-0 text-accent" />
            <span className="min-w-0 break-words">检查点：{checkpoint.question}</span>
          </p>
          {showComposer ? (
            <div className="min-w-0 space-y-3">
              <textarea
                aria-label={`第 ${stage.stage} 阶段检查点答案`}
                className="min-h-28 w-full"
                value={drafts[stage.stage] ?? ""}
                disabled={submitting}
                onChange={event =>
                  setDrafts(previous => ({ ...previous, [stage.stage]: event.target.value }))}
                placeholder="用自己的话回答…"
                maxLength={8000}
              />
              <div className="flex flex-wrap items-center gap-3">
                <Button busy={submitting} disabled={submitting || !(drafts[stage.stage] ?? "").trim()}
                  onClick={() => onSubmit(stage.stage)}>
                  提交作答
                </Button>
                {checkpoint?.answered ? (
                  revealed ? null : (
                    <Button variant="secondary" busy={revealing} disabled={revealing}
                      onClick={() => onReveal(stage.stage)}>
                      <Eye size={15} aria-hidden="true" />
                      查看解析
                    </Button>
                  )
                ) : (
                  <Button variant="ghost" disabled title="先作答后才能查看解析">
                    <Eye size={15} aria-hidden="true" />
                    查看解析
                  </Button>
                )}
                <span className="text-[12px] text-muted">提交后立即判分；答案与解析点「查看解析」才会显示。</span>
              </div>
              {submitError && <p role="alert" className="text-sm text-negative">{submitError}</p>}
              {revealError && <p role="alert" className="text-sm text-negative">{revealError}</p>}
            </div>
          ) : (
            <div className="min-w-0 space-y-3">
              {myReview || checkpoint.answered ? (
                <div
                  role="status"
                  className="min-w-0 rounded-row border border-line bg-ground p-4 animate-fade-up"
                >
                  <div className="flex flex-wrap items-center gap-2">
                    {(myReview ? myReview.passed : stage.passed) ? (
                      <>
                        <CheckCircle2 size={18} aria-hidden="true" className="shrink-0 text-positive" />
                        <p className="text-sm font-medium">回答正确</p>
                        <Badge tone="positive">已通过</Badge>
                      </>
                    ) : (
                      <>
                        <XCircle size={18} aria-hidden="true" className="shrink-0 text-negative" />
                        <p className="text-sm font-medium">再想一想</p>
                        <Badge tone="warning">可再答一次</Badge>
                      </>
                    )}
                    {checkpoint.attempts > 0 && (
                      <span className="text-[12px] text-muted">已尝试 {checkpoint.attempts} 次</span>
                    )}
                  </div>
                  {myReview?.feedback && (
                    <FeedbackBlock title="判分依据">{myReview.feedback}</FeedbackBlock>
                  )}
                  {(myReview?.misconception || checkpoint.misconception) && (
                    <FeedbackBlock title="误解解释" tone="warning">
                      {myReview?.misconception || checkpoint.misconception || ""}
                    </FeedbackBlock>
                  )}
                  {myReview?.suggestion && (
                    <FeedbackBlock title="重讲建议">{myReview.suggestion}</FeedbackBlock>
                  )}
                  {revealed ? (
                    <div className="mt-3 min-w-0 rounded-row bg-surface px-3 py-2.5">
                      <p className="text-[11px] font-medium text-muted">参考答案</p>
                      <p className="mt-1 break-words text-[13px] leading-6">{answerText || "暂无"}</p>
                      {explanationText && (
                        <div className="mt-2 min-w-0 break-words">
                          <p className="text-[11px] font-medium text-muted">解析</p>
                          <div className="mt-1 text-[13px] leading-6">
                            <MarkdownAnswer content={explanationText} />
                          </div>
                        </div>
                      )}
                    </div>
                  ) : (
                    <div className="mt-3 min-w-0 space-y-2">
                      <Button variant="secondary" busy={revealing} disabled={revealing}
                        onClick={() => onReveal(stage.stage)}>
                        <Eye size={15} aria-hidden="true" />
                        查看解析
                      </Button>
                      {revealError && <p role="alert" className="text-sm text-negative">{revealError}</p>}
                    </div>
                  )}
                  {(myReview ? myReview.passed : stage.passed) ? (
                    <div className="mt-4 flex flex-wrap gap-2">
                      <Button className="min-h-11" onClick={onNext}>进入下一阶段</Button>
                    </div>
                  ) : (
                    <div className="mt-4 flex flex-wrap gap-2">
                      <Button variant="secondary" className="min-h-11" onClick={onReread}>
                        <RotateCcw size={15} aria-hidden="true" />
                        重讲这一段
                      </Button>
                      {isCurrent && (
                        <Button variant="ghost" className="min-h-11" onClick={onRedo}>重新作答</Button>
                      )}
                    </div>
                  )}
                </div>
              ) : (
                <p className="text-[13px] text-muted">该阶段通过后解锁，检查点答案在提交后显示。</p>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );

  return (
    <section
      ref={node => { stageRefs.current[stage.stage] = node; }}
      className="min-w-0 scroll-mt-8 rounded-row border border-line bg-ground p-4 sm:p-5"
      aria-labelledby={`guide-stage-${stage.stage}-title`}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 id={`guide-stage-${stage.stage}-title`}
          className={`min-w-0 break-words text-sm font-medium leading-6 ${isCurrent ? "text-accent" : ""}`}>
          {stage.title}
        </h3>
        <span className="flex shrink-0 flex-wrap items-center justify-end gap-2">
          {stage.passed && <Badge tone="positive">已通过</Badge>}
          {isCurrent && <Badge>当前阶段</Badge>}
        </span>
      </div>
      {isCurrent ? body : (
        <details className="mt-3 min-w-0" open={Boolean(myReview)}>
          <summary className="flex min-h-11 cursor-pointer items-center text-[13px] text-muted">
            {stage.passed ? "回看本阶段讲解与检查点" : "展开查看"}
          </summary>
          <div className="mt-2">{body}</div>
        </details>
      )}
    </section>
  );
}
