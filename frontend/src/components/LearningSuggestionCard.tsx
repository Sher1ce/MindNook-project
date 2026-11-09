import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { LearningSuggestion } from "../api/types";
import { Button } from "./Button";
import { useWeeklyInsight } from "./learning/InsightsCards";
import { Skeleton } from "./Skeleton";

function WeeklyLine({ subjectId }: { subjectId: string }) {
  const weekly = useWeeklyInsight(subjectId);
  if (weekly.loading) return <p className="mt-2 text-[13px] text-muted">正在汇总本周学情…</p>;
  if (weekly.error || !weekly.data) return null;
  const data = weekly.data;
  const accuracy = Number.isFinite(data.accuracy) && data.events > 0 ? `${Math.round(data.accuracy * 100)}%` : "—";
  return (
    <p className="mt-2 break-words text-[13px] text-muted">
      本周：学习 <span className="num text-text">{data.days_active}</span> 天 · 学习记录 <span className="num text-text">{data.events}</span> 条 · 正确率 <span className="num text-text">{accuracy}</span>
      {data.summary ? ` · ${data.summary}` : ""}
    </p>
  );
}

export function LearningSuggestionCard() {
  const [suggestion, setSuggestion] = useState<LearningSuggestion | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError("");
    void api.learningSuggest(controller.signal).then((data) => {
      if (!controller.signal.aborted) setSuggestion(data.suggestion);
    }).catch((cause: unknown) => {
      if (!controller.signal.aborted) setError(cause instanceof Error ? cause.message : "请稍后重试");
    }).finally(() => {
      if (!controller.signal.aborted) setLoading(false);
    });
    return () => controller.abort();
  }, [revision]);

  return (
    <section aria-label="今天先学这个" aria-busy={loading} className="b-card mb-6 p-6">
      <h2 className="text-lg font-semibold text-text">今天先学这个</h2>
      {loading ? (
        <div role="status" aria-label="正在加载学习建议" className="mt-4"><Skeleton rows={2} /></div>
      ) : error ? (
        <div role="alert" className="mt-4 flex flex-wrap items-center gap-3">
          <p className="min-w-0 break-words text-sm text-negative">学习建议加载失败，{error}</p>
          <Button variant="secondary" onClick={() => setRevision((value) => value + 1)}>重试</Button>
        </div>
      ) : (
        <div className="mt-3 flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="min-w-0">
            <p className="break-words text-base font-medium text-text">{suggestion?.reason ?? "先选一个学科"}</p>
            {suggestion && <p className="mt-1 break-words text-sm text-muted">{suggestion.subject_name} · {suggestion.lesson_title}</p>}
            {suggestion && <WeeklyLine subjectId={suggestion.subject_id} />}
          </div>
          <Link
            to={suggestion ? `/learning/${suggestion.subject_id}` : "/subjects"}
            state={suggestion ? { learningSuggestion: suggestion } : undefined}
            className="button-primary inline-flex min-h-11 shrink-0 items-center justify-center self-start rounded-control px-4 py-2 text-sm font-medium sm:self-auto"
          >
            {suggestion ? "继续学习" : "先选一个学科"}
          </Link>
        </div>
      )}
    </section>
  );
}
