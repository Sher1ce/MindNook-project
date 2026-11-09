import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import {
  Activity,
  AlertCircle,
  BookOpenCheck,
  CalendarDays,
  CheckCircle2,
  Clock3,
  Lightbulb,
  RefreshCw,
  Target,
  TrendingUp,
} from "lucide-react";
import { api } from "../../api/client";
import type {
  LearningDailyInsight,
  LearningWeeklyInsight,
  LearningWeakPoint,
} from "../../api/types";
import { Badge } from "../Badge";
import { Button } from "../Button";
import { Card } from "../Card";
import { Skeleton } from "../Skeleton";

interface InsightQuery<T> {
  data: T | null;
  loading: boolean;
  error: string;
  reload: () => void;
}

function messageOf(cause: unknown, fallback: string): string {
  return cause instanceof Error && cause.message ? cause.message : fallback;
}

/** 学情接口与学习主流程解耦：失败只影响当前卡片，不阻塞讲义与记录。 */
function useInsight<T>(
  subjectId: string,
  load: (id: string) => Promise<T>,
): InsightQuery<T> {
  const [data, setData] = useState<T | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [version, setVersion] = useState(0);
  const generation = useRef(0);
  const reload = useCallback(() => setVersion((value) => value + 1), []);

  useEffect(() => {
    const current = ++generation.current;
    let live = true;
    setData(null);
    setLoading(true);
    setError("");
    load(subjectId)
      .then((result) => {
        if (live && current === generation.current) setData(result);
      })
      .catch((cause: unknown) => {
        if (!live || current !== generation.current) return;
        setError(messageOf(cause, "学情加载失败，请稍后重试。"));
      })
      .finally(() => {
        if (live && current === generation.current) setLoading(false);
      });
    return () => {
      live = false;
      generation.current += 1;
    };
  }, [subjectId, load, version]);

  return { data, loading, error, reload };
}

export function useDailyInsight(subjectId: string): InsightQuery<LearningDailyInsight> {
  return useInsight(subjectId, api.learningDailyInsight);
}

export function useWeeklyInsight(subjectId: string): InsightQuery<LearningWeeklyInsight> {
  return useInsight(subjectId, api.learningWeeklyInsight);
}

function formatDay(value: string | undefined): string {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value ?? "");
  if (!match) return "今日";
  return `${Number(match[2])} 月 ${Number(match[3])} 日`;
}

function accuracy(part: number, total: number): string {
  if (!Number.isFinite(part) || !Number.isFinite(total) || total <= 0) return "—";
  return `${Math.round((part / total) * 100)}%`;
}

function safeNumber(value: number): number {
  return Number.isFinite(value) ? value : 0;
}

function InsightHeader({
  title,
  subtitle,
  icon,
  badge,
}: {
  title: string;
  subtitle: string;
  icon: ReactNode;
  badge: string;
}) {
  return (
    <div className="flex min-w-0 flex-wrap items-start justify-between gap-3">
      <div className="flex min-w-0 items-start gap-2.5">
        <span
          aria-hidden="true"
          className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-control bg-surface text-accent"
        >
          {icon}
        </span>
        <div className="min-w-0">
          <h2 className="break-words text-lg font-medium text-text">{title}</h2>
          <p className="mt-0.5 break-words text-[12px] leading-5 text-muted">{subtitle}</p>
        </div>
      </div>
      <Badge>{badge}</Badge>
    </div>
  );
}

function InsightMetric({
  label,
  value,
  unit,
  tone = "text-text",
}: {
  label: string;
  value: number | string;
  unit?: string;
  tone?: string;
}) {
  return (
    <div className="min-w-0 rounded-row bg-surface px-3 py-3">
      <dt className="text-[12px] text-muted">{label}</dt>
      <dd className={`num mt-1 break-words text-2xl leading-tight ${tone}`}>
        {value}
        {unit && <span className="ml-0.5 text-[11px] font-normal text-muted">{unit}</span>}
      </dd>
    </div>
  );
}

function WeakPoints({ points }: { points: LearningWeakPoint[] }) {
  const items = Array.isArray(points) ? points.filter((point) => point && point.name) : [];
  if (!items.length) return null;
  return (
    <div className="mt-3 flex min-w-0 flex-wrap items-center gap-1.5">
      <span className="flex shrink-0 items-center gap-1 text-[12px] text-muted">
        <Target size={12} aria-hidden="true" />
        待巩固
      </span>
      {items.slice(0, 3).map((point) => (
        <Badge key={point.knowledge_point_id || point.name} tone="warning">
          {point.name}
          {point.wrong > 0 ? ` · 错 ${point.wrong}` : ""}
        </Badge>
      ))}
    </div>
  );
}

function InsightSuggestion({ text }: { text: string }) {
  if (!text.trim()) return null;
  return (
    <div className="mt-3 flex min-w-0 items-start gap-2 rounded-row bg-surface px-3 py-2.5">
      <Lightbulb size={15} aria-hidden="true" className="mt-0.5 shrink-0 text-warning" />
      <p className="min-w-0 break-words text-[13px] leading-5 text-muted">{text}</p>
    </div>
  );
}

function InsightError({
  title,
  message,
  onRetry,
}: {
  title: string;
  message: string;
  onRetry: () => void;
}) {
  return (
    <>
      <div className="flex items-start gap-2.5">
        <AlertCircle size={18} aria-hidden="true" className="mt-0.5 shrink-0 text-negative" />
        <div className="min-w-0">
          <h2 className="text-lg font-medium text-text">{title}</h2>
          <p className="mt-1 break-words text-[13px] leading-6 text-muted">{message}</p>
        </div>
      </div>
      <Button className="mt-4 min-h-11" variant="secondary" onClick={onRetry}>
        <RefreshCw size={15} aria-hidden="true" />
        重新加载
      </Button>
    </>
  );
}

function InsightLoading({ title, label }: { title: string; label: string }) {
  return (
    <>
      <h2 className="text-lg font-medium text-text">{title}</h2>
      <Skeleton className="mt-4" rows={2} rowClassName="h-16" label={label} />
    </>
  );
}

export function DailyInsightCard({
  data,
  loading,
  error,
  onRetry,
  onStart,
  className = "",
}: {
  data: LearningDailyInsight | null;
  loading: boolean;
  error: string;
  onRetry: () => void;
  onStart?: () => void;
  className?: string;
}) {
  if (loading) {
    return (
      <Card className={`min-w-0 ${className}`}>
        <InsightLoading title="今日学情" label="正在加载今日学情" />
      </Card>
    );
  }
  if (error || !data) {
    return (
      <Card className={`min-w-0 ${className}`}>
        <InsightError
          title="今日学情"
          message={error || "学情数据暂时不可用，稍后再试试。"}
          onRetry={onRetry}
        />
      </Card>
    );
  }

  const learned = safeNumber(data.learned_blocks);
  const answered = safeNumber(data.answered);
  const correct = safeNumber(data.correct);
  const duration = safeNumber(data.duration_minutes);
  const empty = learned === 0 && answered === 0 && correct === 0;

  return (
    <Card className={`min-w-0 ${className}`}>
      <InsightHeader
        title="今日学情"
        subtitle="今天的学习反馈与下一步"
        icon={<Activity size={16} />}
        badge={formatDay(data.date)}
      />

      {empty ? (
        <div className="mt-4 flex min-w-0 items-start gap-3 rounded-row bg-surface px-4 py-5">
          <BookOpenCheck size={22} aria-hidden="true" className="mt-0.5 shrink-0 text-muted" />
          <div className="min-w-0">
            <p className="text-sm font-medium text-text">今天还没有学习记录</p>
            <p className="mt-1 break-words text-[13px] leading-6 text-muted">
              {data.summary || "学完一个讲义块、提交一道练习后，今天的学习轨迹会出现在这里。"}
            </p>
            {data.suggestion && (
              <p className="mt-2 flex min-w-0 items-start gap-1.5 break-words text-[13px] leading-5 text-muted">
                <Lightbulb size={13} aria-hidden="true" className="mt-0.5 shrink-0 text-warning" />
                {data.suggestion}
              </p>
            )}
            {onStart && (
              <Button className="mt-3 min-h-11" onClick={onStart}>
                开始学习
              </Button>
            )}
          </div>
        </div>
      ) : (
        <>
          <dl className="mt-4 grid grid-cols-2 gap-2 sm:grid-cols-4">
            <InsightMetric label="讲义块" value={learned} unit="块" />
            <InsightMetric label="作答" value={answered} unit="题" />
            <InsightMetric
              label="答对"
              value={correct}
              unit={answered ? `/ ${answered}` : "题"}
              tone={correct > 0 ? "text-positive" : "text-text"}
            />
            <InsightMetric
              label="正确率"
              value={accuracy(correct, answered)}
              tone={answered > 0 ? "text-text" : "text-muted"}
            />
          </dl>
          <p className="mt-4 break-words text-sm leading-6 text-text">
            {data.summary || "今天的学习记录已经汇总。"}
          </p>
          {duration > 0 && (
            <p className="num mt-1.5 flex items-center gap-1 text-[12px] text-muted">
              <Clock3 size={12} aria-hidden="true" />
              学习约 {Number.isInteger(duration) ? duration : duration.toFixed(1)} 分钟
            </p>
          )}
          <WeakPoints points={data.weak_points} />
          <InsightSuggestion text={data.suggestion} />
        </>
      )}
    </Card>
  );
}

export function WeeklyInsightCard({
  data,
  loading,
  error,
  onRetry,
  className = "",
}: {
  data: LearningWeeklyInsight | null;
  loading: boolean;
  error: string;
  onRetry: () => void;
  className?: string;
}) {
  if (loading) {
    return (
      <Card className={`min-w-0 ${className}`}>
        <InsightLoading title="本周概览" label="正在加载本周概览" />
      </Card>
    );
  }
  if (error || !data) {
    return (
      <Card className={`min-w-0 ${className}`}>
        <InsightError
          title="本周概览"
          message={error || "本周学情暂时不可用，稍后再试试。"}
          onRetry={onRetry}
        />
      </Card>
    );
  }

  const days = safeNumber(data.days_active);
  const events = safeNumber(data.events);
  const rate = Number.isFinite(data.accuracy) ? data.accuracy : 0;
  const empty = days === 0 && events === 0;

  return (
    <Card className={`min-w-0 ${className}`}>
      <InsightHeader
        title="本周概览"
        subtitle="近 7 天的节奏与正确率"
        icon={<CalendarDays size={16} />}
        badge="近 7 天"
      />

      {empty ? (
        <div className="mt-4 flex min-w-0 items-start gap-3 rounded-row bg-surface px-4 py-5">
          <TrendingUp size={22} aria-hidden="true" className="mt-0.5 shrink-0 text-muted" />
          <div className="min-w-0">
            <p className="text-sm font-medium text-text">这一周还没有学习记录</p>
            <p className="mt-1 break-words text-[13px] leading-6 text-muted">
              {data.summary || "完成一次完整学习后，这里会出现本周的节奏和正确率。"}
            </p>
            {data.suggestion && (
              <p className="mt-2 flex min-w-0 items-start gap-1.5 break-words text-[13px] leading-5 text-muted">
                <Lightbulb size={13} aria-hidden="true" className="mt-0.5 shrink-0 text-warning" />
                {data.suggestion}
              </p>
            )}
          </div>
        </div>
      ) : (
        <>
          <dl className="mt-4 grid grid-cols-3 gap-2">
            <InsightMetric label="学习天数" value={days} unit="天" />
            <InsightMetric label="学习记录" value={events} unit="条" />
            <InsightMetric
              label="正确率"
              value={events > 0 ? `${Math.round(rate * 100)}%` : "—"}
              tone={rate > 0 ? "text-text" : "text-muted"}
            />
          </dl>
          <p className="mt-4 break-words text-sm leading-6 text-text">
            {data.summary || "本周的学习记录已经汇总。"}
          </p>
          {rate >= 0.8 && events > 0 && (
            <p className="mt-1.5 flex items-center gap-1 text-[12px] text-positive">
              <CheckCircle2 size={12} aria-hidden="true" />
              本周正确率稳定
            </p>
          )}
          <WeakPoints points={data.weak_points} />
          <InsightSuggestion text={data.suggestion} />
        </>
      )}
    </Card>
  );
}
