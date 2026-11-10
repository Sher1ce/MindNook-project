import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { LearningSuggestion, LearningWeeklyReport } from "../api/types";
import { Button } from "./Button";
import { MarkdownAnswer } from "./MarkdownAnswer";
import { Modal } from "./Modal";
import { Skeleton } from "./Skeleton";

function WeeklyLine({ suggestion }: { suggestion: LearningSuggestion | null }) {
  const [report, setReport] = useState<LearningWeeklyReport | null>(null);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    setError("");
    void api.learningWeeklyReport(undefined, controller.signal).then((data) => {
      if (!controller.signal.aborted) setReport(data);
    }).catch((cause: unknown) => {
      if (!controller.signal.aborted) setError(cause instanceof Error ? cause.message : "请稍后重试");
    });
    return () => controller.abort();
  }, [revision]);

  const stats = report?.stats;
  return (
    <div className="mt-4 border-t border-line pt-4">
      {error ? (
        <div role="alert" className="flex flex-wrap items-center gap-3">
          <p className="min-w-0 break-words text-sm text-negative">周报加载失败，{error}</p>
          <Button variant="secondary" className="!h-11" onClick={() => setRevision((value) => value + 1)}>重试周报</Button>
        </div>
      ) : !stats ? (
        <p role="status" className="text-sm text-muted">正在汇总本周学情…</p>
      ) : !stats.has_records ? (
        <p className="text-sm text-muted">本周还没有学习记录</p>
      ) : (
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="min-w-0 break-words text-sm text-muted">
            本周：学习 <span className="num text-text">{stats.learning_days}</span> 天 · 讲义 <span className="num text-text">{stats.learned_blocks}</span> 块 · 作答 <span className="num text-text">{stats.answered}</span> 次 · 正确率 <span className="num text-text">{stats.accuracy === null ? "暂无" : `${stats.accuracy}%`}</span>
          </p>
          <Button variant="secondary" className="!h-11 shrink-0" onClick={() => setOpen(true)}>查看周报</Button>
        </div>
      )}
      {open && report && (
        <Modal title="学情师周报" onClose={() => setOpen(false)}>
          <MarkdownAnswer content={report.markdown} />
          <div className="mt-6 flex justify-end border-t border-line pt-4">
            <Link
              to={suggestion ? `/learning/${suggestion.subject_id}` : "/subjects"}
              state={suggestion ? { learningSuggestion: suggestion } : undefined}
              onClick={() => setOpen(false)}
              className="button-primary inline-flex min-h-11 items-center justify-center rounded-control px-4 py-2 text-sm font-medium"
            >
              去学习
            </Link>
          </div>
        </Modal>
      )}
    </div>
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
      <WeeklyLine suggestion={suggestion} />
    </section>
  );
}
