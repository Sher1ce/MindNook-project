import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { BookOpen, CheckCircle2, ChevronRight, Flag, Plus } from "lucide-react";
import clsx from "clsx";
import { api } from "../../api/client";
import type { WordPlan, WordPlanGroup, WordQuestion, WordRating, WordSession, WordSessionSummary } from "../../api/types";
import { Badge } from "../Badge";
import { Button } from "../Button";
import { EmptyState } from "../EmptyState";
import { Modal } from "../Modal";
import { Skeleton } from "../Skeleton";
import { useToast } from "../Toast";

const groupStateMeta: Record<string, { label: string; tone: "neutral" | "warning" | "positive" }> = {
  not_started: { label: "未开始", tone: "neutral" },
  in_progress: { label: "进行中", tone: "warning" },
  completed: { label: "已完成", tone: "positive" },
};

const ratingMeta: { key: WordRating; label: string }[] = [
  { key: "known", label: "认识" },
  { key: "fuzzy", label: "模糊" },
  { key: "forgot", label: "不认识" },
];

function groupLabel(group: WordPlanGroup): string {
  return `第 ${group.index + 1} 组`;
}

/** 目标卡：本周目标 / 今日配额 / 完成进度 / 周测入口 / 调整计划。 */
function GoalCard({ plan, onQuiz, quizBusy, onEditGoal }: { plan: WordPlan; onQuiz: () => void; quizBusy: boolean; onEditGoal: () => void }) {
  const quota = Math.max(0, plan.daily_quota);
  const doneWords = Math.max(0, plan.done?.words_done ?? 0);
  const percent = quota > 0 ? Math.min(100, Math.round((doneWords / quota) * 100)) : 0;
  const groups = Math.ceil(quota / 10);
  return (
    <section aria-labelledby="word-goal-title" className="rounded-panel border border-line bg-ground p-4">
      <div className="flex min-w-0 flex-wrap items-center gap-2">
        <BookOpen size={16} aria-hidden="true" className="text-muted" />
        <h2 id="word-goal-title" className="min-w-0 flex-1 text-sm font-medium text-text">
          {plan.goal ? `本周目标 · ${plan.goal.book} ${plan.goal.target_per_week} 词` : "尚未设定背词目标"}
        </h2>
        <Button variant="secondary" onClick={onEditGoal}>
          {plan.goal ? "调整计划" : "设定计划"}
        </Button>
        {plan.stage_quiz && (
          <Button variant="secondary" disabled={quizBusy} onClick={onQuiz}>
            <Flag size={14} aria-hidden="true" />本周抽测（10 题）
          </Button>
        )}
      </div>
      <dl className="mt-3 grid min-w-0 grid-cols-2 gap-3">
        <div><dt className="text-[13px] text-muted">今日配额</dt><dd className="num mt-0.5 text-lg text-text">{quota} 词 · {groups} 组</dd></div>
        <div><dt className="text-[13px] text-muted">已完成</dt><dd className="num mt-0.5 text-lg text-text">{doneWords} 词</dd></div>
        <div><dt className="text-[13px] text-muted">完成组数</dt><dd className="num mt-0.5 text-lg text-text">{plan.done?.groups_done ?? 0} 组</dd></div>
        <div><dt className="text-[13px] text-muted">进度</dt><dd className="num mt-0.5 text-lg text-text">{percent}%</dd></div>
      </dl>
      <div
        role="progressbar"
        aria-label="今日单词进度"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={percent}
        className="mt-3 h-2 overflow-hidden rounded-control bg-surface"
      >
        <div className="h-full rounded-control bg-accent" style={{ width: `${percent}%` }} />
      </div>
    </section>
  );
}

/** 组列表：每组 10 词一行，点开进两阶段会话；已完成显示正确率。 */
function GroupList({ groups, onStart, busy, onEditGoal, hasGoal }: { groups: WordPlanGroup[]; onStart: (group: WordPlanGroup) => void; busy: boolean; onEditGoal: () => void; hasGoal: boolean }) {
  return (
    <section aria-labelledby="word-groups-title" className="rounded-panel border border-line bg-ground p-4">
      <h2 id="word-groups-title" className="mb-2 text-sm font-medium text-text">今日分组</h2>
      {groups.length === 0 ? (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-row border border-line bg-surface px-4 py-3 text-sm">
          <p className="text-muted">
            {hasGoal
              ? "今日暂无背词配额（默认仅周一至周五安排新词任务，周末为自由巩固时间，可在「生词本」查词复习或调整目标起始日）。"
              : "还没有设定背词目标，点击右侧「设定计划」后即可自动生成每日分组。"}
          </p>
          <Button variant="secondary" onClick={onEditGoal}>
            {hasGoal ? "调整计划" : "设定计划"}
          </Button>
        </div>
      ) : (
        <ul className="min-w-0 space-y-1.5">
        {groups.map((group) => {
          const meta = groupStateMeta[group.state] ?? groupStateMeta.not_started;
          const accuracy = typeof group.accuracy === "number" ? Math.round(group.accuracy * (group.accuracy <= 1 ? 100 : 1)) : null;
          return (
            <li key={group.index} className="min-w-0 rounded-row border border-line">
              <button type="button" disabled={busy} onClick={() => onStart(group)}
                className="flex min-h-12 w-full min-w-0 items-center gap-2 px-3 py-2 text-left text-[13px] hover:bg-surface">
                <span className="min-w-0 flex-1">
                  <span className="block text-sm text-text">{groupLabel(group)}</span>
                  <span className="num block text-[13px] text-muted">
                    {group.words.length} 词
                    {accuracy !== null && group.state === "completed" ? ` · 正确率 ${accuracy}%` : ""}
                  </span>
                </span>
                <Badge tone={meta.tone}>{meta.label}</Badge>
                <ChevronRight size={16} aria-hidden="true" className="shrink-0 text-muted" />
              </button>
            </li>
          );
        })}
      </ul>
      )}
    </section>
  );
}

/** 阶段 1 闪卡：单词 + 音标 + 例句 + 自评（不写证据）。 */
function FlashcardStage({ session, onRated, busy }: { session: WordSession; onRated: (ratings: Record<string, WordRating>) => void; busy: boolean }) {
  const [index, setIndex] = useState(0);
  const [ratings, setRatings] = useState<Record<string, WordRating>>({});
  const words = session.words ?? [];
  const current = words[index];
  if (!current) return <p className="text-[13px] text-muted">这一组没有可学的词。</p>;
  const rate = (rating: WordRating) => {
    const next = { ...ratings, [current.word_id]: rating };
    setRatings(next);
    if (index + 1 < words.length) setIndex(index + 1);
    else onRated(next);
  };
  return (
    <div className="min-w-0 space-y-3">
      <p className="num text-[13px] text-muted">闪卡 {index + 1} / {words.length}</p>
      <div className="rounded-panel border border-line bg-ground p-5">
        <p className="break-words text-2xl font-semibold text-text">{current.word}</p>
        {current.phonetic && <p className="mt-1 text-[13px] text-muted">{current.phonetic}</p>}
        <p className="mt-2 break-words text-sm text-text">{current.translation.join("；")}</p>
        {current.examples?.[0] && (
          <p className="mt-3 break-words border-t border-line pt-3 text-[13px] leading-6 text-muted">
            {current.examples[0].en}
            {current.examples[0].zh ? <span className="block">{current.examples[0].zh}</span> : null}
          </p>
        )}
      </div>
      <div className="flex flex-wrap gap-2">
        {ratingMeta.map((item) => (
          <Button key={item.key} variant="secondary" disabled={busy} onClick={() => rate(item.key)}>{item.label}</Button>
        ))}
      </div>
      <p className="text-[13px] text-muted">自评只决定这次抽哪几题，不会计入掌握度。</p>
    </div>
  );
}

/** 阶段 2 选择题：题干必须是单词；四选一释义，服务端判分。 */
function ChoiceStage({ session, onAnswer, busy }: {
  session: WordSession;
  onAnswer: (question: WordQuestion, option: string) => Promise<{ correct: boolean; correct_option?: string } | null>;
  busy: boolean;
}) {
  const [feedback, setFeedback] = useState<{ correct: boolean; correct_option?: string } | null>(null);
  const [index, setIndex] = useState(() => session.answers?.length ?? 0);
  const questions = session.questions ?? [];
  const current = questions[index];
  const answered = session.answers?.length ?? 0;

  if (!current) {
    return <p className="text-[13px] text-muted">题目已答完，点下面结算本组。</p>;
  }

  async function choose(option: string) {
    const result = await onAnswer(current, option);
    setFeedback(result);
  }

  return (
    <div className="min-w-0 space-y-3">
      <p className="num text-[13px] text-muted">选择题 {answered + 1} / {questions.length}</p>
      <div className="rounded-panel border border-line bg-ground p-5">
        <p className="text-[13px] text-muted">这个词的意思是？</p>
        <p className="mt-1 break-words text-2xl font-semibold text-text">{current.stem}</p>
        <ul className="mt-4 min-w-0 space-y-2">
          {current.options.map((option) => (
            <li key={option.key}>
              <button type="button" disabled={busy || Boolean(feedback)} onClick={() => void choose(option.key)}
                className={clsx("flex min-h-11 w-full min-w-0 items-center gap-2 rounded-row border px-3 text-left text-[13px] hover:border-control",
                  feedback && option.key === feedback.correct_option ? "border-positive text-positive" : "border-line bg-ground text-text")}>
                <span className="num shrink-0 text-muted">{option.key}</span>
                <span className="min-w-0 break-words">{option.text}</span>
              </button>
            </li>
          ))}
        </ul>
        {feedback && (
          <p role="status" className={clsx("mt-3 text-[13px]", feedback.correct ? "text-positive" : "text-negative")}>
            {feedback.correct ? "答对了" : `答错了，正确选项 ${feedback.correct_option ?? "—"}`}
          </p>
        )}
      </div>
      {feedback && (
        <Button disabled={busy} onClick={() => { setFeedback(null); setIndex((value) => value + 1); }}>
          {index + 1 >= questions.length ? "查看本组结算" : "下一题"}
        </Button>
      )}
    </div>
  );
}

/** 组结算：正确率、错词、再来一组 / 下一组。 */
function SummaryStage({ summary, onNext, onBack, nextLabel }: {
  summary: WordSessionSummary;
  onNext: () => void;
  onBack: () => void;
  nextLabel: string;
}) {
  return (
    <div className="min-w-0 space-y-3" aria-label="组结算">
      <div className="rounded-panel border border-line bg-ground p-5">
        <p className="flex items-center gap-2 text-sm font-medium text-text"><CheckCircle2 size={16} aria-hidden="true" className="text-positive" />本组完成</p>
        <dl className="mt-3 grid min-w-0 grid-cols-2 gap-3">
          <div><dt className="text-[13px] text-muted">答对</dt><dd className="num mt-0.5 text-lg text-text">{summary.correct_count} / {summary.tested}</dd></div>
          <div><dt className="text-[13px] text-muted">正确率</dt><dd className="num mt-0.5 text-lg text-text">{Math.round((summary.accuracy ?? 0) * (summary.accuracy <= 1 ? 100 : 1))}%</dd></div>
          <div><dt className="text-[13px] text-muted">完成词数</dt><dd className="num mt-0.5 text-lg text-text">{summary.words_done}</dd></div>
          <div><dt className="text-[13px] text-muted">错词</dt><dd className="num mt-0.5 text-lg text-text">{summary.wrong_words?.length ?? 0}</dd></div>
        </dl>
        {summary.wrong_words?.length > 0 && (
          <p className="mt-3 break-words text-[13px] text-muted">
            错词：{summary.wrong_words.map((word) => word.word).join("、")}（已进入生词复习）
          </p>
        )}
      </div>
      <div className="flex flex-wrap gap-2">
        <Button onClick={onNext}>{nextLabel}</Button>
        <Button variant="secondary" onClick={onBack}>返回分组</Button>
      </div>
    </div>
  );
}

/** 设定目标（空态引导）。 */
function GoalDialog({ onClose, onCreated }: { onClose: () => void; onCreated: () => void }) {
  const toast = useToast();
  const [book, setBook] = useState("CET-4");
  const [target, setTarget] = useState("100");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function save() {
    const value = Number(target);
    if (!Number.isFinite(value) || value < 1 || value > 5000) { setError("每周目标需要 1–5000 之间的整数。"); return; }
    setBusy(true);
    try {
      await api.createWordGoal({ book, target_per_week: Math.round(value) });
      toast("目标已设定", "success");
      onCreated();
      onClose();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "设定失败，请稍后重试。");
    } finally { setBusy(false); }
  }
  return (
    <Modal title="设定单词目标" onClose={onClose}>
      <div className="space-y-3">
        <label className="block text-[13px] text-muted">词库
          <select aria-label="选择词库" className="mt-1 w-full" value={book} onChange={(event) => setBook(event.target.value)}>
            <option value="CET-4">CET-4</option>
            <option value="CET-6">CET-6</option>
          </select>
        </label>
        <label className="block text-[13px] text-muted">每周多少词（工作日均摊，每组 10 词）
          <input aria-label="每周词数" className="mt-1 w-full" inputMode="numeric" value={target} onChange={(event) => setTarget(event.target.value)} />
        </label>
        {error && <p role="alert" className="text-[13px] text-negative">{error}</p>}
      </div>
      <div className="mt-5 flex justify-end gap-2 border-t border-line pt-4">
        <Button variant="secondary" onClick={onClose} disabled={busy}>取消</Button>
        <Button onClick={() => void save()} disabled={busy}>{busy ? "保存中…" : "设定目标"}</Button>
      </div>
    </Modal>
  );
}

/**
 * 单词学习（Q1）：目标卡 → 分组 → 两阶段会话（闪卡自评 → 选择题）→ 结算；周测同界面。
 * 答题判分与证据写入全在服务端，前端只串流程。
 */
export function WordPlanPanel({
  leftTop,
  bookPanel,
  activeSubTab = "today",
  reminderCard,
}: {
  leftTop?: ReactNode;
  bookPanel?: ReactNode;
  activeSubTab?: "today" | "book";
  reminderCard?: ReactNode;
} = {}) {
  const toast = useToast();
  const [plan, setPlan] = useState<WordPlan | null>(null);
  const [loading, setLoading] = useState(true);
  const [noGoal, setNoGoal] = useState(false);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const [session, setSession] = useState<WordSession | null>(null);
  const [summary, setSummary] = useState<WordSessionSummary | null>(null);
  const [busy, setBusy] = useState(false);
  const [editingGoal, setEditingGoal] = useState(false);
  const [activeGroup, setActiveGroup] = useState<number | null>(null);

  const loadPlan = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const data = await api.wordPlan();
      setPlan(data);
      setNoGoal(false);
    } catch (cause) {
      const message = cause instanceof Error ? cause.message : "计划加载失败";
      // 没有目标时后端返回 404：引导设目标，不当作错误。
      if (/未找到|404|不存在/.test(message)) { setNoGoal(true); setPlan(null); }
      else setError(message);
    } finally { setLoading(false); }
  }, []);

  useEffect(() => { void loadPlan(); }, [loadPlan, retry]);

  const nextGroup = useMemo(() => {
    if (!plan || activeGroup === null) return null;
    return plan.groups.find((group) => group.index > activeGroup && group.state !== "completed") ?? null;
  }, [plan, activeGroup]);

  async function startGroup(group: WordPlanGroup) {
    if (busy) return;
    setBusy(true);
    try {
      const started = await api.startWordSession({ goal_id: plan?.goal.id ?? "", group_index: group.index });
      setActiveGroup(group.index);
      setSummary(null);
      setSession(started);
    } catch (cause) {
      toast(cause, "error");
    } finally { setBusy(false); }
  }

  async function submitRatings(ratings: Record<string, WordRating>) {
    if (!session || busy) return;
    setBusy(true);
    try {
      const next = await api.selfCheckWordSession(session.id, ratings);
      setSession(next);
    } catch (cause) {
      toast(cause, "error");
      // 409（自评改过/会话变了）时按服务端现状刷新。
      void api.getWordSession(session.id).then(setSession).catch(() => undefined);
    } finally { setBusy(false); }
  }

  async function answer(question: WordQuestion, option: string) {
    if (!session) return null;
    try {
      const result = await api.answerWordQuestion(session.id, { word_id: question.word_id, option });
      setSession((old) => old ? { ...old, answers: [...(old.answers ?? []), { word_id: question.word_id, option, correct: result.correct }] } : old);
      return { correct: result.correct, correct_option: result.correct_option };
    } catch (cause) {
      toast(cause, "error");
      return null;
    }
  }

  async function finish() {
    if (!session || busy) return;
    setBusy(true);
    try {
      const result = await api.finishWordSession(session.id);
      setSummary(result);
      setSession(null);
      await loadPlan();
    } catch (cause) {
      toast(cause, "error");
    } finally { setBusy(false); }
  }

  async function startQuiz() {
    if (!plan?.stage_quiz || busy) return;
    setBusy(true);
    try {
      const started = await api.startWordStageQuiz(plan.stage_quiz.id);
      const quizSession = started.session ?? (started.session_id ? await api.getWordSession(started.session_id) : null) ?? (started.id ? await api.getWordSession(started.id) : null);
      if (!quizSession) { toast("周测会话未返回，请稍后重试", "error"); return; }
      setActiveGroup(-1);
      setSummary(null);
      setSession(quizSession);
    } catch (cause) {
      toast(cause, "error");
    } finally { setBusy(false); }
  }

  useEffect(() => {
    const onStartWords = () => {
      if (noGoal || !plan || !plan.goal) {
        setEditingGoal(true);
        return;
      }
      const next = plan.groups.find((group) => group.state !== "completed") ?? plan.groups[0];
      if (next) {
        void startGroup(next);
      } else {
        toast("今日暂无新词分组（周末休息或配额为 0），可调整计划或前往生词本复习。");
        setEditingGoal(true);
      }
    };
    window.addEventListener("ai-learner:start-words", onStartWords);
    return () => window.removeEventListener("ai-learner:start-words", onStartWords);
  });

  const todayMain = loading ? (
    <Skeleton rows={3} />
  ) : error ? (
    <div role="alert" className="flex flex-wrap items-center gap-3 rounded-panel border border-line bg-ground px-4 py-3 text-sm text-negative">
      <p className="min-w-0 flex-1 break-words">{error}</p>
      <Button variant="secondary" onClick={() => setRetry((value) => value + 1)}>重试</Button>
    </div>
  ) : noGoal || !plan ? (
    <EmptyState
      title="还没有单词目标"
      description="设定一个目标（例如 CET-4 每周 100 词），系统会把词表拆成每天 2 组、每组 10 词。"
      action={<Button onClick={() => setEditingGoal(true)}><Plus size={16} aria-hidden="true" />设定目标</Button>}
    />
  ) : summary ? (
    <SummaryStage
      summary={summary}
      onNext={() => { const next = nextGroup ?? plan.groups.find((group) => group.state !== "completed"); if (next) void startGroup(next); else { setSummary(null); } }}
      onBack={() => { setSummary(null); setSession(null); }}
      nextLabel={activeGroup === -1 ? "开始下一组" : nextGroup ? `继续 ${groupLabel(nextGroup)}` : "完成今日"}
    />
  ) : session ? (
    <section aria-label="单词会话" className="rounded-panel border border-line bg-ground p-4">
      <div className="mb-3 flex min-w-0 items-center gap-2">
        <h2 className="min-w-0 flex-1 text-sm font-medium text-text">
          {session.kind === "stage_quiz" ? "本周抽测" : groupLabel({ index: session.group_index } as WordPlanGroup)} · {session.stage === "flashcard" ? "闪卡自评" : "选择题"}
        </h2>
        <Button variant="secondary" onClick={() => { setSession(null); setSummary(null); }}>退出</Button>
      </div>
      {session.stage === "flashcard" ? (
        <FlashcardStage session={session} onRated={(ratings) => void submitRatings(ratings)} busy={busy} />
      ) : session.stage === "finished" ? (
        <Button disabled={busy} onClick={() => void finish()}>结算本组</Button>
      ) : (
        <>
          <ChoiceStage session={session} onAnswer={answer} busy={busy} />
          <div className="mt-3 border-t border-line pt-3">
            <Button disabled={busy || (session.answers?.length ?? 0) < (session.questions?.length ?? 0)} onClick={() => void finish()}>
              结算本组
            </Button>
          </div>
        </>
      )}
    </section>
  ) : (
    <GroupList groups={plan.groups} onStart={(group) => void startGroup(group)} busy={busy} onEditGoal={() => setEditingGoal(true)} hasGoal={Boolean(plan.goal)} />
  );

  return (
    <div className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,1fr)_300px]">
      <div className="min-w-0 space-y-4">
        {leftTop}
        {activeSubTab === "book" ? (
          bookPanel
        ) : (
          <div id="english-word-practice" role="tabpanel" aria-labelledby="words-tab-today" tabIndex={-1} className="scroll-mt-6 outline-none">
            {todayMain}
          </div>
        )}
      </div>

      <aside aria-label="每日目标与提醒" className="space-y-4">
        {plan ? (
          <GoalCard plan={plan} onQuiz={() => void startQuiz()} quizBusy={busy} onEditGoal={() => setEditingGoal(true)} />
        ) : !loading && !error ? (
          <section aria-labelledby="word-goal-empty-title" className="rounded-panel border border-line bg-ground p-4">
            <div className="flex items-center gap-2">
              <BookOpen size={16} aria-hidden="true" className="text-muted" />
              <h2 id="word-goal-empty-title" className="text-sm font-medium text-text">每日单词目标</h2>
            </div>
            <p className="mt-2 text-xs text-muted">尚未设定背词目标，设定后将在此显示每日配额与进度。</p>
            <Button className="mt-3 w-full" onClick={() => setEditingGoal(true)}>
              <Plus size={16} aria-hidden="true" />设定目标
            </Button>
          </section>
        ) : null}
        {reminderCard}
      </aside>

      {editingGoal && <GoalDialog onClose={() => setEditingGoal(false)} onCreated={() => setRetry((value) => value + 1)} />}
    </div>
  );
}
