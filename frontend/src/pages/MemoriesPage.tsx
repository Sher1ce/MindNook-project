import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Link2, RefreshCw } from "lucide-react";
import { api } from "../api/client";
import type {
  Subject,
  WisdomMicroCheckPublic,
  WisdomMicroCheckSubmitResponse,
  WisdomNodeView,
  WisdomOverviewResponse,
} from "../api/types";
import { Button } from "../components/Button";
import { Skeleton } from "../components/Skeleton";
import { useToast } from "../components/Toast";
import { AllMemoriesPanel } from "../components/wisdom/AllMemoriesPanel";
import { WisdomNodeDetail } from "../components/wisdom/WisdomNodeDetail";
import { WisdomSpinePanel } from "../components/wisdom/WisdomSpinePanel";

type WisdomViewTab = "spine" | "memories";

/**
 * 统一入口「智慧库」（形态 A：与记忆库合二为一）。
 * 默认展示 Antigravity 双栏「学科脉络」，可一键切回「全部记忆」完整保留四层记忆管理。
 */
export function MemoriesPage() {
  const toast = useToast();
  const [searchParams, setSearchParams] = useSearchParams();
  const initialTab: WisdomViewTab = searchParams.get("tab") === "memories" ? "memories" : "spine";
  const [viewTab, setViewTab] = useState<WisdomViewTab>(initialTab);
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [subjectId, setSubjectId] = useState<string>(() => searchParams.get("subject_id") ?? "");

  const [overview, setOverview] = useState<WisdomOverviewResponse | null>(null);
  const [loadingOverview, setLoadingOverview] = useState(true);
  const [rebuilding, setRebuilding] = useState(false);
  const [recomputingLinks, setRecomputingLinks] = useState(false);
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);

  const [activeCheck, setActiveCheck] = useState<WisdomMicroCheckPublic | null>(null);
  const [issuingCheck, setIssuingCheck] = useState(false);
  const checkSessionRef = useRef<string | null>(null);

  const [createMemoryNonce, setCreateMemoryNonce] = useState(0);
  const [consolidateNonce, setConsolidateNonce] = useState(0);
  const [consolidating, setConsolidating] = useState(false);

  const loadSubjects = useCallback(async () => {
    try {
      const list = await api.listSubjects();
      setSubjects(list);
    } catch {
      // 保留 overview 返回的学科列表作为回退
    }
  }, []);

  const loadOverview = useCallback(async (targetSubjectId?: string) => {
    setLoadingOverview(true);
    try {
      const data = await api.wisdomOverview(targetSubjectId || undefined);
      setOverview(data);
      if (!targetSubjectId && data.subject_id) {
        setSubjectId((prev) => prev || data.subject_id || "");
      }
      setSelectedNodeId((prev) => {
        if (prev && data.nodes.some((n) => n.id === prev)) return prev;
        return data.nodes[0]?.id ?? null;
      });
    } catch (error) {
      toast(error);
    } finally {
      setLoadingOverview(false);
    }
  }, [toast]);

  useEffect(() => {
    void loadSubjects();
  }, [loadSubjects]);

  useEffect(() => {
    if (viewTab === "spine") {
      void loadOverview(subjectId);
    }
  }, [viewTab, subjectId, loadOverview]);

  const subjectOptions = useMemo(() => {
    const map = new Map<string, { id: string; name: string; nodeCount?: number }>();
    for (const s of subjects) {
      map.set(s.id, { id: s.id, name: s.name });
    }
    for (const s of overview?.subjects ?? []) {
      const existing = map.get(s.id);
      map.set(s.id, { id: s.id, name: existing?.name ?? s.name, nodeCount: s.node_count });
    }
    return Array.from(map.values());
  }, [subjects, overview?.subjects]);

  const effectiveSubjectId = subjectId || overview?.subject_id || subjectOptions[0]?.id || "";
  const nodes = useMemo(() => overview?.nodes ?? [], [overview?.nodes]);
  const links = useMemo(() => overview?.links ?? [], [overview?.links]);
  const activeLinkCounts = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const link of links) {
      if (link.status !== "active") continue;
      counts[link.from_node_id] = (counts[link.from_node_id] ?? 0) + 1;
      counts[link.to_node_id] = (counts[link.to_node_id] ?? 0) + 1;
    }
    return counts;
  }, [links]);
  const selectedNode = useMemo(
    () => nodes.find((n) => n.id === selectedNodeId) ?? nodes[0] ?? null,
    [nodes, selectedNodeId],
  );

  function switchTab(next: WisdomViewTab) {
    setViewTab(next);
    const params = new URLSearchParams(searchParams);
    if (next === "memories") params.set("tab", "memories");
    else params.delete("tab");
    setSearchParams(params, { replace: true });
  }

  function handleSubjectChange(nextId: string) {
    setSubjectId(nextId);
    setActiveCheck(null);
    const params = new URLSearchParams(searchParams);
    if (nextId) params.set("subject_id", nextId);
    else params.delete("subject_id");
    setSearchParams(params, { replace: true });
  }

  async function handleRebuildSpine() {
    if (!effectiveSubjectId) {
      toast("请先选择一个学科");
      return;
    }
    setRebuilding(true);
    try {
      const res = await api.rebuildWisdomSpine(effectiveSubjectId);
      const warnSuffix = res.cycle_warnings.length > 0 ? `（检测到 ${res.cycle_warnings.length} 处循环提示）` : "";
      toast(`脉络已同步：共 ${res.node_count} 个章节节点${warnSuffix}`, "success");
      await loadOverview(effectiveSubjectId);
    } catch (error) {
      toast(error);
    } finally {
      setRebuilding(false);
    }
  }

  async function handleRecomputeLinks() {
    if (!effectiveSubjectId) {
      toast("请先选择一个学科");
      return;
    }
    setRecomputingLinks(true);
    try {
      const res = await api.recomputeWisdomLinks(effectiveSubjectId);
      setOverview((prev) => (prev ? { ...prev, links: res.links } : prev));
      toast(`记忆链已更新：已激活 ${res.active_count} 条，观察中 ${res.candidate_count} 条`, "success");
    } catch (error) {
      toast(error);
    } finally {
      setRecomputingLinks(false);
    }
  }

  async function ensureSessionId(): Promise<string> {
    if (checkSessionRef.current) return checkSessionRef.current;
    const list = await api.sessions();
    if (list.length > 0) {
      checkSessionRef.current = list[0].id;
      return list[0].id;
    }
    const created = await api.createSession([], "智慧库微检验");
    checkSessionRef.current = created.id;
    return created.id;
  }

  async function handleIssueMicroCheck(node: WisdomNodeView, subskillId?: string | null) {
    setIssuingCheck(true);
    try {
      const sessionId = await ensureSessionId();
      const check = await api.issueMicroCheck({
        session_id: sessionId,
        subject_id: node.subject_id || effectiveSubjectId || null,
        wisdom_node_id: node.id,
        sub_skill_id: subskillId ?? null,
      });
      setActiveCheck(check);
    } catch (error) {
      toast(error);
    } finally {
      setIssuingCheck(false);
    }
  }

  function handleMicroCheckResult(_result: WisdomMicroCheckSubmitResponse) {
    void loadOverview(effectiveSubjectId);
  }

  return (
    <div className="space-y-5">
      {/* 顶栏克制单行：标题 + 轻量分段切换 + 学科切换器 + 右侧次按钮 */}
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-line/60 pb-3.5">
        <div className="flex flex-wrap items-center gap-3">
          <h1 className="text-xl font-medium tracking-tight text-text">智慧库</h1>

          <div
            role="tablist"
            aria-label="智慧库视图"
            className="inline-flex items-center rounded-control border border-line/70 bg-surface/80 p-0.5"
          >
            <button
              type="button"
              role="tab"
              aria-selected={viewTab === "spine"}
              onClick={() => switchTab("spine")}
              className={`h-7 rounded-[6px] px-2.5 text-xs transition-all duration-200 ease-[cubic-bezier(0.32,0.72,0,1)] ${
                viewTab === "spine"
                  ? "bg-ground font-medium text-text shadow-xs"
                  : "text-muted hover:text-text"
              }`}
            >
              学科脉络
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={viewTab === "memories"}
              onClick={() => switchTab("memories")}
              className={`h-7 rounded-[6px] px-2.5 text-xs transition-all duration-200 ease-[cubic-bezier(0.32,0.72,0,1)] ${
                viewTab === "memories"
                  ? "bg-ground font-medium text-text shadow-xs"
                  : "text-muted hover:text-text"
              }`}
            >
              全部记忆
            </button>
          </div>

          <select
            aria-label="切换学科"
            value={subjectId}
            onChange={(e) => handleSubjectChange(e.target.value)}
            className="h-8 rounded-control border border-control bg-ground px-2.5 text-xs text-text"
          >
            <option value="">{viewTab === "spine" ? "默认学科" : "全部学科"}</option>
            {subjectOptions.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name}{typeof s.nodeCount === "number" ? `（${s.nodeCount}）` : ""}
              </option>
            ))}
          </select>

          {viewTab === "spine" && (overview?.urgent_count ?? 0) > 0 && (
            <span className="num inline-flex items-center gap-1.5 text-xs text-muted">
              <span className="h-1.5 w-1.5 rounded-full bg-negative" aria-hidden="true" />
              {overview?.urgent_count} 项加急
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {viewTab === "spine" ? (
            <>
              <Button
                variant="secondary"
                className="!h-8 !min-h-8 !px-3 text-xs"
                busy={recomputingLinks}
                disabled={!effectiveSubjectId || rebuilding}
                onClick={() => void handleRecomputeLinks()}
              >
                <Link2 size={12} aria-hidden="true" />
                更新记忆链
              </Button>
              <Button
                variant="secondary"
                className="!h-8 !min-h-8 !px-3 text-xs"
                busy={rebuilding}
                disabled={!effectiveSubjectId || recomputingLinks}
                onClick={() => void handleRebuildSpine()}
              >
                <RefreshCw size={12} aria-hidden="true" />
                同步脉络
              </Button>
            </>
          ) : (
            <>
              <Button
                variant="secondary"
                className="!h-8 !min-h-8 !px-3 text-xs"
                busy={consolidating}
                onClick={() => setConsolidateNonce((n) => n + 1)}
              >
                整理巩固
              </Button>
              <Button
                className="!h-8 !min-h-8 !px-3 text-xs"
                onClick={() => setCreateMemoryNonce((n) => n + 1)}
              >
                + 记录一条
              </Button>
            </>
          )}
        </div>
      </header>

      {viewTab === "spine" ? (
        loadingOverview ? (
          <div className="flex flex-col gap-5 lg:flex-row">
            <div className="w-full shrink-0 lg:w-72">
              <Skeleton rows={5} />
            </div>
            <div className="min-w-0 flex-1">
              <Skeleton rows={6} />
            </div>
          </div>
        ) : (
          <div className="flex flex-col items-start gap-5 lg:flex-row">
            <WisdomSpinePanel
              nodes={nodes}
              selectedNodeId={selectedNode?.id ?? null}
              onSelectNode={(id) => {
                setSelectedNodeId(id);
                setActiveCheck(null);
              }}
              documentProfiles={overview?.document_profiles ?? []}
              activeLinkCounts={activeLinkCounts}
              canRebuild={Boolean(effectiveSubjectId)}
              rebuilding={rebuilding}
              onRebuild={() => void handleRebuildSpine()}
            />
            <WisdomNodeDetail
              node={selectedNode}
              nodes={nodes}
              links={links}
              onSelectNode={(id) => {
                setSelectedNodeId(id);
                setActiveCheck(null);
              }}
              activeCheck={activeCheck}
              issuingCheck={issuingCheck}
              onIssueMicroCheck={(node, subskillId) => void handleIssueMicroCheck(node, subskillId)}
              onMicroCheckResult={handleMicroCheckResult}
              onDismissMicroCheck={() => setActiveCheck(null)}
            />
          </div>
        )
      ) : (
        <AllMemoriesPanel
          subjects={subjects}
          subjectFilter={subjectId}
          createNonce={createMemoryNonce}
          consolidateNonce={consolidateNonce}
          onConsolidatingChange={setConsolidating}
        />
      )}
    </div>
  );
}
