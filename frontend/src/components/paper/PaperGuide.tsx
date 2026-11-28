// F1 论文四阶段导读（docs/tasks/F1_paper_four_stage_guide.md）
// 入口 + 面板：阶段进度条、讲解段落（text|math）、生活类比、原文引用、
// 检查点（防剧透：未作答/未解锁不显示答案；判分响应不含答案，需点「查看解析」显式揭示）。
// 后端开关关闭时（404 detail 非“尚未生成”）入口整体隐藏，旧页面行为不变。
import { useEffect, useRef, useState } from "react";
import { BookOpen, CheckCircle2, RefreshCw } from "lucide-react";
import type { GuideAnswerResult, GuideRevealResult, PaperGuide } from "../../api/types";
import { ApiError, api } from "../../api/client";
import { Badge } from "../Badge";
import { Button } from "../Button";
import { Card } from "../Card";
import { StageSection, StageStepper } from "./PaperGuideStages";

type ProbeState = "probing" | "available" | "off" | "error";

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
