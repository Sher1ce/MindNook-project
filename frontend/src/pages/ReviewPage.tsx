import { promotion } from "../components/review/RetestFeedback";
import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Sparkles, X } from "lucide-react";
import { api } from "../api/client";
import type { ReviewItem, ReviewMasteryTransition, ReviewStats, ReviewSubject, SelfEvalDiagnoseOut } from "../api/types";
import { Badge } from "../components/Badge";
import { Button } from "../components/Button";
import { EmptyState } from "../components/EmptyState";
import { MarkdownAnswer } from "../components/MarkdownAnswer";
import { MistakeModal } from "../components/MistakeModal";
import { PageHeader } from "../components/PageHeader";
import { PageTabs } from "../components/PageTabs";
import { QuestionInput } from "../components/QuestionInput";
import { Skeleton } from "../components/Skeleton";
import { useToast } from "../components/Toast";
import { useQuickAskRegister } from "../components/quickAsk/QuickAskContext";
import { ReviewCatalogModal } from "../components/review/ReviewCatalogModal";
import { ReviewFeedbackPanel } from "../components/review/ReviewFeedbackPanel";
import { ReviewParamsCard } from "../components/review/ReviewParamsCard";
import { StuckHelpCard } from "../components/review/StuckHelpCard";
import { GoodQuestionsPage } from "./GoodQuestionsPage";

export function ReviewPage({ itemId, onCompleted, embedded = false }: { itemId?: string; onCompleted?: () => void; embedded?: boolean } = {}) {
  if (onCompleted || embedded) return <ReviewContent itemId={itemId} onCompleted={onCompleted} />;
  return (
    <>
      <PageHeader title="错题本" backTo="/" />
      <PageTabs
        id="review"
        label="错题本视图"
        tabs={[
          { value: "mistakes", label: "错题本", content: <ReviewContent itemId={itemId} /> },
          { value: "good-questions", label: "好题库", content: <GoodQuestionsPage embedded /> },
        ]}
      />
    </>
  );
}

function ReviewContent({ itemId, onCompleted }: { itemId?: string; onCompleted?: () => void }) {
  const [params, setParams] = useSearchParams();
  const targetId = itemId ?? params.get("item") ?? undefined;
  const subjectId = params.get("subject_id") ?? undefined;
  const toast = useToast();

  const [stats, setStats] = useState<ReviewStats | null>(null);
  const [subjects, setSubjects] = useState<ReviewSubject[]>([]);
  const [items, setItems] = useState<ReviewItem[]>([]);
  const [currentIndex, setCurrentIndex] = useState(0);
  const [answer, setAnswer] = useState("");
  const [feedback, setFeedback] = useState<{ correct: boolean; mastery_transition?: ReviewMasteryTransition | null } | null>(null);
  const [lastPromotion, setLastPromotion] = useState<ReviewMasteryTransition | null>(null);
  const [revealedByHelp, setRevealedByHelp] = useState(false);
  const [helpBusy, setHelpBusy] = useState(false);
  const [helpDiagnosis, setHelpDiagnosis] = useState<SelfEvalDiagnoseOut | null>(null);
  const [ended, setEnded] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const [completed, setCompleted] = useState(0);
  const [batchRemaining, setBatchRemaining] = useState<number | null>(null);
  const [recording, setRecording] = useState(false);
  const [overviewOpen, setOverviewOpen] = useState(false);
  const [mistakeRevision, setMistakeRevision] = useState(0);

  const loadVersion = useRef(0);
  const activeItemIdRef = useRef<string | null>(null);
  const startedAt = useRef(Date.now());
  const answerDuration = useRef<number | undefined>();

  const resetQuestionState = useCallback(() => {
    setAnswer("");
    setFeedback(null);
    setRevealedByHelp(false);
    setHelpBusy(false);
    setHelpDiagnosis(null);
  }, []);

  const load = useCallback(async () => {
    const version = ++loadVersion.current;
    setLoading(true);
    try {
      const [s, data, tabs] = await Promise.all([
        api.reviewStats(),
        api.reviewItems(true, 50, targetId, subjectId),
        api.reviewSubjects(),
      ]);
      if (version !== loadVersion.current) return;
      setStats(s);
      setItems(data);
      setSubjects(tabs);
      setCurrentIndex(0);
      setEnded(false);
      resetQuestionState();
      setFailed(false);
    } catch (error) {
      if (version !== loadVersion.current) return;
      toast(error);
      setFailed(true);
    } finally {
      if (version === loadVersion.current) setLoading(false);
    }
  }, [toast, targetId, subjectId, resetQuestionState]);

  useEffect(() => {
    setBatchRemaining(null);
    void load();
    return () => { loadVersion.current += 1; };
  }, [load]);

  const safeIndex = items.length ? Math.min(Math.max(0, currentIndex), items.length - 1) : 0;
  const item = items[safeIndex];

  useEffect(() => {
    activeItemIdRef.current = item?.id ?? null;
    startedAt.current = Date.now();
    answerDuration.current = undefined;
  }, [item?.id]);

  // 复习/随堂测属形成性检查：不建立考试锁、不锁问答（decisions §15）。
  useQuickAskRegister(!loading && !failed && !ended && item ? {
    question_id: item.question_id,
    subject_id: item.subject_id ?? undefined,
    label: "当前错题",
  } : subjectId ? { subject_id: subjectId } : null);

  const due = stats?.due_today ?? 0;
  const reviewed = stats?.reviewed_today ?? 0;
  const total = reviewed + due;
  const progress = total ? Math.round((reviewed / total) * 100) : 0;

  function selectSubject(nextSubjectId: string) {
    setParams((old) => {
      const next = new URLSearchParams(old);
      if (nextSubjectId) next.set("subject_id", nextSubjectId);
      else next.delete("subject_id");
      return next;
    });
  }

  function goToIndex(nextIndex: number) {
    if (!items.length || busy) return;
    const clamped = ((nextIndex % items.length) + items.length) % items.length;
    if (clamped === safeIndex) return;
    activeItemIdRef.current = items[clamped]?.id ?? null;
    setCurrentIndex(clamped);
    resetQuestionState();
  }

  async function check() {
    if (!item || busy || helpBusy) return;
    const targetItemId = item.id;
    setBusy(true);
    try {
      answerDuration.current = Math.max(0, Date.now() - startedAt.current);
      const res = await api.checkReview(targetItemId, answer);
      if (activeItemIdRef.current !== targetItemId) return;
      setRevealedByHelp(false);
      setFeedback(res);
    } catch (error) {
      toast(error);
    } finally {
      if (activeItemIdRef.current === targetItemId) setBusy(false);
    }
  }

  async function triggerStuckHelp() {
    if (!item || busy || helpBusy) return;
    const targetItemId = item.id;
    setHelpBusy(true);
    try {
      if (!feedback) {
        answerDuration.current = Math.max(0, Date.now() - startedAt.current);
        await api.checkReview(targetItemId, "");
        if (activeItemIdRef.current !== targetItemId) return;
        setAnswer("");
        setFeedback({ correct: false });
      }
      setRevealedByHelp(true);
      try {
        const diag = await api.selfEvalDiagnose({
          question_id: item.question_id,
          subject_id: item.subject_id,
          stem: item.stem,
          student_answer: "",
          correct: false,
          confidence_level: "guessed",
          self_note: "主动点击「还是不会」，请求解析并推送同类强化题",
        });
        if (activeItemIdRef.current !== targetItemId) return;
        setHelpDiagnosis(diag);
      } catch (diagError) {
        if (activeItemIdRef.current === targetItemId) toast(diagError);
      }
    } catch (error) {
      if (activeItemIdRef.current === targetItemId) toast(error);
    } finally {
      if (activeItemIdRef.current === targetItemId) setHelpBusy(false);
    }
  }

  async function attempt(quality?: 5 | 1) {
    if (!item || busy) return;
    const targetItemId = item.id;
    const remainingCount = items.length - 1;
    setBusy(true);
    try {
      const submittedAnswer = revealedByHelp ? "" : answer;
      const result = await api.attempt(targetItemId, submittedAnswer, quality, { duration_ms: answerDuration.current });
      setItems((old) => old.filter((entry) => entry.id !== targetItemId));
      setCurrentIndex(remainingCount > 0 ? Math.min(safeIndex, remainingCount - 1) : 0);
      resetQuestionState();
      setCompleted((count) => count + 1);
      if (batchRemaining !== null) {
        setBatchRemaining(batchRemaining - 1);
        if (batchRemaining <= 1) setEnded(true);
      }
      setLastPromotion(promotion(result.mastery_transition));
      toast(`已记录，下次复习 ${new Date(result.next_due_at).toLocaleString("zh-CN")}`, "success");
      onCompleted?.();
      const [s, tabs] = await Promise.all([api.reviewStats(), api.reviewSubjects()]);
      setStats(s);
      setSubjects(tabs);
    } catch (error) {
      toast(error);
    } finally {
      setBusy(false);
    }
  }

  async function changeQuota(value: number) {
    setBusy(true);
    try {
      await api.reviewQuota(value);
      await load();
    } catch (error) {
      toast(error);
    } finally {
      setBusy(false);
    }
  }

  async function defer() {
    setBusy(true);
    try {
      await api.deferReviews(subjectId);
      await load();
      setEnded(true);
      toast("剩余题目已顺延到明天", "success");
      onCompleted?.();
    } catch (error) {
      toast(error);
    } finally {
      setBusy(false);
    }
  }

  const isChoiceWithStemOptions = Boolean(
    item
    && item.type !== "true_false"
    && item.type !== "short_answer"
    && item.type !== "calculation"
    && item.options.length > 0,
  );
  const isTextEntry = Boolean(
    item && (item.type === "short_answer" || item.type === "calculation" || (!item.options.length && item.type !== "true_false")),
  );

  return (
    <>
      {!onCompleted && (
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <Button variant="secondary" disabled={busy} onClick={() => setRecording(true)}>
              + 录入错题
            </Button>
            <Button variant="secondary" className="num tabular-nums" disabled={busy} onClick={() => setOverviewOpen(true)}>
              全部错题与三态 ({stats?.total ?? 0})
            </Button>
          </div>
          <Button variant="ghost" disabled={loading || busy} onClick={() => void load()}>
            刷新
          </Button>
        </div>
      )}

      {lastPromotion?.promoted && (
        <div
          role="status"
          className="mb-4 flex items-center justify-between gap-2 rounded-row border border-jade/30 bg-jade-soft px-3.5 py-2 text-[13px] text-jade"
        >
          <span className="inline-flex min-w-0 items-center gap-1.5 font-medium">
            <Sparkles size={14} className="shrink-0" aria-hidden="true" />
            <span className="truncate">
              掌握度跃迁
              {lastPromotion.knowledge_point_name ? ` · ${lastPromotion.knowledge_point_name}` : ""}
              {lastPromotion.from_label && lastPromotion.to_label
                ? `（${lastPromotion.from_label} → ${lastPromotion.to_label}）`
                : lastPromotion.to_label
                  ? `（晋升至「${lastPromotion.to_label}」）`
                  : ""}
            </span>
          </span>
          <button
            type="button"
            aria-label="关闭跃迁提示"
            onClick={() => setLastPromotion(null)}
            className="flex h-6 w-6 shrink-0 items-center justify-center rounded-control text-jade/80 hover:bg-ground/60 hover:text-jade"
          >
            <X size={13} aria-hidden="true" />
          </button>
        </div>
      )}

      {loading ? (
        <Skeleton />
      ) : failed ? (
        <EmptyState
          title="复习数据加载失败"
          action={<Button variant="secondary" onClick={() => void load()}>重试</Button>}
        />
      ) : ended ? (
        <EmptyState
          title="本次复习已结束"
          description={`本次已复习 ${completed} 题`}
          action={(
            <Button variant="secondary" onClick={() => { setBatchRemaining(null); setEnded(false); }}>
              继续复习
            </Button>
          )}
        />
      ) : !item ? (
        <EmptyState
          title="当前没有待复习的错题"
          description="已达到每日配额，或题目尚未到期。答错的题目会在 10 分钟后再次到期。"
          action={onCompleted ? (
            <Button onClick={onCompleted}>任务已更新，继续</Button>
          ) : (
            <div className="flex flex-wrap items-center justify-center gap-2">
              {subjectId && (
                <Button variant="secondary" onClick={() => selectSubject("")}>
                  查看全部学科
                </Button>
              )}
              <Link to="/practice?tab=quiz" className="button-secondary inline-flex h-9 items-center rounded-control px-4 text-sm font-medium">
                去自测
              </Link>
            </div>
          )}
        />
      ) : (
        <div className="grid grid-cols-1 items-start gap-5 lg:grid-cols-[276px_minmax(0,1fr)]">
          <div className="min-w-0 space-y-4">
            <ReviewParamsCard
              subjects={subjects}
              selectedSubjectId={subjectId}
              onSubjectChange={selectSubject}
              quota={stats?.quota ?? 10}
              onQuotaChange={(value) => void changeQuota(value)}
              currentIndex={safeIndex}
              itemCount={items.length}
              onPrev={() => goToIndex(safeIndex - 1)}
              onNext={() => goToIndex(safeIndex + 1)}
              reviewed={reviewed}
              mastered={stats?.mastered ?? 0}
              progress={progress}
              batchRemaining={batchRemaining}
              busy={busy}
              loading={loading}
              hideControls={Boolean(onCompleted)}
              onBatchFive={() => { setBatchRemaining(5); setEnded(false); }}
              onDefer={() => void defer()}
            />

            <StuckHelpCard
              busy={helpBusy}
              disabled={busy || Boolean(feedback?.correct)}
              hasDiagnosis={Boolean(helpDiagnosis)}
              onTrigger={() => void triggerStuckHelp()}
            />
          </div>

          <div key={item.id} className="min-w-0 space-y-4">
            <section aria-label="问题" className="rounded-panel border border-source-border bg-ground p-6">
              <div className="mb-4 flex flex-wrap items-center gap-2">
                <Badge>{item.subject_name ?? "未分类"}</Badge>
                <Badge tone="accent">第 {safeIndex + 1} / {items.length} 题</Badge>
                <span className="num text-xs text-muted">连续答对 {item.consecutive_correct ?? 0} 次</span>
                {item.status === "mastered" && <Badge tone="positive">已掌握</Badge>}
              </div>

              <div className="prose-reading text-base font-medium leading-relaxed text-text">
                <MarkdownAnswer content={item.stem} />
              </div>

              {isChoiceWithStemOptions && (
                <ul className="mt-4 space-y-2 border-t border-rule pt-4">
                  {item.options.map((opt) => (
                    <li key={opt.key} className="flex items-baseline gap-2.5 text-sm leading-6 text-text">
                      <span className="num w-5 shrink-0 font-semibold text-muted">{opt.key}.</span>
                      <span className="min-w-0 flex-1 whitespace-pre-wrap break-words">{opt.text}</span>
                    </li>
                  ))}
                </ul>
              )}
            </section>

            <section aria-label={isTextEntry ? "作答区" : "备选项"} className="rounded-panel border border-source-border bg-ground p-5">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-sm font-semibold text-text">{isTextEntry ? "作答区" : "备选项"}</h2>
                {!feedback && (
                  <span className="text-xs text-muted">不会可点左侧「还是不会？」直接看解析</span>
                )}
              </div>

              <QuestionInput
                type={item.type}
                options={item.options}
                value={answer}
                onChange={setAnswer}
                disabled={busy || helpBusy || feedback !== null}
                compactKeys
                feedbackState={feedback ? {
                  selected: revealedByHelp ? "" : answer,
                  correctAnswer: item.correct_answer,
                  checked: true,
                } : undefined}
              />

              {!feedback ? (
                <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-rule pt-4">
                  <Button busy={busy} disabled={!answer.trim() || helpBusy} onClick={() => void check()}>
                    提交答案
                  </Button>
                </div>
              ) : (
                <ReviewFeedbackPanel
                  item={item}
                  feedback={feedback}
                  revealedByHelp={revealedByHelp}
                  studentAnswer={answer}
                  helpBusy={helpBusy}
                  helpDiagnosis={helpDiagnosis}
                  busy={busy}
                  onAttempt={(quality) => void attempt(quality)}
                />
              )}
            </section>
          </div>
        </div>
      )}

      {overviewOpen && !onCompleted && (
        <ReviewCatalogModal
          subjectId={subjectId}
          totalCount={stats?.total ?? 0}
          mistakeRevision={mistakeRevision}
          onClose={() => setOverviewOpen(false)}
        />
      )}

      {recording && (
        <MistakeModal
          onClose={() => setRecording(false)}
          onSaved={() => { setMistakeRevision((value) => value + 1); void load(); }}
        />
      )}
    </>
  );
}
