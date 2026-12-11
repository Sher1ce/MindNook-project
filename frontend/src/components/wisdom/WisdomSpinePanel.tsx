import { useState } from "react";
import { Link } from "react-router-dom";
import { FileText, Link2 } from "lucide-react";
import type { DocumentProfileView, WisdomNodeView } from "../../api/types";
import { Button } from "../Button";
import { formatProfileMeta, getNodeDotClass, hasUrgentMemory } from "./wisdomLabels";

interface WisdomSpinePanelProps {
  nodes: WisdomNodeView[];
  selectedNodeId: string | null;
  onSelectNode: (nodeId: string) => void;
  documentProfiles: DocumentProfileView[];
  activeLinkCounts?: Record<string, number>;
  canRebuild: boolean;
  rebuilding: boolean;
  onRebuild: () => void;
  onBatchDeleteNodes?: (nodeIds: string[]) => Promise<void> | void;
  batchDeleting?: boolean;
}

/** 智慧库左栏（极简浅边框列）：线性章节脉络节点 + 已标注用途资料精简列表。 */
export function WisdomSpinePanel({
  nodes,
  selectedNodeId,
  onSelectNode,
  documentProfiles,
  activeLinkCounts,
  canRebuild,
  rebuilding,
  onRebuild,
  onBatchDeleteNodes,
  batchDeleting = false,
}: WisdomSpinePanelProps) {
  const [onlyMeaningful, setOnlyMeaningful] = useState(false);
  const [selecting, setSelecting] = useState(false);
  const [checkedIds, setCheckedIds] = useState<Set<string>>(() => new Set());
  const visibleNodes = onlyMeaningful
    ? nodes.filter(
        (node) =>
          node.memories.length > 0 ||
          node.exam_anchor_count > 0 ||
          node.subskills.some((s) => s.status !== "unobserved"),
      )
    : nodes;
  const annotatedProfiles = documentProfiles.filter(
    (item) => (item.user_note && item.user_note.trim()) || (item.role && item.role !== "unknown") || (item.stage && item.stage !== "unknown"),
  );

  function toggleCheck(nodeId: string) {
    setCheckedIds((prev) => {
      const next = new Set(prev);
      if (next.has(nodeId)) next.delete(nodeId);
      else next.add(nodeId);
      return next;
    });
  }

  async function handleConfirmBatchDelete() {
    if (!onBatchDeleteNodes || checkedIds.size === 0 || batchDeleting) return;
    await onBatchDeleteNodes(Array.from(checkedIds));
    setCheckedIds(new Set());
    setSelecting(false);
  }

  return (
    <aside
      aria-label="学科章节脉络"
      className="flex w-full shrink-0 flex-col rounded-panel border border-line/60 bg-canvas/60 lg:w-72"
    >
      <div className="flex items-center justify-between gap-2 border-b border-line/60 px-4 py-3">
        <div className="flex items-center gap-1.5">
          <span className="text-xs font-medium text-muted">章节脉络</span>
          <span className="num text-xs text-muted">{visibleNodes.length}/{nodes.length}</span>
        </div>
        {nodes.length > 0 && (
          <div className="flex items-center gap-1">
            {onBatchDeleteNodes && (
              <button
                type="button"
                onClick={() => {
                  setSelecting((prev) => !prev);
                  setCheckedIds(new Set());
                }}
                className={`rounded-control px-2 py-0.5 text-[11px] transition-colors ${
                  selecting ? "bg-active font-medium text-text" : "text-muted hover:bg-ground hover:text-text"
                }`}
              >
                {selecting ? "完成" : "多选"}
              </button>
            )}
            <button
              type="button"
              onClick={() => setOnlyMeaningful((prev) => !prev)}
              className={`rounded-control px-2 py-0.5 text-[11px] transition-colors ${
                onlyMeaningful
                  ? "bg-active font-medium text-text"
                  : "text-muted hover:bg-ground hover:text-text"
              }`}
            >
              {onlyMeaningful ? "全部节点" : "只看有记录"}
            </button>
          </div>
        )}
      </div>

      {selecting && visibleNodes.length > 0 && (
        <div className="flex items-center justify-between gap-2 border-b border-line/50 bg-surface/60 px-3 py-2 text-[11px]">
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setCheckedIds(new Set(visibleNodes.map((n) => n.id)))}
              className="text-muted hover:text-text"
            >
              全选
            </button>
            <button
              type="button"
              onClick={() => setCheckedIds(new Set())}
              className="text-muted hover:text-text"
            >
              清空
            </button>
          </div>
          <button
            type="button"
            disabled={checkedIds.size === 0 || batchDeleting}
            onClick={() => void handleConfirmBatchDelete()}
            className="rounded-control bg-negative/10 px-2 py-0.5 font-medium text-negative hover:bg-negative/15 disabled:opacity-40"
          >
            {batchDeleting ? "删除中…" : `删除所选 (${checkedIds.size})`}
          </button>
        </div>
      )}

      <div className="max-h-[420px] flex-1 overflow-y-auto overscroll-contain px-2.5 py-2.5 lg:max-h-none">
        {visibleNodes.length === 0 ? (
          <div className="px-2 py-6 text-center">
            <p className="text-xs text-muted">
              {onlyMeaningful && nodes.length > 0 ? "当前学科暂无有作答或薄弱记录的节点" : "当前学科尚未生成章节脉络"}
            </p>
            {onlyMeaningful && nodes.length > 0 ? (
              <Button
                variant="secondary"
                className="mt-3 !h-8 !min-h-8 !px-3 text-xs"
                onClick={() => setOnlyMeaningful(false)}
              >
                显示全部 {nodes.length} 个节点
              </Button>
            ) : (
              canRebuild && (
                <Button
                  variant="secondary"
                  className="mt-3 !h-8 !min-h-8 !px-3 text-xs"
                  busy={rebuilding}
                  onClick={onRebuild}
                >
                  同步脉络
                </Button>
              )
            )}
          </div>
        ) : (
          <ol className="relative space-y-0.5 before:pointer-events-none before:absolute before:bottom-4 before:left-[17px] before:top-4 before:w-px before:bg-line/80">
            {visibleNodes.map((node, index) => {
              const active = node.id === selectedNodeId;
              const urgent = hasUrgentMemory(node);
              const orderLabel = String(node.spine_order > 0 ? node.spine_order : index + 1).padStart(2, "0");
              return (
                <li key={node.id} className="relative">
                  <button
                    type="button"
                    aria-current={active ? "true" : undefined}
                    onClick={() => (selecting ? toggleCheck(node.id) : onSelectNode(node.id))}
                    className={`group flex w-full items-center gap-2.5 rounded-row border px-2.5 py-2 text-left transition-all duration-200 ease-[cubic-bezier(0.32,0.72,0,1)] ${
                      active
                        ? "border-line/80 bg-ground text-text shadow-xs"
                        : "border-transparent text-muted hover:bg-ground/60 hover:text-text"
                    }`}
                  >
                    {selecting ? (
                      <input
                        type="checkbox"
                        checked={checkedIds.has(node.id)}
                        onChange={() => toggleCheck(node.id)}
                        onClick={(e) => e.stopPropagation()}
                        aria-label={`选择节点 ${node.title}`}
                        className="relative z-10 h-3.5 w-3.5 shrink-0 accent-accent"
                      />
                    ) : (
                      <span
                        className={`relative z-10 h-2 w-2 shrink-0 rounded-full ring-2 ring-canvas transition-transform duration-200 ${getNodeDotClass(node)} ${
                          active ? "scale-110 ring-ground" : ""
                        }`}
                        aria-hidden="true"
                      />
                    )}
                    <span className="num shrink-0 text-[11px] text-muted/80">{orderLabel}</span>
                    <span className={`min-w-0 flex-1 truncate text-[13px] ${active ? "font-medium text-text" : ""}`}>
                      {node.title}
                    </span>
                    {(activeLinkCounts?.[node.id] ?? 0) > 0 && (
                      <span
                        title={`关联 ${activeLinkCounts?.[node.id]} 条活跃记忆链`}
                        className="num inline-flex shrink-0 items-center gap-0.5 text-[11px] text-muted/80"
                      >
                        <Link2 size={10} aria-hidden="true" />
                        {activeLinkCounts?.[node.id]}
                      </span>
                    )}
                    {urgent && (
                      <span
                        title="包含加急薄弱记录"
                        aria-label="包含加急薄弱记录"
                        className="h-1.5 w-1.5 shrink-0 rounded-full bg-negative"
                      />
                    )}
                  </button>
                </li>
              );
            })}
          </ol>
        )}
      </div>

      {/* 下方：已标注用途资料精简列表 */}
      <div className="border-t border-line/60 px-3.5 py-3">
        <div className="mb-2 flex items-center justify-between">
          <span className="text-xs font-medium text-muted">已标注用途资料</span>
          <span className="num text-[11px] text-muted">{annotatedProfiles.length}</span>
        </div>
        {annotatedProfiles.length === 0 ? (
          <p className="text-xs text-muted/80">可在资料库或首页输入框为资料补充用途备注</p>
        ) : (
          <ul className="max-h-44 space-y-1 overflow-y-auto overscroll-contain">
            {annotatedProfiles.map((profile) => {
              const meta = formatProfileMeta(profile.role, profile.stage);
              const primaryLabel = profile.user_note?.trim() || profile.document_title;
              return (
                <li key={profile.document_id}>
                  <Link
                    to={`/library/document/${encodeURIComponent(profile.document_id)}`}
                    title={`${profile.document_title}${profile.user_note ? ` · ${profile.user_note}` : ""}`}
                    className="flex items-start gap-2 rounded-row px-2 py-1.5 text-xs transition-colors duration-200 hover:bg-ground"
                  >
                    <FileText size={13} className="mt-0.5 shrink-0 text-muted/80" aria-hidden="true" />
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-text">{primaryLabel}</span>
                      <span className="block truncate text-[11px] text-muted">
                        {profile.user_note?.trim() ? profile.document_title : ""}
                        {profile.user_note?.trim() && meta ? " · " : ""}
                        {meta}
                      </span>
                    </span>
                  </Link>
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </aside>
  );
}
