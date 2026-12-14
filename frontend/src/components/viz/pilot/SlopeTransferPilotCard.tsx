import { useMemo, useRef, useState, type KeyboardEvent } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, BookOpen, Check as CheckIcon, CheckCircle2, Compass, RotateCcw, Sliders } from "lucide-react";
import { ApiError, api } from "../../../api/client";
import type { SlopeTransferAttemptOut, SlopeTransferKind, SlopeTransferStartOut } from "../../../api/types";
import { Button } from "../../Button";
import { Card } from "../../Card";
import { VisualizationHost } from "../VisualizationHost";
import { MarkdownAnswer } from "../../MarkdownAnswer";
import { useExamMode } from "../../exam/ExamMode";
import type { VizHostInboundMessage, VizPhase } from "../runtime/protocol";
import { buildTrustedCalculusBoardHtml, parseTrustedCalculusBoardConfig } from "./calculusBoard";

type PilotStep = "idle" | "predict" | "manipulate" | "transfer" | "result";

const KIND_LABELS: Record<SlopeTransferKind, { title: string; subtitle: string }> = {
  slope_sign: { title: "切线斜率符号", subtitle: "先预测切线倾斜方向，再拖动观察，最后换条件独立验算" },
  slope_value: { title: "切线斜率数值", subtitle: "先估算导数值变化，再直接操纵画板，最后换条件独立验算" },
};

export function SlopeTransferPilotCard({ courseId }: { courseId: string }) {
  const { locked } = useExamMode();
  const [step, setStep] = useState<PilotStep>("idle");
  const [activeKind, setActiveKind] = useState<SlopeTransferKind | null>(null);
  const [session, setSession] = useState<SlopeTransferStartOut | null>(null);
  const [loading, setLoading] = useState(false);
  const [startError, setStartError] = useState("");

  // Step 1 & 2 纯本地 UI 状态：绝不作为服务端掌握度证据上传
  const [predictionChoice, setPredictionChoice] = useState("");
  const [hasManipulated, setHasManipulated] = useState(false);
  const [boardObservation, setBoardObservation] = useState("");

  // Step 3 服务端提交状态：仅此步向服务端证据链提交作答
  const [answer, setAnswer] = useState("");
  const [selfReportedGuess, setSelfReportedGuess] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState("");
  const [conflict, setConflict] = useState(false);
  const [result, setResult] = useState<SlopeTransferAttemptOut | null>(null);
  const optionRefs = useRef<(HTMLButtonElement | null)[]>([]);

  const trustedBoardSpec = useMemo(
    () => (session ? parseTrustedCalculusBoardConfig(session.board) : null),
    [session],
  );
  const trustedBoardHtml = useMemo(
    () => (trustedBoardSpec ? buildTrustedCalculusBoardHtml(trustedBoardSpec) : ""),
    [trustedBoardSpec],
  );

  async function launch(kind: SlopeTransferKind) {
    if (loading || locked) return;
    setLoading(true);
    setStartError("");
    setSubmitError("");
    setConflict(false);
    setActiveKind(kind);
    try {
      const data = await api.startSlopeTransfer(courseId, kind);
      setSession(data);
      setPredictionChoice("");
      setHasManipulated(false);
      setBoardObservation("");
      setAnswer("");
      setSelfReportedGuess(false);
      setResult(null);
      setStep("predict");
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) {
        setStartError("当前课程暂未开通微积分斜率迁移试点。");
      } else {
        setStartError(err instanceof Error ? err.message : "试点加载失败，请稍后重试。");
      }
    } finally {
      setLoading(false);
    }
  }

  function handleProtocolMessage(msg: VizHostInboundMessage) {
    // iframe 消息经过源与结构校验后仅更新本地提示状态，绝不写证据
    if (msg.type === "mindnook:canvas-interact") {
      setHasManipulated(true);
    } else if (msg.type === "mindnook:canvas-outcome") {
      setHasManipulated(true);
      setBoardObservation(msg.summary);
    }
  }

  function handleOptionKeyDown(
    event: KeyboardEvent<HTMLButtonElement>,
    options: { key: string; text: string }[],
    index: number,
    onPick: (key: string) => void,
  ) {
    if (!options.length) return;
    let next = -1;
    if (event.key === "ArrowDown" || event.key === "ArrowRight") next = (index + 1) % options.length;
    else if (event.key === "ArrowUp" || event.key === "ArrowLeft") next = (index - 1 + options.length) % options.length;
    else if (event.key === "Home") next = 0;
    else if (event.key === "End") next = options.length - 1;
    if (next < 0) return;
    event.preventDefault();
    onPick(options[next].key);
    optionRefs.current[next]?.focus();
  }

  async function submitTransfer() {
    if (!session || !answer.trim() || submitting || result) return;
    setSubmitting(true);
    setSubmitError("");
    setConflict(false);
    try {
      const res = await api.attemptSlopeTransfer(courseId, {
        transfer_token: session.transfer_token,
        answer: answer.trim(),
        used_hint: false,
        used_answer: false,
        self_reported_guess: selfReportedGuess,
      });
      setResult(res);
      setStep("result");
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        setConflict(true);
        setSubmitError(err.detail || "当前迁移题已作答，请重新开启一组新条件验算。");
      } else {
        setSubmitError("提交失败，请重试（同一题面重试会自动复用回执）。");
      }
    } finally {
      setSubmitting(false);
    }
  }

  const vizPhase: VizPhase = step === "transfer" ? "transfer" : step === "result" ? "review" : "manipulate";
  const predictionOptions = session?.prediction.options ?? [];
  const predictionPrompt = session?.prediction.prompt || session?.prediction.stem || "先根据函数与切点位置，预测切线斜率的变化方向或取值特征：";

  return (
    <section aria-label="微积分斜率迁移试点">
      <Card>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-base font-semibold text-text">微积分交互迁移训练（试点）</h2>
              {session && !session.evidence_eligible && (
                <span className="rounded-control border border-line bg-surface px-2 py-0.5 text-[12px] text-muted">
                  练习体验 · 不计掌握度证据
                </span>
              )}
            </div>
            <p className="mt-1 text-[13px] text-muted">
              按「先预测 → 拖动验证 → 换条件独立验算」三步完成迁移；仅第 3 步独立作答计入证据。
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant={activeKind === "slope_sign" && step !== "idle" ? "primary" : "secondary"}
              className="!min-h-9 !px-3 text-[13px]"
              busy={loading && activeKind === "slope_sign"}
              disabled={loading || locked}
              onClick={() => void launch("slope_sign")}
            >
              <Sliders size={14} aria-hidden="true" />
              {KIND_LABELS.slope_sign.title}
            </Button>
            <Button
              variant={activeKind === "slope_value" && step !== "idle" ? "primary" : "secondary"}
              className="!min-h-9 !px-3 text-[13px]"
              busy={loading && activeKind === "slope_value"}
              disabled={loading || locked}
              onClick={() => void launch("slope_value")}
            >
              <Compass size={14} aria-hidden="true" />
              {KIND_LABELS.slope_value.title}
            </Button>
          </div>
        </div>

        {locked && (
          <p role="status" className="mt-3 rounded-row border border-line bg-surface px-3 py-2 text-[13px] text-muted">
            测验进行中，交互迁移试点已暂停。
          </p>
        )}

        {startError && (
          <p role="alert" className="mt-3 text-[13px] text-negative">{startError}</p>
        )}

        {session && step !== "idle" && (
          <div className="mt-4 space-y-4 border-t border-line pt-4">
            <ol className="flex flex-wrap items-center gap-2 text-[12px] text-muted" aria-label="迁移训练步骤">
              {[
                { key: "predict", label: "1. 先预测" },
                { key: "manipulate", label: "2. 操纵验证" },
                { key: "transfer", label: "3. 换条件验算" },
              ].map((item) => {
                const active = step === item.key || (step === "result" && item.key === "transfer");
                return (
                  <li
                    key={item.key}
                    className={`rounded-control px-2.5 py-1 ${
                      active ? "bg-active font-medium text-text" : "bg-surface text-muted"
                    }`}
                  >
                    {item.label}
                  </li>
                );
              })}
            </ol>

            {step === "predict" && (
              <div className="space-y-3">
                <div className="text-sm text-text"><MarkdownAnswer content={predictionPrompt} /></div>
                {predictionOptions.length > 0 ? (
                  <div role="radiogroup" aria-label="先预测选项" className="space-y-1.5">
                    {predictionOptions.map((opt, idx) => {
                      const selected = predictionChoice === opt.key;
                      return (
                        <button
                          key={opt.key}
                          ref={(el) => { optionRefs.current[idx] = el; }}
                          type="button"
                          role="radio"
                          aria-checked={selected}
                          tabIndex={selected || (!predictionChoice && idx === 0) ? 0 : -1}
                          onClick={() => setPredictionChoice(opt.key)}
                          onKeyDown={(e) => handleOptionKeyDown(e, predictionOptions, idx, setPredictionChoice)}
                          className={`flex w-full items-start gap-2.5 rounded-control border px-3 py-2 text-left text-[13px] ${
                            selected ? "border-accent bg-active font-medium text-text" : "border-line bg-canvas text-text hover:bg-surface"
                          }`}
                        >
                          <span className={`mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-full border ${
                            selected ? "border-accent bg-accent text-accent-ink" : "border-control"
                          }`} aria-hidden="true">
                            {selected && <CheckIcon size={10} strokeWidth={2.75} />}
                          </span>
                          <span className="min-w-0 flex-1 break-words">{opt.key}. {opt.text}</span>
                        </button>
                      );
                    })}
                  </div>
                ) : (
                  <input
                    type="text"
                    aria-label="写下你的预测"
                    value={predictionChoice}
                    onChange={(e) => setPredictionChoice(e.target.value)}
                    placeholder="先写下你的直观预测（仅本地参考）…"
                    className="h-9 w-full rounded-control border border-control bg-ground px-3 text-sm"
                  />
                )}
                <Button disabled={!predictionChoice.trim()} onClick={() => setStep("manipulate")}>
                  锁定预测，进入画板操纵 <ArrowRight size={14} aria-hidden="true" />
                </Button>
              </div>
            )}

            {(step === "manipulate" || step === "transfer" || step === "result") && (
              <div className="space-y-3">
                {predictionChoice && (
                  <div className="rounded-row border border-line bg-surface/65 px-3 py-2 text-[13px] text-muted">
                    <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                      <span>你的初始预测：<strong className="font-medium text-text">{predictionChoice}</strong></span>
                      {boardObservation ? (
                        <span>· 画板实测：<strong className="font-medium text-text">{step === "transfer" ? "作答阶段已隐藏具体数值，请先独立验算" : boardObservation}</strong></span>
                      ) : (
                        <span>· 拖动画板切点后，这里会对照显示实测结果</span>
                      )}
                    </div>
                  </div>
                )}

                {trustedBoardSpec ? (
                  <VisualizationHost
                    mode="viz-html"
                    source={trustedBoardHtml}
                    phase={vizPhase}
                    onProtocolMessage={handleProtocolMessage}
                    hideWorkspaceSave
                  />
                ) : (
                  <div role="status" className="rounded-row border border-line bg-surface px-3.5 py-2.5 text-[13px] text-muted">
                    画板配置未通过白名单校验，已退回直接独立验算。
                  </div>
                )}

                {step === "manipulate" && (
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-[13px] text-muted">
                      {hasManipulated
                        ? "已观察到切线斜率随切点变化，现在可以进入换条件独立验算。"
                        : "试着拖动切点或点击快捷预设，观察切线斜率怎样变化。"}
                    </span>
                    <Button
                      variant={hasManipulated || !trustedBoardSpec ? "primary" : "secondary"}
                      onClick={() => setStep("transfer")}
                    >
                      进入换条件独立验算 <ArrowRight size={14} aria-hidden="true" />
                    </Button>
                  </div>
                )}
              </div>
            )}

            {(step === "transfer" || step === "result") && (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  void submitTransfer();
                }}
                className="space-y-3 rounded-row border border-line bg-surface/50 p-3.5"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-[13px] font-semibold text-text">换条件独立验算</span>
                  <span className="text-[12px] text-muted">仅此处提交送入服务端判分</span>
                </div>
                <div className="text-sm text-text"><MarkdownAnswer content={session.question.stem} /></div>

                {session.question.options.length > 0 ? (
                  <div role="radiogroup" aria-label="换条件验算选项" className="space-y-1.5">
                    {session.question.options.map((opt, idx) => {
                      const selected = answer === opt.key;
                      return (
                        <button
                          key={opt.key}
                          ref={(el) => { optionRefs.current[idx] = el; }}
                          type="button"
                          role="radio"
                          aria-checked={selected}
                          tabIndex={selected || (!answer && idx === 0) ? 0 : -1}
                          disabled={submitting || result !== null}
                          onClick={() => setAnswer(opt.key)}
                          onKeyDown={(e) => handleOptionKeyDown(e, session.question.options, idx, setAnswer)}
                          className={`flex w-full items-start gap-2.5 rounded-control border px-3 py-2 text-left text-[13px] disabled:opacity-60 ${
                            selected ? "border-accent bg-active font-medium text-text" : "border-line bg-ground text-text hover:bg-surface"
                          }`}
                        >
                          <span className={`mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded-full border ${
                            selected ? "border-accent bg-accent text-accent-ink" : "border-control"
                          }`} aria-hidden="true">
                            {selected && <CheckIcon size={10} strokeWidth={2.75} />}
                          </span>
                          <span className="min-w-0 flex-1 break-words">{opt.key}. {opt.text}</span>
                        </button>
                      );
                    })}
                  </div>
                ) : (
                  <input
                    type="text"
                    aria-label="输入换条件验算答案"
                    disabled={submitting || result !== null}
                    value={answer}
                    onChange={(e) => setAnswer(e.target.value)}
                    placeholder="输入你的验算结果…"
                    className="h-9 w-full rounded-control border border-control bg-ground px-3 text-sm"
                  />
                )}

                {result === null && (
                  <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                    <Button type="submit" busy={submitting} disabled={!answer.trim()}>
                      提交独立验算
                    </Button>
                    <label className="inline-flex min-h-8 cursor-pointer items-center gap-1.5 text-[13px] text-muted hover:text-text">
                      <input
                        type="checkbox"
                        checked={selfReportedGuess}
                        disabled={submitting}
                        onChange={(e) => setSelfReportedGuess(e.target.checked)}
                        className="h-4 w-4 accent-accent"
                      />
                      <span>我有点靠猜的</span>
                    </label>
                  </div>
                )}

                {submitError && (
                  <div role="alert" className="flex flex-wrap items-center gap-2 text-sm text-negative">
                    <span>{submitError}</span>
                    {conflict && activeKind ? (
                      <button type="button" className="font-medium underline" onClick={() => void launch(activeKind)}>
                        重新开始新题
                      </button>
                    ) : (
                      <button type="button" className="font-medium underline" onClick={() => void submitTransfer()}>
                        重试提交
                      </button>
                    )}
                  </div>
                )}

                {result && (
                  <div role="status" className="mn-reveal space-y-2 rounded-row border border-line bg-ground px-3.5 py-2.5 text-sm">
                    <div className="flex items-start gap-2">
                      <CheckCircle2 size={17} className={`mt-0.5 shrink-0 ${result.correct ? "text-positive" : "text-warning"}`} aria-hidden="true" />
                      <div className="min-w-0">
                        <p className={`font-medium ${result.correct ? "text-positive" : "text-warning"}`}>
                          {result.correct ? "验算通过" : "暂未通过，可再拖动画板对照条件"}
                        </p>
                        <p className="mt-0.5 text-[13px] text-muted">
                          {result.evidence_recorded
                            ? "已将本次独立作答写入掌握度证据。"
                            : selfReportedGuess
                              ? "已标记靠猜，未计入独立掌握度。"
                              : !session.evidence_eligible
                                ? "当前处于试点练习模式，未写入正式证据。"
                                : "本次作答已记录。"}
                        </p>
                      </div>
                    </div>
                    {result.feedback && <p className="text-[13px] text-text">{result.feedback}</p>}
                    <div className="flex flex-wrap items-center gap-2">
                      {activeKind && (
                        <Button variant="secondary" className="!h-8 !min-h-8 !px-3 text-[13px]" onClick={() => void launch(activeKind)}>
                          <RotateCcw size={13} aria-hidden="true" />再练一组条件
                        </Button>
                      )}
                      {result.source_document_id && (
                        <Link
                          to={`/library/document/${encodeURIComponent(result.source_document_id)}`}
                          className="mn-press inline-flex min-h-8 items-center gap-1.5 text-[13px] font-medium text-accent hover:underline"
                        >
                          <BookOpen size={13} aria-hidden="true" />
                          <span>查看对应资料原文{result.source_locator ? `（${result.source_locator}）` : ""}</span>
                        </Link>
                      )}
                    </div>
                  </div>
                )}
              </form>
            )}
          </div>
        )}
      </Card>
    </section>
  );
}
