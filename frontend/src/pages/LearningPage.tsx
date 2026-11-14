import { ArrowRight, GraduationCap } from "lucide-react";
import { PageHeader } from "../components/PageHeader";
import { Button } from "../components/Button";
import { Modal } from "../components/Modal";
import { DailyInsightCard } from "../components/learning/InsightsCards";
import { SummarizerPanel } from "../components/learning/SummarizerPanel";
import { ProgressBar } from "../components/ProgressBar";
import { Breadcrumb } from "./learning/Breadcrumb";
import { LearningSummary } from "./learning/LearningSummary";
import { LearningContent } from "./learning/LearningContent";
import { LearningSidebar } from "./learning/LearningSidebar";
import { LearningEmptyState } from "./learning/LearningEmptyState";
import { useLearningSession } from "./learning/useLearningSession";

export function LearningPage() {
  const {
    subjectId, insight, loading, error, emptyKind,
    emptyCourse, subjectName, session, assistant, setAssistant,
    activeBlockId, teach, depth, style, teachLoading,
    teachError, teachUnavailable, teachSource, teachNonce, setTeachNonce,
    results, attempts, completedIds, confirmDepth, setConfirmDepth,
    summarizingBlock, elapsedMs, checkpointStates, questionErrors, submittingQuestion,
    visitedIds, finished, setFinished, summarizerOpen, setSummarizerOpen,
    sessionSince, setReloadKey, generating, setGenerating, activeIndex,
    activeBlock, creatingTeaching, teachingError, startTeaching, activeLesson,
    nextBlock, updateCheckpoint, changeStyle, changeDepth, questions,
    lectureMarkdown, currentAnswerCount, unansweredCurrent, blockComplete, allCompleted,
    wrongAttempts, effectiveDepth, alternateDepth, positionPercent, completedPercent,
    askWithContext, submitAnswer, retryQuestion, scrollToTop, prepareSummary,
    summarizeBlock, goNext, finish, setTeach, setTeachLoading,
    notify, lectureEnd,
  } = useLearningSession();

  const summary = session && finished ? (
    <LearningSummary
      session={session}
      visitedIds={completedIds}
      results={attempts.map((attempt) => attempt.result)}
      elapsedMs={elapsedMs}
      allCompleted={allCompleted}
      onSummarize={() => setSummarizerOpen(true)}
      onBack={() => setFinished(false)}
      nextBlock={nextBlock}
      onNext={goNext}
    />
  ) : null;

  if (loading || error || !session) {
    return (
      <LearningEmptyState
        subjectId={subjectId}
        subjectName={subjectName}
        loading={loading}
        error={error}
        emptyKind={emptyKind}
        emptyCourse={emptyCourse}
        generating={generating}
        setGenerating={setGenerating}
        setReloadKey={setReloadKey}
        notify={notify}
      />
    );
  }

  const sourceNotice = teachSource === "lesson"
    ? "学习接口正在接通，当前为兼容模式：先展示课程里的课时讲义。配套练习会在讲解服务就绪后出现。"
    : teachSource === "block"
      ? "讲解生成接口暂未就绪，已加载已生成的讲义内容，配套题目仍可提交判分。"
      : "";

  return (
    <div className="min-w-0">
      <Breadcrumb subjectId={subjectId} subjectName={session.subject.name || subjectName} />

      <PageHeader title={finished ? "学习小结" : activeLesson?.title || activeBlock?.title || "学习"}
        description={session.course?.title || activeLesson?.title || "逐块学习"}
        primaryAction={!finished && <Button busy={creatingTeaching} disabled={!activeBlock} onClick={() => void startTeaching()}>继续学习<ArrowRight size={16} aria-hidden="true" /></Button>}
        overflowActions={<Button variant="ghost" onClick={() => askWithContext(`和助教确定教法 · ${session.subject.name}`, "我想先和你确定这门学科的学习方式。请先问我 2–3 个问题，再帮我整理一份简短教法契约：讲解要多详细、答错时先提示还是直接讲解、每块练几题。") }><GraduationCap size={16} aria-hidden="true" />和助教确定教法</Button>} />

      {teachingError && <p role="alert" className="mb-5 rounded-row border border-line bg-ground p-4 text-sm text-negative">{teachingError}</p>}

      <DailyInsightCard
        className="mb-5"
        data={insight.data}
        loading={insight.loading}
        error={insight.error}
        onRetry={insight.reload}
      />

      <div className="mb-6 rounded-panel border border-line bg-ground p-4 sm:p-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="num text-sm font-medium text-text">
            {finished
              ? `本次学习结束 · 学完 ${completedIds.length} / 共 ${session.blocks.length} 块`
              : `第 ${activeIndex + 1} / 共 ${session.blocks.length} 块`}
          </p>
          <p className="num text-[12px] text-muted">
            {session.progress.done > 0
              ? `已完成 ${session.progress.done} / ${session.progress.total} 课时`
              : "从这一块开始"}
          </p>
        </div>
        <ProgressBar
          className="mt-2.5"
          value={finished ? completedPercent : positionPercent}
          label={finished
            ? `本次学习结束，学完 ${completedIds.length} 块，共 ${session.blocks.length} 块`
            : `学习进度：第 ${activeIndex + 1} 块，共 ${session.blocks.length} 块`}
        />
      </div>

      <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_320px]">
        <div className="min-w-0 space-y-5">
          {summary}

          {!finished && (
            <>
              <LearningContent
                session={session}
                sourceNotice={sourceNotice}
                activeIndex={activeIndex}
                activeBlock={activeBlock}
                teachSource={teachSource}
                depth={depth}
                style={style}
                changeDepth={changeDepth}
                changeStyle={changeStyle}
                submittingQuestion={submittingQuestion}
                summarizingBlock={summarizingBlock}
                teach={teach}
                teachLoading={teachLoading}
                teachUnavailable={teachUnavailable}
                teachError={teachError}
                setTeachNonce={setTeachNonce}
                nextBlock={nextBlock}
                goNext={goNext}
                lectureMarkdown={lectureMarkdown}
                activeBlockId={activeBlockId}
                teachNonce={teachNonce}
                checkpointStates={checkpointStates}
                updateCheckpoint={updateCheckpoint}
                lectureEnd={lectureEnd}
                questions={questions}
                currentAnswerCount={currentAnswerCount}
                results={results}
                questionErrors={questionErrors}
                submitAnswer={submitAnswer}
                retryQuestion={retryQuestion}
                askWithContext={askWithContext}
                wrongAttempts={wrongAttempts}
                setTeach={setTeach}
                setTeachLoading={setTeachLoading}
                scrollToTop={scrollToTop}
                effectiveDepth={effectiveDepth}
                blockComplete={blockComplete}
                allCompleted={allCompleted}
                setConfirmDepth={setConfirmDepth}
                alternateDepth={alternateDepth}
                summarizeBlock={summarizeBlock}
                unansweredCurrent={unansweredCurrent}
                finish={finish}
              />
            </>
          )}
        </div>

        <LearningSidebar
          session={session}
          subjectId={subjectId}
          subjectName={subjectName}
          assistant={assistant}
          setAssistant={setAssistant}
          activeBlockId={activeBlockId}
          visitedIds={visitedIds}
          askWithContext={askWithContext}
        />
      </div>

      {confirmDepth && (
        <Modal title={confirmDepth === "deep" ? "再讲深一点" : "换浅一点"} compact onClose={() => setConfirmDepth(null)}>
          <p className="text-sm leading-6 text-text">
            将切换到{confirmDepth === "deep" ? "深入" : "速览"}档并重新生成本块讲义和配套题，请重新阅读。确认继续吗？
          </p>
          <div className="mt-5 flex flex-wrap justify-end gap-2">
            <Button className="min-h-11" variant="secondary" onClick={() => setConfirmDepth(null)}>取消</Button>
            <Button className="min-h-11" onClick={() => {
              changeDepth(confirmDepth);
              setConfirmDepth(null);
              scrollToTop();
            }}>确认并重新生成</Button>
          </div>
        </Modal>
      )}

      {summarizerOpen && (
        <SummarizerPanel
          subjectId={session.subject.id || subjectId}
          since={sessionSince}
          preparation={prepareSummary}
          onClose={() => setSummarizerOpen(false)}
        />
      )}
    </div>
  );
}
