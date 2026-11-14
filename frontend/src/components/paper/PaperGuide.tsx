// F1 论文四阶段导读（docs/tasks/F1_paper_four_stage_guide.md）
// 入口 + 面板：阶段进度条、讲解段落（text|math）、生活类比、原文引用、
// 检查点（防剧透：未作答/未解锁不显示答案；判分响应不含答案，需点「查看解析」显式揭示）。
// 后端开关关闭时（404 detail 非“尚未生成”）入口整体隐藏，旧页面行为不变。
import { useEffect, useRef, useState } from "react";
import type { MutableRefObject } from "react";
import {
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  Eye,
  Lock,
  RefreshCw,
  RotateCcw,
  XCircle,
} from "lucide-react";
import type { GuideAnswerResult, GuideRevealResult, GuideStage, PaperGuide } from "../../api/types";
import { ApiError, api } from "../../api/client";
import { Badge } from "../Badge";
import { Button } from "../Button";
import { Card } from "../Card";
import { MarkdownAnswer } from "../MarkdownAnswer";
import { ProgressBar } from "../ProgressBar";
import { Spinner } from "../Spinner";

type ProbeState = "probing" | "available" | "off" | "error";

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

function StageStepper({ stages }: { stages: GuideStage[] }) {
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

export function PaperGuide({
  analysisId,
  onAvailableChange,
}: {
  analysisId: string;
  onAvailableChange?: (available: boolean) => void;
}) {
  const [probe, setProbe] = useState<ProbeState>("probing");
  const [probeRetry, setProbeRetry] = useState(0);
  const [guide, setGuide] = useState<PaperGuide | null>(null);
  const [open, setOpen] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState("");
  const [review, setReview] = useState<GuideAnswerResult | null>(null);
  const [reveals, setReveals] = useState<Record<number, GuideRevealResult>>({});
  const [revealing, setRevealing] = useState(false);
  const [revealError, setRevealError] = useState("");
  const [redoing, setRedoing] = useState(false);
  const [drafts, setDrafts] = useState<Record<number, string>>({});
  const [rereadStage, setRereadStage] = useState<number | null>(null);
  const stageRefs = useRef<Record<number, HTMLElement | null>>({});
  const explainRefs = useRef<Record<number, HTMLElement | null>>({});
  const prevCurrent = useRef<number | null>(null);
  const rereadTimer = useRef<number | null>(null);

  // 探测：404 且 detail 非“尚未生成”视为开关关闭/资源不存在 → 入口隐藏。
  useEffect(() => {
    let active = true;
    setProbe("probing");
    setError("");
    void api.paperGuide(analysisId)
      .then(data => {
        if (!active) return;
        setGuide(data);
        setProbe("available");
      })
      .catch((err: unknown) => {
        if (!active) return;
        if (err instanceof ApiError && err.status === 404) {
          setProbe(err.detail.includes("尚未生成") ? "available" : "off");
        } else {
          setError(err instanceof Error ? err.message : "四阶段导读暂不可用，请稍后重试。");
          setProbe("error");
        }
      });
    return () => { active = false; };
  }, [analysisId, probeRetry]);

  useEffect(() => {
    onAvailableChange?.(probe === "available" || probe === "error");
  }, [probe, onAvailableChange]);

  // 答对推进后滚动到新解锁的当前阶段。
  useEffect(() => {
    if (!guide || !open) return;
    const previous = prevCurrent.current;
    prevCurrent.current = guide.current_stage;
    if (previous !== null && guide.current_stage !== previous) {
      const timer = window.setTimeout(() => {
        stageRefs.current[guide.current_stage]?.scrollIntoView({ behavior: "smooth", block: "start" });
      }, 80);
      return () => window.clearTimeout(timer);
    }
  }, [guide, open]);

  useEffect(() => () => { if (rereadTimer.current) window.clearTimeout(rereadTimer.current); }, []);

  async function generate() {
    if (!analysisId || generating) return;
    setGenerating(true);
    setError("");
    try {
      const data = await api.createPaperGuide(analysisId);
      setGuide(data);
      setProbe("available");
      setOpen(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "导读生成失败，请重试。");
    } finally {
      setGenerating(false);
    }
  }

  async function submitAnswer(stage: number) {
    const answer = (drafts[stage] ?? "").trim();
    if (!answer || submitting) return;
    setSubmitting(true);
    setSubmitError("");
    try {
      const result = await api.answerGuideCheckpoint(analysisId, stage, answer);
      setReview(result);
      setRedoing(false);
      setDrafts(previous => ({ ...previous, [stage]: "" }));
      const refreshed = await api.paperGuide(analysisId);
      setGuide(refreshed);
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : "检查点提交失败，请重试。");
    } finally {
      setSubmitting(false);
    }
  }

  async function revealAnswer(stage: number) {
    if (revealing) return;
    setRevealing(true);
    setRevealError("");
    try {
      const result = await api.paperGuideReveal(analysisId, stage);
      setReveals(previous => ({ ...previous, [stage]: result }));
      // 重新拉取导读：后端已按 revealed 状态投影 answer/explanation，刷新后仍保持。
      const refreshed = await api.paperGuide(analysisId);
      setGuide(refreshed);
    } catch (err) {
      setRevealError(err instanceof Error ? err.message : "查看解析失败，请重试。");
    } finally {
      setRevealing(false);
    }
  }

  function reread(stage: number) {
    explainRefs.current[stage]?.scrollIntoView({ behavior: "smooth", block: "start" });
    setRereadStage(stage);
    if (rereadTimer.current) window.clearTimeout(rereadTimer.current);
    rereadTimer.current = window.setTimeout(() => setRereadStage(null), 1800);
  }

  function goNextStage() {
    const next = guide?.current_stage ?? 0;
    stageRefs.current[next]?.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  if (probe === "probing" || probe === "off" || !analysisId) return null;
  if (probe === "error") {
    return (
      <section id="guide" aria-label="四阶段导读">
        <Card className="space-y-3">
          <h2 className="flex items-center gap-2 text-lg font-semibold">
            <BookOpen size={18} aria-hidden="true" className="text-accent" />
            四阶段导读
          </h2>
          <p className="text-sm text-muted">{error}</p>
          <Button variant="secondary" onClick={() => setProbeRetry(n => n + 1)}>
            <RefreshCw size={15} aria-hidden="true" />
            重试
          </Button>
        </Card>
      </section>
    );
  }

  const currentStage = guide ? guide.stages.find(stage => stage.stage === guide.current_stage) : null;
  const anyPassed = guide ? guide.stages.some(stage => stage.passed) : false;

  return (
    <section id="guide" className="scroll-mt-8" aria-labelledby="guide-title">
      <Card className="min-w-0 space-y-4">
        <div className="flex flex-wrap items-center gap-2">
          <BookOpen size={18} aria-hidden="true" className="text-accent" />
          <h2 id="guide-title" className="text-lg font-semibold">四阶段导读</h2>
          {guide?.degraded && <Badge tone="warning">纯文本导读</Badge>}
          {guide?.completed && <Badge tone="positive">已完成</Badge>}
        </div>

        {!guide ? (
          <div className="space-y-3">
            <p className="text-sm text-muted">
              像老师带读一样，按“问题 → 方法 → 证据 → 结论”四阶段逐步读懂这篇论文，
              每阶段讲解后回答一个检查点，答对才能进入下一阶段。
            </p>
            <Button busy={generating} disabled={generating} onClick={() => void generate()}>
              {generating ? "正在生成导读，可能需要约一分钟…" : "生成四阶段导读"}
            </Button>
            {error && <p role="alert" className="text-sm text-negative">{error}</p>}
          </div>
        ) : (
          <div className="min-w-0 space-y-4">
            {guide.degraded && (
              <p role="status" className="min-w-0 rounded-row bg-surface px-3 py-2.5 text-[13px] leading-6 text-muted">
                模型暂不可用，导读已降级为纯文本：内容直接取自论文分析字段，检查点同样可作答判分。
              </p>
            )}
            {guide.completed && (
              <p role="status" className="flex items-center gap-2 rounded-row bg-surface px-3 py-2.5 text-sm text-positive">
                <CheckCircle2 size={16} aria-hidden="true" className="shrink-0" />
                四阶段全部通过，导读完成。可以随时回看任意阶段的讲解。
              </p>
            )}
            <StageStepper stages={guide.stages} />
            <Button
              variant={open ? "secondary" : "primary"}
              onClick={() => setOpen(value => !value)}
            >
              {open
                ? "收起导读"
                : guide.current_stage === 1 && !anyPassed
                  ? "开始四阶段导读"
                  : `继续四阶段导读（第 ${guide.current_stage} 阶段）`}
            </Button>

            {open && (
              <div className="min-w-0 space-y-6">
                {guide.stages.filter(stage => !stage.locked).map(stage => (
                  <StageSection
                    key={stage.stage}
                    stage={stage}
                    isCurrent={stage.stage === guide.current_stage}
                    drafts={drafts}
                    setDrafts={setDrafts}
                    submitting={submitting}
                    submitError={submitError}
                    review={review}
                    reveals={reveals}
                    revealing={revealing}
                    revealError={revealError}
                    redoing={redoing}
                    rereadStage={rereadStage}
                    stageRefs={stageRefs}
                    explainRefs={explainRefs}
                    onSubmit={answer => void submitAnswer(answer)}
                    onReveal={stage => void revealAnswer(stage)}
                    onRedo={() => { setReview(null); setRedoing(true); setSubmitError(""); setRevealError(""); }}
                    onReread={() => reread(stage.stage)}
                    onNext={goNextStage}
                  />
                ))}
              </div>
            )}
          </div>
        )}
      </Card>
    </section>
  );
}

function StageSection({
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
