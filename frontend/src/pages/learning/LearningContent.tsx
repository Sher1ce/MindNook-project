// Domain: 教 (learning).
import { ArrowRight, BookOpen, CheckCircle2, CircleHelp, Sparkles } from "lucide-react";
import { Badge } from "../../components/Badge";
import { Button } from "../../components/Button";
import { Card } from "../../components/Card";
import { LearningQuestionCard } from "../../components/learning/LearningQuestionCard";
import { LearningDepthControl } from "../../components/learning/LearningDepthControl";
import { LearningLecture, LearningStyleControl, checkpointContentKey, isCheckpointAnswering } from "../../components/learning/LearningLecture";
import { VisualizationHost } from "../../components/visualization/VisualizationHost";
import { Skeleton } from "../../components/Skeleton";
import type { LearningSessionState } from "./helpers";
import type { LearningSessionController } from "./useLearningSession";

type LearningContentProps = Pick<LearningSessionController,
  | "activeIndex"
  | "activeBlock"
  | "teachSource"
  | "depth"
  | "style"
  | "changeDepth"
  | "changeStyle"
  | "submittingQuestion"
  | "summarizingBlock"
  | "teach"
  | "teachLoading"
  | "teachUnavailable"
  | "teachError"
  | "setTeachNonce"
  | "nextBlock"
  | "goNext"
  | "lectureMarkdown"
  | "activeBlockId"
  | "teachNonce"
  | "checkpointStates"
  | "updateCheckpoint"
  | "lectureEnd"
  | "questions"
  | "currentAnswerCount"
  | "results"
  | "questionErrors"
  | "submitAnswer"
  | "retryQuestion"
  | "askWithContext"
  | "wrongAttempts"
  | "setTeach"
  | "setTeachLoading"
  | "scrollToTop"
  | "effectiveDepth"
  | "blockComplete"
  | "allCompleted"
  | "setConfirmDepth"
  | "alternateDepth"
  | "summarizeBlock"
  | "unansweredCurrent"
  | "finish"
> & { session: LearningSessionState; sourceNotice: string };

export function LearningContent({
  session, sourceNotice,
  activeIndex, activeBlock, teachSource, depth, style,
  changeDepth, changeStyle, submittingQuestion, summarizingBlock, teach,
  teachLoading, teachUnavailable, teachError, setTeachNonce, nextBlock,
  goNext, lectureMarkdown, activeBlockId, teachNonce, checkpointStates,
  updateCheckpoint, lectureEnd, questions, currentAnswerCount, results,
  questionErrors, submitAnswer, retryQuestion, askWithContext, wrongAttempts,
  setTeach, setTeachLoading, scrollToTop, effectiveDepth, blockComplete,
  allCompleted, setConfirmDepth, alternateDepth, summarizeBlock, unansweredCurrent,
  finish,
}: LearningContentProps) {
  // 方案 Z：当前块任一检查点处于作答中时，文末附件只保留标题与收起提示。
  const checkpointAnswering = (teach?.checkpoints ?? []).some(
    (checkpoint) => isCheckpointAnswering(checkpointStates[activeBlockId]?.[checkpointContentKey(checkpoint)]),
  );
  return (
    <>
      <Card className="!p-0 overflow-hidden">
        <div className="border-b border-line px-5 py-4">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div className="min-w-0">
              <p className="text-[12px] text-muted">讲义 · 第 {activeIndex + 1} 块</p>
              <h2 className="mt-1 max-w-[36ch] break-words text-xl font-normal text-text">
                {activeBlock?.title || "本块讲义"}
              </h2>
            </div>
            {teachSource !== "api" && <Badge tone="warning">兼容讲义</Badge>}
          </div>
          <LearningDepthControl value={depth} onChange={changeDepth} />
          <LearningStyleControl value={style} onChange={changeStyle}
            disabled={session.compatibility || teachSource !== "api" || !!submittingQuestion || summarizingBlock} />
          {depth === "auto" && teach?.depth && ["concise", "standard", "deep"].includes(teach.depth) && !teachLoading && (
            <p className="mt-2 text-sm text-muted">本次自动选择：{teach.depth === "concise" ? "速览" : teach.depth === "deep" ? "深入" : "标准"}</p>
          )}
        </div>
        <div className="px-5 py-5 sm:px-6" aria-busy={teachLoading}>
          {teachLoading && <div role="status"><p className="mb-3 text-sm text-muted">正在准备讲解…</p><Skeleton rows={3} rowClassName="h-24" label="正在加载讲义" /></div>}

          {!teachLoading && teachUnavailable && (
            <div className="py-8 text-center">
              <CircleHelp size={26} aria-hidden="true" className="mx-auto text-muted" />
              <p className="mt-3 text-sm font-medium text-text">讲义正在准备中</p>
              <p className="mx-auto mt-1 max-w-[42ch] break-words text-[13px] leading-6 text-muted">
                {teachError}
              </p>
              <div className="mt-4 flex flex-wrap justify-center gap-2">
                <Button
                  className="min-h-11"
                  variant="secondary"
                  onClick={() => setTeachNonce((value) => value + 1)}
                >
                  重新加载
                </Button>
                {nextBlock && (
                  <Button className="min-h-11" onClick={goNext}>
                    先看下一块
                    <ArrowRight size={15} aria-hidden="true" />
                  </Button>
                )}
              </div>
            </div>
          )}

          {!teachLoading && !teachUnavailable && teachError && (
            <div role="alert" className="py-8 text-center">
              <p className="text-sm font-medium text-text">讲义加载失败</p>
              <p className="mx-auto mt-1 max-w-[42ch] break-words text-[13px] leading-6 text-muted">
                {teachError}
              </p>
              <Button
                className="mt-4 min-h-11"
                variant="secondary"
                onClick={() => setTeachNonce((value) => value + 1)}
              >
                重试
              </Button>
            </div>
          )}

          {!teachLoading && !teachUnavailable && !teachError && teach && (
            <>
              {sourceNotice && (
                <p className="mb-4 rounded-row bg-surface px-3 py-2.5 text-[12px] leading-5 text-muted">
                  {sourceNotice}
                </p>
              )}
              {lectureMarkdown.trim() ? (
                <article aria-label="讲义内容" className="min-w-0">
                  <LearningLecture
                    key={`${activeBlockId}:${depth}:${style}:${teachNonce}`}
                    content={teach.checkpoints?.length ? teach.lecture_md : lectureMarkdown}
                    hideLeadingHeading={lectureMarkdown !== teach.lecture_md.replace(/\r\n/g, "\n").trimStart()}
                    checkpoints={teach.checkpoints ?? []}
                    blockId={activeBlockId}
                    checkpointStates={checkpointStates[activeBlockId]}
                    onCheckpointChange={updateCheckpoint}
                    afterLecture={<>
                      <div ref={lectureEnd} className="h-1" aria-hidden="true" />
                      <VisualizationHost blockId={activeBlockId} extension={teach} answerLocked={checkpointAnswering} />
                    </>}
                  />
                </article>
              ) : (
                <div className="rounded-row bg-surface px-4 py-8 text-center">
                  <BookOpen size={22} aria-hidden="true" className="mx-auto text-muted" />
                  <p className="mt-2 text-sm font-medium text-text">这一块暂时没有讲义正文</p>
                  <p className="mt-1 text-[13px] text-muted">可以先去下一块，或者稍后再回来。</p>
                </div>
              )}
            </>
          )}
        </div>
      </Card>

      {!teachLoading && !teachUnavailable && !teachError && teach && (
        <section aria-labelledby="learning-questions-title" className="min-w-0">
          <div className="mb-3 flex flex-wrap items-end justify-between gap-2">
            <div className="min-w-0">
              <h2 id="learning-questions-title" className="text-lg font-normal text-text">
                配套练习
              </h2>
              <p className="mt-0.5 text-[13px] text-muted">
                {questions.length
                  ? `共 ${questions.length} 题 · 已提交 ${currentAnswerCount} 题`
                  : "本块暂无配套题"}
              </p>
            </div>
            {!!questions.length && (
              <span className="num text-[12px] text-muted">
                {currentAnswerCount} / {questions.length}
              </span>
            )}
          </div>
          {questions.length ? (
            <div className="space-y-3">
              {questions.map((question, index) => {
                const resultKey = `${activeBlockId}:${question.id}`;
                return (
                  <LearningQuestionCard
                    key={resultKey}
                    question={question}
                    index={index}
                    result={results[resultKey] ?? null}
                    submitting={submittingQuestion === resultKey}
                    error={questionErrors[resultKey] ?? ""}
                    onSubmit={(answer, usedHint, durationMs) => submitAnswer(
                      question,
                      answer,
                      usedHint,
                      durationMs,
                    )}
                    onRetry={() => retryQuestion(question)}
                    onAsk={() => askWithContext(
                      `请助教讲解 · ${session.subject.name} · 第 ${activeIndex + 1} 块`,
                      `请先不要直接给答案，用提问引导我理解这道题：\n\n${question.stem}\n\n先告诉我它在考什么，再给我一个最小提示。`,
                    )}
                  />
                );
              })}
            </div>
          ) : (
            <div className="rounded-panel border border-dashed border-line bg-surface px-5 py-8 text-center">
              <Sparkles size={22} aria-hidden="true" className="mx-auto text-muted" />
              <p className="mt-2 text-sm font-medium text-text">
                {session.compatibility ? "配套练习还在准备中" : "这一块没有配套题"}
              </p>
              <p className="mx-auto mt-1 max-w-[42ch] text-[13px] leading-6 text-muted">
                {session.compatibility
                  ? "当前是兼容讲义模式。讲解接口接通后，这里会自动出现讲完即练的题目。"
                  : "可以先读讲义、向助教提问，或进入下一块继续学习。"}
              </p>
              <Button
                className="mt-4 min-h-11"
                variant="secondary"
                onClick={() => askWithContext(
                  `请助教补充练习 · ${session.subject.name}`,
                  "请结合本块讲义，给我出一道更简单的确认题，先不要给答案；我回答后请只给错因和提示。",
                )}
              >
                <Sparkles size={15} aria-hidden="true" />
                请助教出题
              </Button>
            </div>
          )}
        </section>
      )}

      {wrongAttempts >= 2 && !teachLoading && (
        <div role="status" className="flex flex-col gap-3 rounded-panel bg-surface p-4 sm:flex-row sm:items-center sm:justify-between">
          <p className="text-sm text-text">建议换 deep 档再听一遍</p>
          <Button
            variant="secondary"
            className="min-h-11 shrink-0"
            disabled={!!submittingQuestion || summarizingBlock}
            onClick={() => {
              if (depth === "deep") {
                setTeach(null);
                setTeachLoading(true);
                setTeachNonce((value) => value + 1);
              } else {
                changeDepth("deep");
              }
              scrollToTop();
            }}
          >
            {effectiveDepth === "deep" ? "再听一遍 deep 讲解" : "切换 deep 档"}
          </Button>
        </div>
      )}

      {blockComplete ? (
        <Card>
          <p role="status" className="flex items-center gap-2 text-sm font-medium text-text">
            <CheckCircle2 size={18} aria-hidden="true" className="shrink-0 text-positive" />
            本块完成
          </p>
          <p className="mt-2 break-words text-[13px] text-muted">
            {nextBlock ? `下一块 · ${nextBlock.title}` : allCompleted ? "全部块已完成，看看本次学了什么。" : "本节已到最后一块，可以查看本次小结。"}
          </p>
          <div className="mt-4 flex flex-col gap-2 sm:flex-row sm:flex-wrap">
            <Button className="min-h-11" disabled={summarizingBlock} onClick={goNext}>
              {nextBlock ? "下一块" : "查看小结"}
              <ArrowRight size={15} aria-hidden="true" />
            </Button>
            {teachSource === "api" && (
              <Button
                className="min-h-11"
                variant="secondary"
                disabled={summarizingBlock}
                onClick={() => setConfirmDepth(alternateDepth)}
              >
                {effectiveDepth === "deep" ? "换浅一点" : "再讲深一点"}
              </Button>
            )}
            <Button className="min-h-11" variant="secondary" busy={summarizingBlock} onClick={() => void summarizeBlock()}>
              {summarizingBlock ? "归纳师整理中…" : "让归纳师整理这块"}
            </Button>
          </div>
        </Card>
      ) : (
        <Card>
          <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
            <div className="min-w-0">
              <p className="text-sm font-medium text-text">
                {nextBlock ? "学完这一块，继续往下走" : "这是本节的最后一块"}
              </p>
              <p className="mt-1 text-[13px] leading-5 text-muted">
                {teachLoading ? "讲义准备中…" : questions.length
                  ? unansweredCurrent
                    ? `本块还有 ${unansweredCurrent} 题未提交，随时可以提交后再走。`
                    : "本块题目已全部提交。"
                  : "可以随时结束，查看本次学习小结。"}
                {nextBlock ? ` 下一块：${nextBlock.title}` : ""}
              </p>
            </div>
            <div className="flex flex-wrap gap-2">
              <Button
                className="min-h-11"
                variant="secondary"
                disabled={!!submittingQuestion}
                onClick={finish}
              >
                完成本节
              </Button>
              {nextBlock ? (
                <Button
                  className="min-h-11"
                  disabled={!!submittingQuestion}
                  onClick={goNext}
                >
                  下一块
                  <ArrowRight size={15} aria-hidden="true" />
                </Button>
              ) : (
                <Button
                  className="min-h-11"
                  disabled={!!submittingQuestion}
                  onClick={finish}
                >
                  查看小结
                </Button>
              )}
            </div>
          </div>
        </Card>
      )}
    </>
  );
}
