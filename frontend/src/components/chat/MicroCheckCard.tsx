import { useEffect, useRef, useState } from "react";
import { ArrowRight, Check, Lightbulb, Send, SkipForward, X } from "lucide-react";
import { api } from "../../api/client";
import type {
  MicroCheckOutcome,
  WisdomDiagnosisSummary,
  WisdomMicroCheckPublic,
  WisdomMicroCheckSkipResponse,
  WisdomMicroCheckSubmitResponse,
} from "../../api/types";
import { Button } from "../Button";
import { MarkdownAnswer } from "../MarkdownAnswer";
import { useToast } from "../Toast";
import { getSubskillStatusMeta } from "../wisdom/wisdomLabels";
import { DiagnosisProgressRail } from "./DiagnosisProgressRail";

interface MicroCheckCardProps {
  check: WisdomMicroCheckPublic;
  diagnosis?: WisdomDiagnosisSummary | null;
  exitingDiagnosis?: boolean;
  onExitDiagnosis?: () => void;
  onResult?: (result: WisdomMicroCheckSubmitResponse) => void;
  onSkipped?: (result: WisdomMicroCheckSkipResponse) => void;
  onContinueExplain?: () => void;
  onDismiss?: () => void;
  compact?: boolean;
}

const OUTCOME_META: Record<MicroCheckOutcome, { label: string; className: string }> = {
  pass: { label: "已通过", className: "badge-positive" },
  signature_error: { label: "命中常见失误", className: "badge-warning" },
  other_wrong: { label: "再试一次", className: "badge-negative" },
  abstain: { label: "暂不计分", className: "border border-line/70 bg-surface text-muted" },
};

function makeIdempotencyKey(checkId: string): string {
  return `mc-${checkId}-${Date.now().toString(36)}`;
}

/** 极简单步诊断微检验卡片：MCQ 按 key 展示与提交，支持靠猜自报与后续讲解闭环，永不假定或渲染答案。 */
export function MicroCheckCard({
  check,
  diagnosis,
  exitingDiagnosis = false,
  onExitDiagnosis,
  onResult,
  onSkipped,
  onContinueExplain,
  onDismiss,
  compact = false,
}: MicroCheckCardProps) {
  const toast = useToast();
  const [answer, setAnswer] = useState("");
  const [selfReportedGuess, setSelfReportedGuess] = useState(false);
  const [hint, setHint] = useState<string | null>(null);
  const [hintLevel, setHintLevel] = useState(0);
  const [result, setResult] = useState<WisdomMicroCheckSubmitResponse | null>(null);
  const [skipResult, setSkipResult] = useState<WisdomMicroCheckSkipResponse | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [hintLoading, setHintLoading] = useState(false);
  const [skipLoading, setSkipLoading] = useState(false);
  const idemKeyRef = useRef(makeIdempotencyKey(check.check_id));

  useEffect(() => {
    setAnswer("");
    setSelfReportedGuess(false);
    setHint(null);
    setHintLevel(0);
    setResult(null);
    setSkipResult(check.status === "skipped" ? { check_id: check.check_id, status: "skipped", next_action: "DIRECT_EXPLAIN" } : null);
    idemKeyRef.current = makeIdempotencyKey(check.check_id);
  }, [check.check_id, check.status]);

  const isMcq = check.kind === "mcq_frozen" && check.options.length > 0;
  const skipped = skipResult !== null;
  const locked = submitting || hintLoading || skipLoading || skipped || result !== null;

  async function handleSubmit() {
    const trimmed = answer.trim();
    if (!trimmed || locked) return;
    setSubmitting(true);
    try {
      const res = await api.submitMicroCheck(check.check_id, {
        raw_answer: trimmed,
        idempotency_key: idemKeyRef.current,
        used_hint: Boolean(hint),
        self_reported_guess: selfReportedGuess,
      });
      setResult(res);
      onResult?.(res);
    } catch (error) {
      toast(error);
    } finally {
      setSubmitting(false);
    }
  }

  async function handleHint() {
    if (locked || hintLevel >= 2) return;
    if (hintLevel === 1) {
      setHintLevel(2);
      return;
    }
    setHintLoading(true);
    try {
      const res = await api.hintMicroCheck(check.check_id);
      setHint(res.hint);
      setHintLevel(1);
    } catch (error) {
      toast(error);
    } finally {
      setHintLoading(false);
    }
  }

  async function handleSkip() {
    if (locked) return;
    setSkipLoading(true);
    try {
      const res = await api.skipMicroCheck(check.check_id);
      setSkipResult(res);
      onSkipped?.(res);
    } catch (error) {
      toast(error);
    } finally {
      setSkipLoading(false);
    }
  }

  const outcomeInfo = result ? (OUTCOME_META[result.outcome] ?? OUTCOME_META.abstain) : null;
  const subskillMeta = result?.subskill_status ? getSubskillStatusMeta(result.subskill_status) : null;
  const showContinue = Boolean(onContinueExplain && (skipped || result !== null));

  return (
    <section
      aria-label="单步诊断微检验"
      className={`rounded-panel border border-line bg-surface/60 transition-all duration-200 ease-[cubic-bezier(0.32,0.72,0,1)] ${compact ? "p-3.5" : "p-4"}`}
    >
      {diagnosis && (
        <DiagnosisProgressRail
          diagnosis={diagnosis}
          exiting={exitingDiagnosis}
          onExitDiagnosis={onExitDiagnosis}
          onDirectExplain={onContinueExplain}
          embedded
        />
      )}
      <div className="mb-2.5 flex items-center justify-between gap-2">
        <div className="flex items-center gap-2 text-xs font-medium text-muted">
          <span className="h-1.5 w-1.5 rounded-full bg-accent" aria-hidden="true" />
          <span>单步诊断微检验</span>
        </div>
        {onDismiss && (
          <button
            type="button"
            aria-label="收起微检验"
            onClick={onDismiss}
            className="flex h-6 w-6 items-center justify-center rounded-control text-muted transition-colors duration-200 hover:bg-ground hover:text-text"
          >
            <X size={13} />
          </button>
        )}
      </div>

      <div className="text-sm leading-relaxed text-text">
        <MarkdownAnswer content={check.public_prompt} />
      </div>

      {hint && (
        <div className="mn-reveal mt-3 space-y-1.5 rounded-row border border-line/70 bg-ground px-3 py-2 text-xs leading-relaxed text-muted">
          <div>
            <span className="mr-1.5 font-medium text-text">提示 1（方向锚点）：</span>
            <span>{hint}</span>
          </div>
          {hintLevel >= 2 && (
            <div className="border-t border-line/50 pt-1.5">
              <span className="mr-1.5 font-medium text-text">提示 2（半成品骨架）：</span>
              <span>先列出已知条件与待求目标的关系式，代入关键边界点（如 x=0 或导数符号变化点）再作判断。</span>
            </div>
          )}
        </div>
      )}

      {!result && !skipped && (
        <div className="mt-3 space-y-2.5">
          {isMcq ? (
            <div role="radiogroup" aria-label="微检验选项" className="space-y-1.5">
              {check.options.map((opt) => {
                const selected = answer === opt.key;
                return (
                  <button
                    key={opt.key}
                    type="button"
                    role="radio"
                    aria-checked={selected}
                    disabled={submitting || skipLoading}
                    onClick={() => setAnswer(opt.key)}
                    className={`mn-press flex w-full items-start gap-2.5 rounded-row border px-3 py-2 text-left text-sm transition-colors duration-200 ease-[cubic-bezier(0.32,0.72,0,1)] ${
                      selected
                        ? "border-accent bg-ground font-medium text-text"
                        : "border-line/70 bg-ground/70 text-text hover:border-control hover:bg-ground"
                    }`}
                  >
                    <span
                      className={`mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-full border transition-colors ${selected ? "border-accent bg-accent text-accent-ink" : "border-control bg-transparent"}`}
                      aria-hidden="true"
                    >
                      {selected && <Check size={10} strokeWidth={2.75} className="mn-check-pop" />}
                    </span>
                    <span className="min-w-0 flex-1 break-words">{`${opt.key}. ${opt.text}`}</span>
                  </button>
                );
              })}
            </div>
          ) : (
            <input
              type="text"
              aria-label="填写检验作答"
              value={answer}
              disabled={submitting || skipLoading}
              onChange={(event) => setAnswer(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter" && !event.nativeEvent.isComposing) {
                  event.preventDefault();
                  void handleSubmit();
                }
              }}
              placeholder="输入你的单步结论或表达式…"
              className="h-9 w-full rounded-control border border-control bg-ground px-3 text-sm text-text"
            />
          )}

          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <Button variant="primary" className="!h-8 !min-h-8 !px-3 text-xs" busy={submitting} disabled={!answer.trim() || skipLoading} onClick={() => void handleSubmit()}>
                <Send size={12} aria-hidden="true" />
                提交检验
              </Button>
              <Button variant="secondary" className="!h-8 !min-h-8 !px-3 text-xs" busy={hintLoading} disabled={hintLevel >= 2 || submitting || skipLoading} onClick={() => void handleHint()}>
                <Lightbulb size={12} aria-hidden="true" />
                {hintLevel === 0 ? "提示（1/3）" : hintLevel === 1 ? "再给骨架（2/3）" : "已到第 2 级"}
              </Button>
              {hintLevel >= 2 && onContinueExplain ? (
                <Button variant="ghost" className="!h-8 !min-h-8 !px-2.5 text-xs text-accent" busy={skipLoading} disabled={submitting} onClick={() => void handleSkip().then(() => onContinueExplain())}>
                  <SkipForward size={12} aria-hidden="true" />
                  先看解法再测一题
                </Button>
              ) : (
                <Button variant="ghost" className="!h-8 !min-h-8 !px-2.5 text-xs" busy={skipLoading} disabled={submitting} onClick={() => void handleSkip()}>
                  <SkipForward size={12} aria-hidden="true" />
                  跳过直讲
                </Button>
              )}
            </div>
            <label className="inline-flex cursor-pointer items-center gap-1.5 text-xs text-muted hover:text-text">
              <input type="checkbox" checked={selfReportedGuess} disabled={submitting || skipLoading} onChange={(e) => setSelfReportedGuess(e.target.checked)} className="accent-accent" />
              <span>我有点靠猜的</span>
            </label>
          </div>
        </div>
      )}

      {skipped && !result && (
        <div className="mn-reveal mt-3 flex flex-wrap items-center justify-between gap-2 rounded-row border border-line/60 bg-ground px-3 py-2 text-xs text-muted">
          <span>已跳过本步微检验，可直接继续看讲解。</span>
          {showContinue && (
            <button type="button" onClick={onContinueExplain} className="inline-flex items-center gap-1 font-medium text-accent hover:underline">
              继续讲解这一步 <ArrowRight size={12} aria-hidden="true" />
            </button>
          )}
        </div>
      )}

      {result && outcomeInfo && (
        <div className="mn-reveal mt-3 space-y-2 rounded-row border border-line/70 bg-ground px-3.5 py-2.5">
          <div className="flex flex-wrap items-center gap-2">
            <span className={`inline-flex items-center rounded-control px-2 py-0.5 text-xs font-medium ${outcomeInfo.className}`}>
              {outcomeInfo.label}
            </span>
            {result.matched_signature && <span className="text-xs text-muted">失误模式：{result.matched_signature}</span>}
            {subskillMeta && (
              <span className={`ml-auto inline-flex items-center gap-1 rounded-control px-2 py-0.5 text-[11px] ${subskillMeta.badgeClass}`}>
                <span className={`h-1.5 w-1.5 rounded-full ${subskillMeta.dotClass}`} aria-hidden="true" />
                子技能：{subskillMeta.label}
              </span>
            )}
          </div>
          {result.feedback && <div className="text-xs leading-relaxed text-text"><MarkdownAnswer content={result.feedback} /></div>}
          {showContinue && (
            <div className="pt-1">
              <button type="button" onClick={onContinueExplain} className="inline-flex items-center gap-1 text-xs font-medium text-accent hover:underline">
                继续讲解这一步 <ArrowRight size={12} aria-hidden="true" />
              </button>
            </div>
          )}
        </div>
      )}
    </section>
  );
}
