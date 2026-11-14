// Domain: 教 (learning).
import { Link } from "react-router-dom";
import { api, generateLessonBlocks } from "../../api/client";
import { Button } from "../../components/Button";
import { EmptyState } from "../../components/EmptyState";
import { Skeleton } from "../../components/Skeleton";
import { Breadcrumb } from "./Breadcrumb";
import type { LearningSessionController } from "./useLearningSession";

type LearningEmptyStateProps = Pick<LearningSessionController,
  | "subjectId"
  | "subjectName"
  | "loading"
  | "error"
  | "emptyKind"
  | "emptyCourse"
  | "generating"
  | "setGenerating"
  | "setReloadKey"
  | "notify"
>;

export function LearningEmptyState({
  subjectId, subjectName, loading, error, emptyKind, emptyCourse, generating, setGenerating, setReloadKey, notify,
}: LearningEmptyStateProps) {
  if (loading) {
    return (
      <div className="min-w-0">
        <Breadcrumb subjectId={subjectId} subjectName={subjectName} />
        <div role="status" aria-label="正在加载学习页" className="animate-fade-up">
          <span className="sr-only">正在加载学习页</span>
          <div aria-hidden="true" className="h-4 w-40 animate-pulse rounded bg-surface" />
          <div aria-hidden="true" className="mt-3 h-8 w-80 max-w-full animate-pulse rounded bg-surface" />
          <div aria-hidden="true" className="mt-6 h-20 animate-pulse rounded-panel bg-surface" />
          <div className="mt-6 grid gap-6 xl:grid-cols-[minmax(0,1fr)_320px]">
            <Skeleton rows={3} rowClassName="h-56" label="正在加载讲义" />
            <Skeleton rows={2} rowClassName="h-36" label="正在加载助教信息" />
          </div>
        </div>
      </div>
    );
  }

  if (error) {
    return (
      <div className="min-w-0">
        <Breadcrumb subjectId={subjectId} subjectName={subjectName} />
        <EmptyState
          title="学习页加载失败"
          description={error}
          action={(
            <div className="flex flex-wrap items-center justify-center gap-2">
              <Button className="min-h-11" onClick={() => setReloadKey((value) => value + 1)}>
                重试
              </Button>
              <Link
                to={`/subjects/${encodeURIComponent(subjectId)}`}
                className="button-secondary inline-flex h-9 items-center justify-center rounded-control px-4 text-sm font-medium text-text"
              >
                返回学科
              </Link>
            </div>
          )}
        />
      </div>
    );
  }

  return (
      <div className="min-w-0">
        <Breadcrumb subjectId={subjectId} subjectName={subjectName} />
        <h1 className="mt-2 text-2xl font-normal text-text">
          {emptyKind === "no-content" ? "生成讲义，开始这一节" : "开始学习"}
        </h1>
        <p className="mt-1 text-sm text-muted">{subjectName} · 学习</p>
        <EmptyState
          title={emptyKind === "no-content" ? "课程还没有讲义" : "还没有可学习的课程"}
          description={
            emptyKind === "no-content"
              ? "课程已经生成，但还没有可以逐块学习的讲义。可以先去课程页查看，或重新生成课程。"
              : "先去课程页生成课程，再回来开始学习。课程生成后，这里会按「讲义 → 练习 → 反馈」带你往下走。"
          }
          action={(
            <div className="flex flex-wrap items-center justify-center gap-2">
              {emptyKind === "no-content" && emptyCourse && (
                <Button
                  className="min-h-9"
                  busy={generating}
                  onClick={async () => {
                    setGenerating(true);
                    try {
                      const detail = await api.course(emptyCourse.id);
                      const first = detail.lessons?.[0];
                      if (!first) {
                        notify("这门课还没有课时，请先去课程页生成课程", "error");
                        return;
                      }
                      await generateLessonBlocks(emptyCourse.id, first.id);
                      notify("讲义已生成，正在加载", "success");
                      setReloadKey((value) => value + 1);
                    } catch (error) {
                      notify(error instanceof Error ? error.message : "生成讲义失败", "error");
                    } finally {
                      setGenerating(false);
                    }
                  }}
                >
                  {generating ? "生成中…" : "生成讲义"}
                </Button>
              )}
              <Link
                to="/courses"
                className="button-secondary inline-flex h-9 items-center justify-center rounded-control px-4 text-sm font-medium text-text"
              >
                去课程页
              </Link>
              {emptyCourse && (
                <Link
                  to={`/courses/${encodeURIComponent(emptyCourse.id)}`}
                  className="button-secondary inline-flex h-9 items-center justify-center rounded-control px-4 text-sm font-medium text-text"
                >
                  查看当前课程
                </Link>
              )}
              <Link
                to={`/subjects/${encodeURIComponent(subjectId)}`}
                className="button-secondary inline-flex h-9 items-center justify-center rounded-control px-4 text-sm font-medium text-text"
              >
                查看学科
              </Link>
            </div>
          )}
        />
      </div>
  );
}
