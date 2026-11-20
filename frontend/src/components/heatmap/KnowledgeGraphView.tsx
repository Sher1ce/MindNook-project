import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { CheckCircle2, Lock, Sparkles } from "lucide-react";
import { knowledgeApi } from "../../api/client";
import type { KnowledgeLearningPath, KnowledgePathRecommendation, KnowledgePoint, KnowledgePrerequisite } from "../../api/types";
import { EmptyState } from "../EmptyState";
import { MasteryBadge } from "../MasteryStatusBadge";

const MET_STAGES = new Set(["能独立做", "熟练稳定", "能讲明白"]);
type NodeStatus = "all" | "ready" | "blocked" | "met";

interface LayeredNode {
  point: KnowledgePoint;
  layer: number;
  status: "ready" | "blocked" | "met";
  unmetPrereqs: KnowledgePoint[];
  metPrereqs: KnowledgePoint[];
}

function buildLayers(points: KnowledgePoint[], edges: KnowledgePrerequisite[]): LayeredNode[] {
  const byId = new Map(points.map((p) => [p.id, p]));
  const prereqsByPoint = new Map<string, string[]>();
  for (const edge of edges) {
    if (!byId.has(edge.point_id) || !byId.has(edge.prerequisite_id)) continue;
    const list = prereqsByPoint.get(edge.point_id) ?? [];
    list.push(edge.prerequisite_id);
    prereqsByPoint.set(edge.point_id, list);
  }

  const depthCache = new Map<string, number>();
  function depthOf(id: string, visiting: Set<string>): number {
    if (depthCache.has(id)) return depthCache.get(id)!;
    if (visiting.has(id)) return 0;
    visiting.add(id);
    const parents = prereqsByPoint.get(id) ?? [];
    const depth = parents.length ? Math.max(...parents.map((pid) => depthOf(pid, visiting) + 1)) : 0;
    visiting.delete(id);
    depthCache.set(id, depth);
    return depth;
  }

  return points.map((point) => {
    const stage = point.understanding_status ?? "未接触";
    const prereqIds = prereqsByPoint.get(point.id) ?? [];
    const prereqPoints = prereqIds.map((pid) => byId.get(pid)).filter((p): p is KnowledgePoint => Boolean(p));
    const unmetPrereqs = prereqPoints.filter((p) => !MET_STAGES.has(p.understanding_status ?? "未接触"));
    const metPrereqs = prereqPoints.filter((p) => MET_STAGES.has(p.understanding_status ?? "未接触"));
    const status: LayeredNode["status"] = MET_STAGES.has(stage)
      ? "met"
      : unmetPrereqs.length > 0
        ? "blocked"
        : "ready";
    return { point, layer: depthOf(point.id, new Set()), status, unmetPrereqs, metPrereqs };
  });
}

/** 知识地图视图 2：按前置依赖拓扑层级分组展示解锁/阻塞状态。 */
export function KnowledgeGraphView({ points, edges }: { points: KnowledgePoint[]; edges: KnowledgePrerequisite[] }) {
  const [filter, setFilter] = useState<NodeStatus>("all");
  const [bottlenecks, setBottlenecks] = useState<KnowledgePathRecommendation[]>([]);
  const [activePathId, setActivePathId] = useState<string | null>(null);
  const [pathMap, setPathMap] = useState<Record<string, KnowledgeLearningPath>>({});

  useEffect(() => {
    let cancelled = false;
    if (!points.length) {
      setBottlenecks([]);
      return;
    }
    knowledgeApi.getRecommendedLearningPaths(undefined, 3)
      .then((rows) => { if (!cancelled) setBottlenecks(rows.filter((r) => r.blocked_weak_count > 0)); })
      .catch(() => { if (!cancelled) setBottlenecks([]); });
    return () => { cancelled = true; };
  }, [points.length, edges.length]);

  const togglePath = (pointId: string) => {
    if (activePathId === pointId) {
      setActivePathId(null);
      return;
    }
    setActivePathId(pointId);
    if (!pathMap[pointId]) {
      knowledgeApi.getLearningPath(pointId)
        .then((res) => setPathMap((prev) => ({ ...prev, [pointId]: res })))
        .catch(() => {});
    }
  };
  const nodes = useMemo(() => buildLayers(points, edges), [points, edges]);
  const counts = useMemo(() => ({
    all: nodes.length,
    ready: nodes.filter((n) => n.status === "ready").length,
    blocked: nodes.filter((n) => n.status === "blocked").length,
    met: nodes.filter((n) => n.status === "met").length,
  }), [nodes]);

  const layers = useMemo(() => {
    const visible = filter === "all" ? nodes : nodes.filter((n) => n.status === filter);
    const grouped = new Map<number, LayeredNode[]>();
    for (const node of visible) {
      const bucket = grouped.get(node.layer) ?? [];
      bucket.push(node);
      grouped.set(node.layer, bucket);
    }
    return [...grouped.entries()].sort((a, b) => a[0] - b[0]);
  }, [nodes, filter]);

  if (!points.length) {
    return <EmptyState title="暂无知识点" description="导入资料并生成知识点后，这里会按前置依赖展示学习路径。" />;
  }

  const tabs: { key: NodeStatus; label: string }[] = [
    { key: "all", label: `全部 (${counts.all})` },
    { key: "ready", label: `可学 (${counts.ready})` },
    { key: "blocked", label: `阻塞 (${counts.blocked})` },
    { key: "met", label: `已达标 (${counts.met})` },
  ];

  return (
    <div className="space-y-4">
      <div className="flex min-w-0 flex-wrap items-center justify-between gap-2">
        <div className="flex min-w-0 flex-wrap gap-2" role="group" aria-label="按解锁状态筛选">
          {tabs.map((tab) => (
            <button
              key={tab.key}
              type="button"
              onClick={() => setFilter(tab.key)}
              style={filter === tab.key ? { backgroundColor: "color-mix(in srgb, var(--accent) 10%, transparent)" } : undefined}
              className={`min-h-10 rounded-control border px-3 text-[13px] transition-colors ${filter === tab.key ? "border-accent font-medium text-accent" : "border-line bg-surface text-muted hover:text-text"}`}
            >
              {tab.label}
            </button>
          ))}
        </div>
        {!edges.length && (
          <p className="text-[13px] text-muted">提示：打开任意知识点详情可在「前置知识点」里建立依赖边。</p>
        )}
      </div>

      {bottlenecks.length > 0 && (
        <div className="rounded-panel border border-line bg-surface px-3 py-2.5 text-[13px]">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-medium text-text">推荐先攻克卡点：</span>
            {bottlenecks.map((item) => (
              <Link
                key={item.id}
                to={`/knowledge?kp=${encodeURIComponent(item.id)}`}
                className="inline-flex items-center gap-1 rounded-row border border-line bg-ground px-2 py-0.5 text-text hover:border-accent"
              >
                <span>{item.name}</span>
                <span className="text-muted">（解锁 {item.blocked_weak_count} 项）</span>
              </Link>
            ))}
          </div>
        </div>
      )}

      {!layers.length ? (
        <EmptyState title="当前筛选下没有知识点" description="切换上方状态筛选查看其他知识点。" />
      ) : (
        <div className="space-y-4">
          {layers.map(([layer, items]) => (
            <section key={layer} className="rounded-panel border border-line bg-ground p-3 sm:p-4">
              <h3 className="mb-2.5 text-sm font-medium text-text">
                {layer === 0 ? "第 1 层 · 基础起点" : `第 ${layer + 1} 层 · 进阶前置依赖`}（{items.length}）
              </h3>
              <div className="grid min-w-0 gap-2.5 md:grid-cols-2">
                {items.map(({ point, status, unmetPrereqs, metPrereqs }) => (
                  <article key={point.id} className="min-w-0 rounded-row border border-line bg-surface p-3">
                    <div className="flex min-w-0 items-start justify-between gap-2">
                      <Link
                        to={`/knowledge?kp=${encodeURIComponent(point.id)}`}
                        className="min-w-0 flex-1 truncate text-sm font-medium text-text hover:text-accent hover:underline"
                        title={point.name}
                      >
                        {point.name}
                      </Link>
                      <span className={`inline-flex shrink-0 items-center gap-1 rounded-row px-2 py-0.5 text-[13px] ${status === "met" ? "text-positive" : status === "blocked" ? "text-warning" : "text-accent"}`}>
                        {status === "met" ? <CheckCircle2 size={14} aria-hidden="true" /> : status === "blocked" ? <Lock size={14} aria-hidden="true" /> : <Sparkles size={14} aria-hidden="true" />}
                        {status === "met" ? "已达标" : status === "blocked" ? "阻塞" : "可学"}
                      </span>
                    </div>
                    <div className="mt-2 flex min-w-0 flex-wrap items-center justify-between gap-2">
                      <div className="flex min-w-0 flex-wrap items-center gap-2">
                        <MasteryBadge status={point.understanding_status} size="sm" />
                        {point.subject_name && <span className="text-[13px] text-muted">{point.subject_name}</span>}
                      </div>
                      <Link
                        to={status === "blocked" && unmetPrereqs[0] ? `/knowledge?kp=${encodeURIComponent(unmetPrereqs[0].id)}` : `/practice?tab=review`}
                        className="inline-flex min-h-9 shrink-0 items-center rounded-control border border-line px-2.5 text-[13px] text-accent hover:border-control"
                      >
                        {status === "blocked" ? "去补前置" : "去练习"}
                      </Link>
                    </div>
                    {unmetPrereqs.length > 0 && (
                      <div className="mt-2 flex min-w-0 flex-wrap items-center gap-1.5 text-[13px] text-warning">
                        <span className="shrink-0">卡在：</span>
                        {unmetPrereqs.map((pre) => (
                          <Link
                            key={pre.id}
                            to={`/knowledge?kp=${encodeURIComponent(pre.id)}`}
                            className="max-w-full truncate rounded-row border border-line bg-ground px-2 py-0.5 text-[13px] text-text hover:border-accent"
                          >
                            {pre.name}（{pre.understanding_status ?? "未接触"}）
                          </Link>
                        ))}
                        <button
                          type="button"
                          onClick={() => togglePath(point.id)}
                          className="ml-auto shrink-0 text-[12px] text-accent hover:underline"
                        >
                          {activePathId === point.id ? "收起路径" : "补齐路径"}
                        </button>
                      </div>
                    )}
                    {activePathId === point.id && pathMap[point.id] && (
                      <div className="mt-2 rounded-row border border-line bg-ground px-2.5 py-1.5 text-[12px] text-muted">
                        建议顺序：
                        {pathMap[point.id].steps.map((s) => s.name).concat(point.name).join(" → ")}
                        {pathMap[point.id].truncated ? "（已截断更早前置）" : ""}
                      </div>
                    )}
                    {!unmetPrereqs.length && metPrereqs.length > 0 && (
                      <p className="mt-2 truncate text-[13px] text-muted">
                        前置已达标：{metPrereqs.map((p) => p.name).join("、")}
                      </p>
                    )}
                  </article>
                ))}
              </div>
            </section>
          ))}
        </div>
      )}
    </div>
  );
}
