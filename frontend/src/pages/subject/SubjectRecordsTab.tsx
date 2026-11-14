// Domain: assets - subject detail views and resource state.
import { Button } from "../../components/Button";
import { EmptyState } from "../../components/EmptyState";
import { ResourceState } from "./ResourceState";
import type { SubjectData } from "./useSubjectData";
import { Link, useNavigate } from "react-router-dom";
import { Download, PlayCircle, Clock3 } from "lucide-react";
import { Badge } from "../../components/Badge";
import { DailyInsightCard, WeeklyInsightCard } from "../../components/learning/InsightsCards";
import { LearningNoteSources } from "../../components/LearningNoteSources";
import { formatLearningTime, learningEventLabel, learningEventSummary, learningEventTone, LEARNING_EVENT_LABELS } from "../../utils/learning";

type Props = {
  events: SubjectData["events"];
  dailyInsight: SubjectData["dailyInsight"];
  weeklyInsight: SubjectData["weeklyInsight"];
  eventRange: SubjectData["eventRange"];
  setEventRange: SubjectData["setEventRange"];
  eventKinds: SubjectData["eventKinds"];
  setEventKinds: SubjectData["setEventKinds"];
  eventQuery: SubjectData["eventQuery"];
  setEventQuery: SubjectData["setEventQuery"];
  subjectId: string; setReportOpen: (value: boolean) => void;
};

export function SubjectRecordsTab({ events, dailyInsight, weeklyInsight, eventRange, setEventRange, eventKinds, setEventKinds, eventQuery, setEventQuery, subjectId, setReportOpen }: Props) {
  const navigate = useNavigate();
  return (
    <section id="subject-records" aria-label="学习记录">
      <div className="mb-4 flex flex-wrap items-end justify-between gap-2">
        <div className="min-w-0">
          <h2 className="text-lg font-medium">学习档案</h2>
          <p className="mt-1 text-[13px] text-muted">
            今日学情、本周节奏与可筛选的学习事件。
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button
            className="min-h-11"
            variant="ghost"
            disabled={events.loading}
            onClick={() => {
              void events.reload();
              dailyInsight.reload();
              weeklyInsight.reload();
            }}
          >
            刷新记录
          </Button>
          <Button className="min-h-11" variant="secondary" onClick={() => setReportOpen(true)}>
            <Download size={16} aria-hidden="true" />
            导出学习报告
          </Button>
        </div>
      </div>

      <div className="mb-6 grid items-stretch gap-4 sm:grid-cols-2">
        <DailyInsightCard
          data={dailyInsight.data}
          loading={dailyInsight.loading}
          error={dailyInsight.error}
          onRetry={dailyInsight.reload}
          onStart={() => navigate(`/learning/${encodeURIComponent(subjectId)}`)}
        />
        <WeeklyInsightCard
          data={weeklyInsight.data}
          loading={weeklyInsight.loading}
          error={weeklyInsight.error}
          onRetry={weeklyInsight.reload}
        />
      </div>

      <div className="mb-4 min-w-0">
        <h3 className="text-base font-medium text-text">学习事件</h3>
        <p className="mt-1 text-[13px] text-muted">
          按时间倒序排列，保留讲义、练习、笔记与小结的原始记录。
        </p>
      </div>

      <div className="mb-4 space-y-4 rounded-panel border border-line bg-ground p-4" role="search" aria-label="筛选学习记录">
        <div className="flex flex-wrap items-end gap-4">
          <label className="flex flex-col gap-2 text-sm text-muted">
            时间范围（北京时间）
            <select aria-label="记录时间范围" value={eventRange} onChange={event => setEventRange(event.target.value)} className="min-h-11 rounded-control border border-control bg-ground px-3 text-base text-text">
              <option value="1">今天</option><option value="7">近 7 天</option><option value="30">近 30 天</option><option value="all">全部</option>
            </select>
          </label>
          <label className="flex min-w-0 flex-1 basis-48 flex-col gap-2 text-sm text-muted">
            关键词
            <input type="search" aria-label="记录关键词" value={eventQuery} onChange={event => setEventQuery(event.target.value)} placeholder="搜索笔记、小结或作答内容" className="min-h-11 w-full min-w-0 rounded-control border border-control bg-ground px-3 text-base text-text" />
          </label>
        </div>
        <fieldset>
          <legend className="mb-2 text-sm text-muted">记录类型（可多选，未选时显示全部）</legend>
          <div className="flex flex-wrap gap-x-4 gap-y-2">
            {Object.entries(LEARNING_EVENT_LABELS).map(([kind, label]) => <label key={kind} className="flex min-h-11 cursor-pointer items-center gap-2 text-sm text-text">
              <input type="checkbox" checked={eventKinds.includes(kind)} className="h-4 w-4 accent-accent"
                onChange={event => setEventKinds(previous => event.target.checked ? [...previous, kind] : previous.filter(value => value !== kind))} />{label}
            </label>)}
          </div>
        </fieldset>
        <p role="status" className="text-sm text-muted">{events.loading ? "正在筛选…" : events.error ? "筛选失败，请重试" : `共 ${events.data?.total ?? 0} 条记录，显示最近 ${events.data?.items.length ?? 0} 条`}</p>
      </div>

      <ResourceState {...events}>
        {!events.data?.items.length ? (
          <EmptyState
            title="没有符合条件的学习记录"
            description="可调整时间、类型或关键词，开始学习后的新记录也会出现在这里。"
            action={
              <Link
                to={`/learning/${encodeURIComponent(subjectId)}`}
                className="button-secondary inline-flex min-h-11 items-center justify-center gap-2 rounded-control px-4 text-sm font-medium"
              >
                <PlayCircle size={16} aria-hidden="true" />
                开始学习
              </Link>
            }
          />
        ) : (
          <ol className="relative ml-2 border-l border-line">
            {events.data.items.map((event) => {
              const tone = learningEventTone(event);
              return (
                <li key={event.id} className="relative pb-6 pl-5 last:pb-0">
                  <span
                    aria-hidden="true"
                    className={`absolute -left-[5px] top-1.5 h-2 w-2 rounded-full ${
                      tone === "positive"
                        ? "bg-positive"
                        : tone === "negative"
                          ? "bg-negative"
                          : tone === "warning"
                            ? "bg-warning"
                            : "bg-accent"
                    }`}
                  />
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge tone={tone}>{learningEventLabel(event.kind)}</Badge>
                    <time className="num text-[13px] text-muted" dateTime={event.created_at}>
                      {formatLearningTime(event.created_at)}
                    </time>
                    {typeof event.duration_ms === "number" && event.duration_ms > 0 && (
                      <span className="flex items-center gap-1 text-[13px] text-muted">
                        <Clock3 size={12} aria-hidden="true" />
                        {Math.max(1, Math.round(event.duration_ms / 1000))} 秒
                      </span>
                    )}
                    {typeof event.score === "number" && (
                      <span className="num text-[13px] text-muted">得分 {event.score}</span>
                    )}
                  </div>
                  <p className="mt-1.5 break-words text-sm leading-6 text-text">
                    {learningEventSummary(event)}
                  </p>
                  <LearningNoteSources event={event} />
                </li>
              );
            })}
          </ol>
        )}
      </ResourceState>
    </section>
  );
}
