import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Flame } from "lucide-react";
import { api } from "../api/client";
import type { KnowledgePoint, KnowledgePrerequisite, MasteryOverview, MasteryWeak } from "../api/types";
import { Button } from "../components/Button";
import { EmptyState } from "../components/EmptyState";
import { PageHeader } from "../components/PageHeader";
import { Skeleton } from "../components/Skeleton";
import { KnowledgeGraphView } from "../components/heatmap/KnowledgeGraphView";
import { KnowledgeStageView } from "../components/heatmap/KnowledgeStageView";
import { MasteryDots } from "../components/heatmap/MasteryDots";
import { MasteryStackedRows } from "../components/heatmap/MasteryStackedRows";
import { MasteryTotals, NextStepStrip, WeakPanel, subjectRowsForFilter } from "../components/heatmap/WeakPanel";

type HeatmapView = "overview" | "graph" | "stages";

/**
 * 掌握热力图（决策 §24）：学科级堆叠条 + 只画「近期有变化」的点阵 + 每学科 ≤3 条真薄弱。
 * 口径全部走六档（旧五级 map 已弃用）；数字来自 /mastery/overview 与 /mastery/weak，不在前端重算。
 */
export function KnowledgeHeatmapPage() {
  const [params, setParams] = useSearchParams();
  const subjectFilter = params.get("subject") ?? "";
  const rawView = params.get("view");
  const view: HeatmapView = rawView === "graph" || rawView === "stages" ? rawView : "overview";
  const [overview, setOverview] = useState<MasteryOverview | null>(null);
  const [weak, setWeak] = useState<MasteryWeak | null>(null);
  const [points, setPoints] = useState<KnowledgePoint[]>([]);
  const [edges, setEdges] = useState<KnowledgePrerequisite[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const [expanded, setExpanded] = useState<string[]>([]);

  useEffect(() => {
    let live = true;
    setLoading(true);
    setError("");
    void Promise.all([api.masteryOverview(), api.masteryWeak(3, true), api.listKnowledgePoints({ limit: 500 }), api.listAllPrerequisites()])
      .then(([nextOverview, nextWeak, nextPoints, nextEdges]) => {
        if (!live) return;
        setOverview(nextOverview);
        setWeak(nextWeak);
        setPoints(nextPoints);
        setEdges(nextEdges);
      })
      .catch((cause: unknown) => { if (live) setError(cause instanceof Error ? cause.message : "数据加载失败，请重试。"); })
      .finally(() => { if (live) setLoading(false); });
    return () => { live = false; };
  }, [retry]);

  const rows = useMemo(() => (overview ? subjectRowsForFilter(overview.subjects, subjectFilter) : []), [overview, subjectFilter]);
  const subjectPoints = useMemo(() => {
    const bySubject = new Map<string, KnowledgePoint[]>();
    for (const point of points) {
      const key = point.subject_id ?? "none";
      const bucket = bySubject.get(key);
      if (bucket) bucket.push(point);
      else bySubject.set(key, [point]);
    }
    return bySubject;
  }, [points]);
  const visiblePoints = useMemo(
    () => (subjectFilter ? subjectPoints.get(subjectFilter) ?? [] : points),
    [subjectFilter, subjectPoints, points],
  );
  const subjectOptions = overview?.subjects.filter((row) => row.total > 0) ?? [];

  function toggle(key: string) {
    setExpanded((old) => (old.includes(key) ? old.filter((item) => item !== key) : [...old, key]));
  }

  return (
    <>
      <PageHeader title="知识地图" description="找薄弱点与前置依赖，决定下一步复习什么" />
      {error ? (
        <div role="alert" className="flex flex-wrap items-center gap-3 rounded-panel border border-line bg-ground px-4 py-3 text-sm text-negative">
          <p className="min-w-0 flex-1 break-words">{error}</p>
          <Button variant="secondary" onClick={() => setRetry((value) => value + 1)}>重试</Button>
        </div>
      ) : loading || !overview ? (
        <div role="status" aria-label="正在加载掌握数据"><Skeleton rows={4} /></div>
      ) : !overview.subjects.some((row) => row.total > 0) ? (
        <EmptyState
          title="还没有知识点"
          description="导入资料并生成知识点后，这里会按学科显示六档掌握分布与依赖路径。"
          action={<Link to="/library" className="inline-flex min-h-11 items-center text-accent underline underline-offset-4">去资料库</Link>}
        />
      ) : (
        <div className="space-y-4">
          {/* 视图切换与学科筛选 */}
          <div className="sticky top-0 z-10 grid grid-cols-3 rounded-panel border border-line bg-surface p-1" role="tablist" aria-label="知识地图视图">
            {([
              { key: "overview", label: "掌握分布" },
              { key: "graph", label: "依赖关系" },
              { key: "stages", label: "六档分栏" },
            ] as const).map((tab) => {
              const active = view === tab.key;
              return (
                <button
                  key={tab.key}
                  type="button"
                  role="tab"
                  aria-selected={active}
                  onClick={() => setParams((old) => {
                    const next = new URLSearchParams(old);
                    if (tab.key === "overview") next.delete("view");
                    else next.set("view", tab.key);
                    return next;
                  }, { replace: true })}
                  className={`min-h-11 rounded-control text-sm transition-colors ${active ? "border-b-2 border-accent bg-ground font-semibold text-accent" : "text-muted hover:text-text"}`}
                >
                  {tab.label}
                </button>
              );
            })}
          </div>

          {/* L1 第一块：学科选择 + 总计 */}
          <section aria-labelledby="mastery-total-title" className="rounded-panel border border-line bg-ground p-4">
            <div className="mb-3 flex min-w-0 flex-wrap items-center gap-2">
              <h2 id="mastery-total-title" className="min-w-0 flex-1 text-sm font-medium text-text">总览</h2>
              <label className="inline-flex items-center gap-1.5 text-[13px] text-muted">
                <span className="sr-only">选择学科</span>
                <select
                  aria-label="选择学科"
                  className="!min-h-9 !py-1 text-[13px]"
                  value={subjectFilter}
                  onChange={(event) => setParams((old) => {
                    const next = new URLSearchParams(old);
                    if (event.target.value) next.set("subject", event.target.value);
                    else next.delete("subject");
                    return next;
                  }, { replace: true })}
                >
                  <option value="">全部学科</option>
                  {subjectOptions.map((row) => (
                    <option key={row.subject_id ?? "none"} value={row.subject_id ?? "none"}>{row.subject_name}</option>
                  ))}
                </select>
              </label>
            </div>
            <MasteryTotals summary={overview.summary} weakPending={weak?.pending_learn_count ?? 0} />
          </section>

          {view === "graph" ? (
            <KnowledgeGraphView points={visiblePoints} edges={edges} />
          ) : view === "stages" ? (
            <KnowledgeStageView points={visiblePoints} />
          ) : (
            <>
              {/* L1 第二块：下一步学这 5 个 */}
              <section aria-labelledby="mastery-next-title" className="rounded-panel border border-line bg-ground p-4">
                <h2 id="mastery-next-title" className="mb-2 flex items-center gap-2 text-sm font-medium text-text">
                  <Flame size={15} aria-hidden="true" className="text-muted" />下一步学这 5 个
                </h2>
                <NextStepStrip points={visiblePoints} />
              </section>

              {/* L1 第三块：学科堆叠条（点击展开点阵） */}
              <section aria-labelledby="mastery-stack-title" className="rounded-panel border border-line bg-ground p-4">
                <h2 id="mastery-stack-title" className="mb-2 text-sm font-medium text-text">各学科掌握分布</h2>
                <MasteryStackedRows
                  rows={rows}
                  expanded={expanded}
                  onToggle={toggle}
                  emptyHint={() => "这门学科还没有知识点，导入资料后会自动生成。"}
                  expandedContent={(row) => <MasteryDots points={subjectPoints.get(row.subject_id ?? "none") ?? []} />}
                />
              </section>

              {/* L2：弱项区（按学科，每学科 ≤3 条） */}
              <section aria-labelledby="mastery-weak-title" className="rounded-panel border border-line bg-ground p-4">
                <h2 id="mastery-weak-title" className="mb-2 text-sm font-medium text-text">薄弱项</h2>
                <WeakPanel groups={weak?.groups ?? []} pendingLearn={weak?.pending_learn_count ?? 0} subjectFilter={subjectFilter} />
              </section>
            </>
          )}
        </div>
      )}
    </>
  );
}

export default KnowledgeHeatmapPage;
