import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { TodaySummary } from "../api/types";
import { Button } from "./Button";
import { Card } from "./Card";
import { Skeleton } from "./Skeleton";

export function TodayTasksCard() {
  const [data, setData] = useState<TodaySummary | null>(null);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    let active = true;
    setError("");
    void api.today().then((summary) => { if (active) setData(summary); })
      .catch((cause: unknown) => { if (active) setError(cause instanceof Error ? cause.message : "请稍后重试"); });
    return () => { active = false; };
  }, [revision]);
  return <Card className="mb-6">
    <section aria-labelledby="today-tasks-title">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h2 id="today-tasks-title" className="text-lg font-semibold">今日任务</h2>
        {data && data.total > 0 && <Link to="/today" className="button-primary inline-flex min-h-11 items-center rounded-control px-4 py-2 text-sm font-medium">开始</Link>}
      </div>
      {error ? <div role="alert" className="mt-4 flex flex-wrap items-center gap-3"><p className="text-sm">今日任务加载失败，{error}</p><Button variant="secondary" onClick={() => setRevision((value) => value + 1)}>重试</Button></div>
        : !data ? <div role="status" aria-label="正在加载今日任务" className="mt-4"><Skeleton rows={1} /></div>
        : <div aria-live="polite" className="mt-4 space-y-3">
          <p className="text-base">{data.total > 0 ? `共 ${data.total} 项，预计 ${data.estimated_minutes} 分钟` : data.completed ? "今日任务已全部完成" : "今天没有到期任务"}</p>
          <dl className="flex flex-wrap gap-x-6 gap-y-2 text-sm">
            {([["错题复习", data.reviews], ["单词练习", data.words], ["薄弱知识点", data.knowledge_points]] as const).map(([label, category]) => <div key={label} className="flex gap-2"><dt className="text-muted">{label}</dt><dd className="num font-medium">{category.count}</dd></div>)}
          </dl>
          {data.total === 0 && <p className="text-sm text-muted">{data.completed ? "今天辛苦了，明天继续。" : "可以按自己的节奏学习，或添加想复习的内容。"}</p>}
        </div>}
    </section>
  </Card>;
}
