import { useCallback, useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import type { ReviewHistory, ReviewItem, ReviewStats, ReviewSubject } from "../api/types";
import { PageHeader } from "../components/PageHeader";
import { PageTabs } from "../components/PageTabs";
import { GoodQuestionsPage } from "./GoodQuestionsPage";
import { StatTile } from "../components/StatTile";
import { Button } from "../components/Button";
import { EmptyState } from "../components/EmptyState";
import { Skeleton } from "../components/Skeleton";
import { QuestionInput } from "../components/QuestionInput";
import { useToast } from "../components/Toast";
import { MistakeModal } from "../components/MistakeModal";
import { MistakeStateBoard } from "../components/MistakeStateBoard";
import { MarkdownAnswer } from "../components/MarkdownAnswer";
import { KnowledgeChips } from "../components/KnowledgeDetails";
import { SelfEvalDiagnoseBox } from "../components/SelfEvalDiagnoseBox";
import { useQuickAskRegister } from "../components/quickAsk/QuickAskContext";

export function ReviewPage({ itemId, onCompleted, embedded = false }: { itemId?: string; onCompleted?: () => void; embedded?: boolean } = {}) {
  if (onCompleted || embedded) return <ReviewContent itemId={itemId} onCompleted={onCompleted} />;
  return <>
    <PageHeader title="错题本" description="按学科复习错题，收藏值得反复练习的好题" />
    <PageTabs id="review" label="错题本视图" tabs={[
      { value: "mistakes", label: "错题本", content: <ReviewContent itemId={itemId} /> },
      { value: "good-questions", label: "好题库", content: <GoodQuestionsPage embedded /> },
    ]} />
  </>;
}

function ReviewContent({ itemId, onCompleted }: { itemId?: string; onCompleted?: () => void }) {
  const [params, setParams] = useSearchParams();
  const targetId = itemId ?? params.get("item") ?? undefined;
  const subjectId = params.get("subject_id") ?? undefined;
  const toast = useToast();
  const [stats, setStats] = useState<ReviewStats | null>(null);
  const [subjects, setSubjects] = useState<ReviewSubject[]>([]);
  const [items, setItems] = useState<ReviewItem[]>([]);
  const [answer, setAnswer] = useState("");
  const [feedback, setFeedback] = useState<{ correct: boolean } | null>(null);
  const [ended, setEnded] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const [completed, setCompleted] = useState(0);
  const [batchRemaining, setBatchRemaining] = useState<number | null>(null);
  const [recording, setRecording] = useState(false);
  const [mistakeRevision, setMistakeRevision] = useState(0);
  const [catalog, setCatalog] = useState<ReviewItem[] | null>(null);
  const [historyItem, setHistoryItem] = useState<string | null>(null);
  const [history, setHistory] = useState<ReviewHistory[]>([]);
  const loadVersion = useRef(0);
  const load = useCallback(async () => {
    const version = ++loadVersion.current;
    setLoading(true);
    try {
      const [s, data, tabs] = await Promise.all([
        api.reviewStats(), api.reviewItems(true, 50, targetId, subjectId), api.reviewSubjects(),
      ]);
      if (version !== loadVersion.current) return;
      setStats(s);
      setItems(data);
      setSubjects(tabs);
      setEnded(false);
      setFeedback(null);
      setAnswer("");
      setCatalog(null);
      setHistoryItem(null);
      setFailed(false);
    } catch (error) {
      if (version !== loadVersion.current) return;
      toast(error);
      setFailed(true);
    } finally {
      if (version === loadVersion.current) setLoading(false);
    }
  }, [toast, targetId, subjectId]);
  useEffect(() => {
    setBatchRemaining(null);
    void load();
    return () => { loadVersion.current += 1; };
  }, [load]);
  const item = items[0];
  const startedAt = useRef(Date.now());
  const answerDuration = useRef<number | undefined>();
  useEffect(() => { startedAt.current = Date.now(); answerDuration.current = undefined; }, [item?.id]);
  useQuickAskRegister(!loading && !failed && !ended && item ? {
    question_id: item.question_id,
    subject_id: item.subject_id ?? undefined,
    label: "当前错题",
  } : subjectId ? { subject_id: subjectId } : null);
  // 复习/随堂测属形成性检查：不建立考试锁、不锁问答（decisions §15）。
  const due = stats?.due_today ?? 0;
  const reviewed = stats?.reviewed_today ?? 0;
  const total = reviewed + due;
  const progress = total ? Math.round(reviewed / total * 100) : 0;

  async function check() {
    if (!item) return;
    setBusy(true);
    try {
      answerDuration.current = Math.max(0, Date.now() - startedAt.current);
      setFeedback(await api.checkReview(item.id, answer));
    } catch (error) {
      toast(error);
    } finally {
      setBusy(false);
    }
  }
  async function attempt(quality?: 5 | 1) {
    if (!item) return;
    setBusy(true);
    try {
      const result = await api.attempt(item.id, answer, quality, { duration_ms: answerDuration.current });
      setItems((old) => old.filter((entry) => entry.id !== item.id));
      setAnswer("");
      setFeedback(null);
      setCompleted((count) => count + 1);
      if (batchRemaining !== null) {
        setBatchRemaining(batchRemaining - 1);
        if (batchRemaining <= 1) setEnded(true);
      }
      toast(`已记录，下次复习 ${new Date(result.next_due_at).toLocaleString("zh-CN")}`, "success");
      onCompleted?.();
      const [s, tabs] = await Promise.all([api.reviewStats(), api.reviewSubjects()]);
      setStats(s);
      setSubjects(tabs);
      setCatalog(null);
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
  async function showCatalog() {
    setBusy(true);
    try {
      setCatalog(await api.reviewItems(false, 500, undefined, subjectId, true));
    } catch (error) {
      toast(error);
    } finally {
      setBusy(false);
    }
  }
  async function showHistory(id: string) {
    setBusy(true);
    try {
      setHistory(await api.reviewHistory(id));
      setHistoryItem(id);
    } catch (error) {
      toast(error);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      {!onCompleted && <div className="mb-6 flex flex-wrap gap-2">
          <Button variant="secondary" disabled={busy} onClick={() => setRecording(true)}>+ 录入错题</Button>
          <Button variant="ghost" disabled={loading || busy} onClick={() => void load()}>刷新待复习</Button>
        </div>}
      {!onCompleted && <MistakeStateBoard refreshToken={mistakeRevision} />}
      <section aria-label="今日复习进度" className="mb-6 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-lg font-medium">今日 {total} 题 · 预计 {due * 3} 分钟</h2>
          <label className="flex items-center gap-2 text-sm text-muted">
            每日配额
            <select aria-label="每日配额" value={stats?.quota ?? 10} disabled={loading || busy} onChange={(event) => void changeQuota(Number(event.target.value))}>
              {[5, 10, 20].map((quota) => <option key={quota} value={quota}>{quota} 题</option>)}
            </select>
          </label>
        </div>
        <progress aria-label="今日已复习" max={100} value={progress} className="h-2 w-full overflow-hidden rounded bg-line [&::-webkit-progress-bar]:bg-line [&::-webkit-progress-value]:bg-accent [&::-moz-progress-bar]:bg-accent" />
        <p className="text-sm text-muted">今日已复习 {reviewed} 题 · 待复习 {due} 题 · 本次完成 {completed} 题</p>
      </section>
      {!onCompleted && <>
        <div className="mb-6 grid grid-cols-2 gap-4">
          {[{ label: "错题总数", value: stats?.total }, { label: "已掌握", value: stats?.mastered }].map((tile) => <StatTile key={tile.label} {...tile} />)}
        </div>
        <nav aria-label="复习学科" className="mb-6 flex flex-wrap gap-2">
          <Button variant={!subjectId ? "primary" : "secondary"} aria-pressed={!subjectId} disabled={loading || busy} onClick={() => setParams(old => { const next = new URLSearchParams(old); next.delete("subject_id"); return next; })}>全部（{subjects.reduce((sum, entry) => sum + entry.due_today, 0)}）</Button>
          {subjects.filter((subject) => subject.id !== null).map((subject) => <Button key={subject.id} variant={subjectId === subject.id ? "primary" : "secondary"} aria-pressed={subjectId === subject.id} disabled={loading || busy} onClick={() => setParams(old => { const next = new URLSearchParams(old); next.set("subject_id", subject.id!); return next; })}>{subject.name}（{subject.due_today}）</Button>)}
        </nav>
      </>}
      {loading ? <Skeleton /> : failed ? (
        <EmptyState title="复习数据加载失败" action={<Button variant="secondary" onClick={() => void load()}>重试</Button>} />
      ) : ended ? (
        <EmptyState title="本次复习已结束" description={`本次已复习 ${completed} 题`} action={<Button variant="secondary" onClick={() => { setBatchRemaining(null); setEnded(false); }}>继续复习</Button>} />
      ) : !item ? (
        <EmptyState title="当前没有待复习的错题" description="已达到每日配额，或题目尚未到期。答错的题目会在 10 分钟后再次到期。" action={onCompleted ? <Button onClick={onCompleted}>任务已更新，继续</Button> : <Link to="/quiz" className="button-secondary inline-block rounded-control px-4 py-2 text-sm">去自测</Link>} />
      ) : (
        <>
        <section key={item.id} className="mx-auto max-w-2xl rounded-xl border border-line bg-ground p-6 shadow-sm">
          <div className="flex flex-wrap items-center gap-3 text-sm text-muted">
            <span>{item.subject_name ?? "未分类"}</span>
            <span>连续答对 {item.consecutive_correct ?? 0} 次</span>
            {item.status === "mastered" && <span className="rounded bg-surface px-2 py-1 text-positive">已掌握</span>}
          </div>
          <div className="mt-4 text-base font-medium leading-relaxed text-text">
            <MarkdownAnswer content={item.stem} />
          </div>
          <div className="mt-5">
            <QuestionInput type={item.type} options={item.options} value={answer} onChange={setAnswer} disabled={busy || feedback !== null} />
          </div>
          {!feedback ? (
            <div className="mt-6 flex flex-wrap items-center justify-between gap-3 border-t border-line pt-4">
              <Button busy={busy} disabled={!answer.trim()} onClick={() => void check()}>提交答案</Button>
              {!onCompleted && (
                <div className="flex flex-wrap items-center gap-2">
                  <Button variant="secondary" disabled={busy || !items.length} onClick={() => { setBatchRemaining(5); setEnded(false); }}>先做 5 题</Button>
                  <Button variant="secondary" disabled={busy} onClick={() => void defer()}>剩余顺延明天</Button>
                  <Button variant="ghost" disabled={busy} onClick={() => catalog ? setCatalog(null) : void showCatalog()}>{catalog ? "收起错题列表" : "全部错题与历史"}</Button>
                </div>
              )}
            </div>
          ) : (
            <div className="mt-6 space-y-4 border-t border-line pt-5" aria-live="polite">
              <p className={`font-medium ${feedback.correct ? "text-positive" : "text-negative"}`}>{feedback.correct ? "回答正确" : "回答错误"}</p>
              <section><h3 className="mb-2 font-medium">正确答案</h3><MarkdownAnswer content={item.correct_answer} /></section>
              <section><h3 className="mb-2 font-medium">答案解析</h3><MarkdownAnswer content={item.explanation || "暂无答案解析"} /></section>
              <KnowledgeChips points={item.knowledge_points ?? []} />
              <SelfEvalDiagnoseBox
                key={`review-self-eval-${item.id}`}
                questionId={item.question_id}
                subjectId={item.subject_id}
                stem={item.stem}
                studentAnswer={answer}
                correct={feedback.correct}
              />
              <p className="text-sm text-muted">可按实际掌握程度自评，或直接按作答结果保存。</p>
              <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line pt-4">
                <div className="flex flex-wrap items-center gap-2">
                  <Button busy={busy} onClick={() => void attempt()}>保存并继续</Button>
                  <Button variant="secondary" disabled={busy} onClick={() => void attempt(5)}>会了</Button>
                  <Button variant="secondary" disabled={busy} onClick={() => void attempt(1)}>不会</Button>
                </div>
                {!onCompleted && (
                  <Button variant="ghost" disabled={busy} onClick={() => catalog ? setCatalog(null) : void showCatalog()}>{catalog ? "收起错题列表" : "全部错题与历史"}</Button>
                )}
              </div>
            </div>
          )}
        </section>
        </>
      )}
      {!onCompleted && !loading && !failed && <>
        {!item && (
          <div className="my-6 flex flex-wrap gap-3">
            <Button variant="secondary" disabled={busy || !items.length || feedback !== null} onClick={() => { setBatchRemaining(5); setEnded(false); }}>先做 5 题</Button>
            <Button variant="secondary" disabled={busy || feedback !== null} onClick={() => void defer()}>剩余顺延明天</Button>
            <Button variant="ghost" disabled={busy} onClick={() => catalog ? setCatalog(null) : void showCatalog()}>{catalog ? "收起错题列表" : "全部错题与历史"}</Button>
          </div>
        )}
        {batchRemaining !== null && !ended && <p className="mx-auto mt-3 max-w-2xl text-sm text-muted">本轮再做 {Math.min(batchRemaining, items.length)} 题</p>}
        {catalog && <section aria-label="错题历史列表" className="space-y-4">
          <h2 className="text-lg font-medium">全部错题与历史</h2>
          {!catalog.length && <p className="text-sm text-muted">当前学科还没有错题。</p>}
          <ul className="divide-y divide-line">
            {catalog.map((entry) => <li key={entry.id} className="space-y-3 py-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <p className="min-w-0 flex-1 break-words">{entry.stem}</p>
                {entry.status === "mastered" && <span className="rounded bg-surface px-2 py-1 text-sm text-positive">已掌握</span>}
                <Button variant="secondary" disabled={busy} onClick={() => void showHistory(entry.id)}>查看历史</Button>
              </div>
              <p className="text-sm text-muted">{entry.subject_name ?? "未分类"} · 连续正确 {entry.consecutive_correct} 次 · 下次 {new Date(entry.due_at).toLocaleString("zh-CN")}</p>
              {historyItem === entry.id && <div aria-live="polite">
                {!history.length ? <p className="text-sm text-muted">暂无复习历史</p> : <ul className="space-y-2 text-sm">{history.map((record) => <li key={record.id} className="break-words">{new Date(record.created_at).toLocaleString("zh-CN")} · {record.correct ? "答对" : "答错"}{record.quality !== null ? ` · 自评${record.quality >= 3 ? "会了" : "不会"}` : ""} · 回答 {record.answer} · 下次 {new Date(record.due_at).toLocaleString("zh-CN")}</li>)}</ul>}
              </div>}
            </li>)}
          </ul>
        </section>}
      </>}
      {recording && <MistakeModal onClose={() => setRecording(false)} onSaved={() => { setMistakeRevision((value) => value + 1); void load(); }} />}
    </>
  );
}
