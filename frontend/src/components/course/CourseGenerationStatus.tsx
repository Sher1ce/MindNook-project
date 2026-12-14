import { useRef, useState } from "react";
import { api, ApiError } from "../../api/client";
import type { GenerationCounts, GenerationStatus, LessonGeneration } from "../../api/types";
import { courseErrorMessage, generationStatuses, generationStatusMeta } from "../../utils/courses";
import { Badge } from "../Badge";
import { Button } from "../Button";
import { ProgressBar } from "../ProgressBar";

export function GenerationBadge({ status = "pending" }: { status?: GenerationStatus }) {
  const meta = generationStatusMeta[status];
  return <Badge tone={meta.tone}>{meta.label}</Badge>;
}

export function CourseGenerationProgress({ counts, total, compact = false }: {
  counts?: GenerationCounts;
  total: number;
  compact?: boolean;
}) {
  if (!counts) return <p className="text-[13px] text-muted">讲义进度待查询</p>;
  const percent = total ? Math.round(counts.ready / total * 100) : 0;
  return (
    <div className="min-w-0 space-y-2">
      <p className="num text-[13px] text-text">讲义已就绪 {counts.ready} / {total} 节</p>
      <ProgressBar value={percent} label="讲义生成进度" className="[&>div]:motion-reduce:transition-none" />
      <ul className="flex flex-wrap gap-x-3 gap-y-1 text-[13px] text-muted" aria-label="讲义生成状态">
        {generationStatuses.filter(status => !compact || counts[status] > 0).map(status => (
          <li key={status} className={status === "failed" && counts.failed ? "num text-negative" : "num"}>
            {generationStatusMeta[status].label} {counts[status]}
          </li>
        ))}
      </ul>
    </div>
  );
}

export function GenerationQuery({ error, onRefresh }: { error?: string; onRefresh: () => void }) {
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
      {error && <p role="status" className="min-w-0 break-words text-[13px] text-negative">{error}</p>}
      <Button variant="ghost" onClick={onRefresh}>查询生成状态</Button>
    </div>
  );
}

export function LessonGenerationRetry({ courseId, generation, onRefresh }: {
  courseId: string;
  generation: LessonGeneration;
  onRefresh: (minVersion?: number) => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [retried, setRetried] = useState(false);
  const inFlight = useRef(false);

  async function retry() {
    if (inFlight.current || retried) return;
    inFlight.current = true;
    setBusy(true);
    setError("");
    try {
      const retry = await api.retryLessonGeneration(courseId, generation.lesson_id, generation.attempt);
      setRetried(true);
      onRefresh(retry.generation_version);
    } catch (cause) {
      setError(cause instanceof ApiError && cause.status === 409
        ? "课时状态已更新，正在查询最新状态。"
        : courseErrorMessage(cause, "重试结果待确认，可查询最新状态。"));
      onRefresh();
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  }

  if (generation.status !== "failed") return null;
  return (
    <div className="space-y-2">
      <p className="break-words text-[13px] text-negative">{generation.error?.message ?? "本节讲义生成失败。"}</p>
      {generation.retryable && <Button variant="secondary" busy={busy} disabled={retried} onClick={() => void retry()}>
        {retried ? "重试已提交" : "重试本节生成"}
      </Button>}
      {error && <p role="status" className="break-words text-[13px] text-negative">{error}</p>}
    </div>
  );
}
