import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Eraser, Link2, RefreshCw, Trash2 } from "lucide-react";
import { api } from "../api/client";
import type {
  Subject,
  WisdomOverviewResponse,
} from "../api/types";
import { Button } from "../components/Button";
import { Skeleton } from "../components/Skeleton";
import { useToast } from "../components/Toast";
import { AllMemoriesPanel } from "../components/wisdom/AllMemoriesPanel";
import { LearnerPortraitPanel } from "../components/wisdom/LearnerPortraitPanel";
import { WisdomNodeDetail } from "../components/wisdom/WisdomNodeDetail";
import { WisdomSpinePanel } from "../components/wisdom/WisdomSpinePanel";

type WisdomViewTab = "spine" | "memories" | "portrait";

/**
 * 统一入口「智慧库」（AI 长期认知记忆检视与纠偏台）。
 * 默认展示双栏「学科脉络」，可一键切回「全部记忆」审阅或调整四层长期记忆。
 */
export function MemoriesPage() {
  const toast = useToast();
  const [searchParams, setSearchParams] = useSearchParams();
  const parseTab = (raw: string | null): WisdomViewTab =>
    raw === "memories" ? "memories" : raw === "portrait" ? "portrait" : "spine";
  const initialTab: WisdomViewTab = parseTab(searchParams.get("tab"));
  const [viewTab, setViewTab] = useState<WisdomViewTab>(initialTab);
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [subjectId, setSubjectId] = useState<string>(() => searchParams.get("subject_id") ?? "");

  const [overview, setOverview] = useState<WisdomOverviewResponse | null>(null);
  const [loadingOverview, setLoadingOverview] = useState(true);
  const [overviewError, setOverviewError] = useState("");
  const overviewSeqRef = useRef(0);
  const [rebuilding, setRebuilding] = useState(false);
  const [recomputingLinks, setRecomputingLinks] = useState(false);
  const [pruningEmpty, setPruningEmpty] = useState(false);
  const [deletingSubject, setDeletingSubject] = useState(false);
  const [deletingNode, setDeletingNode] = useState(false);
  const [batchDeleting, setBatchDeleting] = useState(false);
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);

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
    const seq = ++overviewSeqRef.current;
    setLoadingOverview(true);
    setOverviewError("");
    try {
      const data = await api.wisdomOverview(targetSubjectId || undefined);
      if (seq !== overviewSeqRef.current) return;
      setOverview(data);
      if (!targetSubjectId && data.subject_id) {
        setSubjectId((prev) => prev || data.subject_id || "");
      }
      setSelectedNodeId((prev) => {
        if (prev && data.nodes.some((n) => n.id === prev)) return prev;
        return data.nodes[0]?.id ?? null;
      });
    } catch (error) {
      if (seq !== overviewSeqRef.current) return;
      setOverviewError(error instanceof Error && error.message.trim() ? error.message : "学科脉络加载失败，请重试。");
      toast(error);
    } finally {
      if (seq === overviewSeqRef.current) setLoadingOverview(false);
    }
  }, [toast]);

  useEffect(() => {
    const urlTab: WisdomViewTab = parseTab(searchParams.get("tab"));
    const urlSubject = searchParams.get("subject_id") ?? "";
    setViewTab((prev) => (prev === urlTab ? prev : urlTab));
    setSubjectId((prev) => (prev === urlSubject ? prev : urlSubject));
  }, [searchParams]);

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

  async function handlePruneEmpty() {
    if (!effectiveSubjectId) return;
    setPruningEmpty(true);
    try {
      const res = await api.pruneEmptyWisdomNodes(effectiveSubjectId);
      toast(res.deleted_count > 0 ? `已清理 ${res.deleted_count} 个空占位节点` : "当前学科没有可清理的空占位节点", "success");
      await loadOverview(effectiveSubjectId);
    } catch (error) {
      toast(error);
    } finally {
      setPruningEmpty(false);
    }
  }

  async function handleDeleteNode(nodeId: string) {
    setDeletingNode(true);
    try {
      await api.deleteWisdomNode(nodeId);
      toast("已删除该脉络节点", "success");
      await loadOverview(effectiveSubjectId);
    } catch (error) {
      toast(error);
    } finally {
      setDeletingNode(false);
    }
  }

  async function handleBatchDeleteNodes(nodeIds: string[]) {
    if (!nodeIds.length) return;
    setBatchDeleting(true);
    try {
      const res = await api.batchDeleteWisdomNodes(nodeIds);
      toast(`已删除 ${res.deleted_count} 个脉络节点`, "success");
      await loadOverview(effectiveSubjectId);
    } catch (error) {
      toast(error);
    } finally {
      setBatchDeleting(false);
    }
  }

  async function handleDeleteSubject() {
    if (!effectiveSubjectId) return;
    const currentName = subjectOptions.find((s) => s.id === effectiveSubjectId)?.name ?? "该学科";
    const count = subjects.find(s => s.id === effectiveSubjectId)?.document_count;
    if (count == null) return toast("请刷新页面后重新确认学科资料数量");
    if (!window.confirm(`确定删除学科「${currentName}」及其在资料库中的 ${count} 份资料？此操作无法撤销。`)) return;
    setDeletingSubject(true);
    try {
      await api.deleteSubjectsWithDocuments([effectiveSubjectId], count);
      toast(`已移除「${currentName}」`, "success");
      handleSubjectChange("");
      await loadSubjects();
      await loadOverview(undefined);
    } catch (error) {
      toast(error);
    } finally {
      setDeletingSubject(false);
    }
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
            <button
              type="button"
              role="tab"
              aria-selected={viewTab === "portrait"}
              onClick={() => switchTab("portrait")}
              className={`h-7 rounded-[6px] px-2.5 text-xs transition-all duration-200 ease-[cubic-bezier(0.32,0.72,0,1)] ${
                viewTab === "portrait"
                  ? "bg-ground font-medium text-text shadow-xs"
                  : "text-muted hover:text-text"
              }`}
            >
              AI 眼中的你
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
                busy={pruningEmpty}
                disabled={!effectiveSubjectId || rebuilding || deletingSubject}
                onClick={() => void handlePruneEmpty()}
              >
                <Eraser size={12} aria-hidden="true" />
                清理空节点
              </Button>
              <Button
                variant="secondary"
                className="!h-8 !min-h-8 !px-3 text-xs"
                busy={recomputingLinks}
                disabled={!effectiveSubjectId || rebuilding || deletingSubject}
                onClick={() => void handleRecomputeLinks()}
              >
                <Link2 size={12} aria-hidden="true" />
                更新记忆链
              </Button>
              <Button
                variant="secondary"
                className="!h-8 !min-h-8 !px-3 text-xs"
                busy={rebuilding}
                disabled={!effectiveSubjectId || recomputingLinks || deletingSubject}
                onClick={() => void handleRebuildSpine()}
              >
                <RefreshCw size={12} aria-hidden="true" />
                同步脉络
              </Button>
              <Button
                variant="ghost"
                className="!h-8 !min-h-8 !px-2.5 text-xs text-muted hover:text-negative"
                busy={deletingSubject}
                disabled={!effectiveSubjectId || rebuilding}
                onClick={() => void handleDeleteSubject()}
              >
                <Trash2 size={12} aria-hidden="true" />
                删除学科
              </Button>
            </>
          ) : viewTab === "memories" ? (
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
          ) : null}
        </div>
      </header>

      <p className="text-xs text-muted">
        由 AI 自动读写并注入每轮对话的长期认知记忆；可在此透明检视或手动纠偏（纯文本档案同步镜像至{" "}
        <Link to="/notes/archive?tab=workspace" className="text-accent underline underline-offset-2">
          学习工作区 · 记忆档案/长期学习记忆.md
        </Link>
        ）。
      </p>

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
        ) : overviewError ? (
          <div role="alert" className="flex flex-wrap items-center justify-between gap-3 rounded-panel border border-line bg-ground px-4 py-3 text-sm text-negative">
            <span className="min-w-0 break-words">{overviewError}</span>
            <Button variant="secondary" onClick={() => void loadOverview(subjectId)}>重新加载</Button>
          </div>
        ) : (
          <div className="flex flex-col items-start gap-5 lg:flex-row">
            <WisdomSpinePanel
              nodes={nodes}
              selectedNodeId={selectedNode?.id ?? null}
              onSelectNode={(id) => setSelectedNodeId(id)}
              documentProfiles={overview?.document_profiles ?? []}
              activeLinkCounts={activeLinkCounts}
              canRebuild={Boolean(effectiveSubjectId)}
              rebuilding={rebuilding}
              onRebuild={() => void handleRebuildSpine()}
              onBatchDeleteNodes={handleBatchDeleteNodes}
              batchDeleting={batchDeleting}
            />
            <WisdomNodeDetail
              node={selectedNode}
              nodes={nodes}
              links={links}
              onSelectNode={(id) => setSelectedNodeId(id)}
              onDeleteNode={(id) => void handleDeleteNode(id)}
              deletingNode={deletingNode}
            />
          </div>
        )
      ) : viewTab === "portrait" ? (
        <LearnerPortraitPanel />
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
