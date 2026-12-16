import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Map as MapIcon } from "lucide-react";
import { api } from "../api/client";
import type { KnowledgePoint, KnowledgePrerequisite, MasteryOverview, MasteryWeak } from "../api/types";
import { Button } from "../components/Button";
import { PageHeader } from "../components/PageHeader";
import { DomainSubNav, PRACTICE_NAV } from "../components/DomainSubNav";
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
  const hasUnassignedOption = subjectPoints.has("none") && !subjectOptions.some((row) => row.subject_id === null);

  function toggle(key: string) {
    setExpanded((old) => (old.includes(key) ? old.filter((item) => item !== key) : [...old, key]));
  }

  return (
    <>
      <DomainSubNav label="练习与记忆导航" items={PRACTICE_NAV} />
      <PageHeader title="知识地图" secondaryActions={<Link to="/knowledge"
        className="inline-flex min-h-11 items-center text-sm font-medium text-accent">管理知识点</Link>} />
      {error ? (
        <div role="alert" className="flex flex-wrap items-center gap-3 border-t border-line py-3 text-sm text-negative">
          <p className="min-w-0 flex-1 break-words">{error}</p>
          <Button variant="secondary" onClick={() => setRetry((value) => value + 1)}>重试</Button>
        </div>
      ) : loading || !overview ? (
        <div role="status" aria-label="正在加载掌握数据"><Skeleton rows={4} /></div>
      ) : points.length === 0 && subjectOptions.length === 0 ? (
        <section className="flex items-start gap-3 border-t border-line py-6">
          <MapIcon size={20} aria-hidden="true" className="mt-0.5 shrink-0 text-muted" />
          <div>
            <h2 className="text-base font-semibold text-text">还没有知识点</h2>
            <p className="mt-1 text-sm text-muted">导入资料并生成知识点后，这里会按学科显示六档掌握分布与依赖路径。</p>
            <Link to="/library" className="inline-flex min-h-11 items-center text-sm font-medium text-accent underline underline-offset-4">去资料库</Link>
          </div>
        </section>
      ) : (
        <div className="min-w-0">
          <div className="flex flex-col gap-2 border-b border-rule bg-canvas pb-3 sm:flex-row sm:items-center sm:justify-between md:sticky md:top-0 md:z-10">
            <div className="segmented-track min-w-0" role="tablist" aria-label="知识地图视图">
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
                    id={`mastery-tab-${tab.key}`}
                    aria-selected={active}
                    aria-controls="mastery-view"
                    onClick={() => setParams((old) => {
                      const next = new URLSearchParams(old);
                      if (tab.key === "overview") next.delete("view");
                      else next.set("view", tab.key);
                      return next;
                    }, { replace: true })}
                    className="segmented-tab inline-flex h-8 items-center px-3 text-[13px] font-medium"
                  >
                    {tab.label}
                  </button>
                );
              })}
            </div>
            <select
              aria-label="选择学科"
              className="w-full min-w-0 sm:w-44 sm:!min-h-9 sm:!py-1"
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
              {hasUnassignedOption && <option value="none">未归属学科</option>}
            </select>
          </div>

          <section aria-labelledby="mastery-total-title" className="border-b border-line py-4">
            <h2 id="mastery-total-title" className="mb-2 text-sm font-semibold text-text">总览{subjectFilter && <span className="ml-2 font-normal text-muted">全部学科</span>}</h2>
            <MasteryTotals summary={overview.summary} weakPending={weak?.pending_learn_count ?? 0} />
            {points.length >= 500 && (
              <p role="status" className="mt-3 rounded-row border border-rule bg-right-pane px-3 py-2 text-xs text-muted">
                当前图谱/明细按单次上限加载前 500 个知识点；如需按页查看全部知识点，请前往{" "}
                <Link to="/knowledge" className="font-medium text-accent underline">管理知识点</Link>。
              </p>
            )}
          </section>

          <div id="mastery-view" role="tabpanel" aria-labelledby={`mastery-tab-${view}`} className="min-w-0 pt-4">
            {view === "graph" ? (
              <KnowledgeGraphView points={visiblePoints} edges={edges} />
            ) : view === "stages" ? (
              <KnowledgeStageView points={visiblePoints} />
            ) : (
              <>
                <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
                  <section aria-labelledby="mastery-stack-title" className="min-w-0">
                    <h2 id="mastery-stack-title" className="mb-2 text-base font-semibold text-text">各学科掌握分布</h2>
                    <MasteryStackedRows
                      rows={rows}
                      expanded={expanded}
                      onToggle={toggle}
                      emptyHint={() => "这门学科还没有知识点。"}
                      rowAction={row => row.subject_id && !row.total
                        ? <Link to={`/subjects/${encodeURIComponent(row.subject_id)}`} className="inline-flex min-h-11 items-center px-3 text-sm text-accent">学科设置</Link>
                        : <Link to={`/knowledge?subject=${encodeURIComponent(row.subject_id ?? "none")}`}
                          aria-label={`管理${row.subject_name}知识点`}
                          className="inline-flex min-h-11 items-center px-3 text-sm text-accent">管理知识点</Link>}
                      expandedContent={(row) => <MasteryDots points={subjectPoints.get(row.subject_id ?? "none") ?? []} />}
                    />
                  </section>
                  <section aria-labelledby="mastery-next-title" className="min-w-0 border-t border-line pt-4 xl:border-l xl:border-t-0 xl:pl-4 xl:pt-0">
                    <h2 id="mastery-next-title" className="mb-2 text-base font-semibold text-text">下一步学这 5 个</h2>
                    <NextStepStrip points={visiblePoints} />
                  </section>
                </div>
                <section aria-labelledby="mastery-weak-title" className="mt-4 border-t border-line pt-4">
                  <h2 id="mastery-weak-title" className="mb-2 text-base font-semibold text-text">薄弱项</h2>
                  <WeakPanel groups={weak?.groups ?? []} pendingLearn={weak?.pending_learn_count ?? 0} subjectFilter={subjectFilter} />
                </section>
              </>
            )}
          </div>
        </div>
      )}
    </>
  );
}

export default KnowledgeHeatmapPage;
