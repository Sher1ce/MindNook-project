import { useCallback, useEffect, useState } from "react";
import { api, ApiError } from "../api/client";
import type { KnowledgePoint, KnowledgePrerequisite } from "../api/types";
import { Button } from "./Button";

const MET_STAGES = new Set(["能独立做", "熟练稳定", "能讲明白"]);

/** 知识点详情中的可折叠前置依赖（DAG）管理段。 */
export function KnowledgePrerequisitesSection({ pointId }: { pointId: string }) {
  const [edges, setEdges] = useState<KnowledgePrerequisite[]>([]);
  const [allPoints, setAllPoints] = useState<KnowledgePoint[]>([]);
  const [selected, setSelected] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const [list, pts] = await Promise.all([
        api.listPrerequisites(pointId),
        api.listKnowledgePoints({ limit: 200 }),
      ]);
      setEdges(list);
      setAllPoints(pts);
    } catch {
      // 保持静默降级，不阻断知识点详情主阅读流
    }
  }, [pointId]);

  useEffect(() => {
    void load();
  }, [load]);

  const pointMap = new Map(allPoints.map((p) => [p.id, p]));
  const existingIds = new Set(edges.map((e) => e.prerequisite_id));
  const candidates = allPoints.filter((p) => p.id !== pointId && !existingIds.has(p.id));

  async function handleAdd() {
    if (!selected || busy) return;
    setBusy(true);
    setError("");
    try {
      await api.addPrerequisite(pointId, selected);
      setSelected("");
      await load();
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        setError("添加后会形成循环依赖，请换一个知识点。");
      } else {
        setError(err instanceof Error ? err.message : "添加失败，请稍后重试。");
      }
    } finally {
      setBusy(false);
    }
  }

  async function handleRemove(prerequisiteId: string) {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      await api.removePrerequisite(pointId, prerequisiteId);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "移除失败，请稍后重试。");
    } finally {
      setBusy(false);
    }
  }

  return (
    <details className="rounded-lg border border-line bg-surface p-3">
      <summary className="cursor-pointer select-none text-sm font-medium text-text">
        前置知识点（{edges.length}）
      </summary>
      <div className="mt-3 space-y-3">
        {edges.length ? (
          <ul className="space-y-2">
            {edges.map((edge) => {
              const target = pointMap.get(edge.prerequisite_id);
              const stage = target?.understanding_status ?? "未接触";
              const met = MET_STAGES.has(stage);
              return (
                <li key={edge.id} className="flex min-w-0 flex-wrap items-center justify-between gap-2 rounded-row bg-ground px-3 py-2 text-sm">
                  <div className="min-w-0 flex-1">
                    <span className="break-words font-medium text-text">{target?.name ?? edge.prerequisite_id}</span>
                    <span className={`ml-2 text-[13px] ${met ? "text-positive" : "text-warning"}`}>
                      {met ? "已达标" : `未达标（${stage}）`}
                    </span>
                  </div>
                  <Button variant="secondary" disabled={busy} onClick={() => void handleRemove(edge.prerequisite_id)}>
                    移除
                  </Button>
                </li>
              );
            })}
          </ul>
        ) : (
          <p className="text-[13px] text-muted">暂未设置前置知识点（每日计划将按课时顺序兜底）。</p>
        )}

        <div className="flex min-w-0 flex-wrap items-center gap-2">
          <select
            aria-label="选择前置知识点"
            className="min-h-11 min-w-0 flex-1 rounded-control border-control bg-ground px-3 text-sm"
            value={selected}
            disabled={busy || !candidates.length}
            onChange={(e) => setSelected(e.target.value)}
          >
            <option value="">{candidates.length ? "选择要添加的前置知识点…" : "暂无可选知识点"}</option>
            {candidates.map((p) => (
              <option key={p.id} value={p.id}>{p.name}</option>
            ))}
          </select>
          <Button variant="secondary" busy={busy} disabled={!selected} onClick={() => void handleAdd()}>
            添加前置
          </Button>
        </div>

        {error && <p role="alert" className="text-[13px] text-negative">{error}</p>}
      </div>
    </details>
  );
}
