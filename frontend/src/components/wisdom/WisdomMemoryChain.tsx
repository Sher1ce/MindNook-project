import { useMemo } from "react";
import { ArrowLeft, ArrowLeftRight, ArrowRight, Link2 } from "lucide-react";
import type { WisdomLinkKind, WisdomLinkOut, WisdomNodeView } from "../../api/types";

interface WisdomMemoryChainProps {
  nodeId: string;
  nodes: WisdomNodeView[];
  links: WisdomLinkOut[];
  onSelectNode: (targetNodeId: string) => void;
}

const LINK_GROUPS: { kind: WisdomLinkKind; label: string }[] = [
  { kind: "shared_weakness", label: "共性薄弱迁移" },
  { kind: "prerequisite", label: "先修关联" },
  { kind: "contrast", label: "易混对照" },
  { kind: "exam_combo", label: "考情联动" },
];

interface ResolvedChainItem {
  id: string;
  kind: WisdomLinkKind;
  targetNodeId: string;
  targetTitle: string;
  direction: "out" | "in" | "both";
  status: "active" | "candidate";
}

/** 线性主干节点延申出的 1-hop 关联记忆链：按关系克制分组，点击直达对端主干节点，零蜘蛛网噪音。 */
export function WisdomMemoryChain({ nodeId, nodes, links, onSelectNode }: WisdomMemoryChainProps) {
  const nodeMap = useMemo(() => new Map(nodes.map((node) => [node.id, node])), [nodes]);

  const grouped = useMemo(() => {
    const items: ResolvedChainItem[] = [];
    for (const link of links) {
      if (link.status === "archived") continue;
      if (link.from_node_id !== nodeId && link.to_node_id !== nodeId) continue;
      const isOutgoing = link.from_node_id === nodeId;
      const targetNodeId = isOutgoing ? link.to_node_id : link.from_node_id;
      const targetNode = nodeMap.get(targetNodeId);
      if (!targetNode) continue;
      const direction: ResolvedChainItem["direction"] =
        link.kind === "prerequisite" ? (isOutgoing ? "out" : "in") : "both";
      items.push({
        id: link.id,
        kind: link.kind,
        targetNodeId,
        targetTitle: targetNode.title,
        direction,
        status: link.status === "active" ? "active" : "candidate",
      });
    }

    return LINK_GROUPS.map((group) => ({
      ...group,
      rows: items
        .filter((item) => item.kind === group.kind)
        .sort((a, b) => (a.status === b.status ? 0 : a.status === "active" ? -1 : 1)),
    })).filter((group) => group.rows.length > 0);
  }, [links, nodeId, nodeMap]);

  const totalCount = grouped.reduce((sum, g) => sum + g.rows.length, 0);

  return (
    <section aria-label="关联记忆链" className="space-y-3 border-t border-line/60 pt-5">
      <div className="flex items-center justify-between">
        <span className="inline-flex items-center gap-1.5 text-xs font-medium text-muted">
          <Link2 size={12} aria-hidden="true" />
          关联记忆链
        </span>
        <span className="num text-xs text-muted">{totalCount} 条</span>
      </div>

      {grouped.length === 0 ? (
        <p className="rounded-row border border-line/60 bg-surface/35 px-3.5 py-3 text-xs text-muted">
          本节点暂无延申关联记忆链，可点击顶栏「更新记忆链」检测跨章节关联。
        </p>
      ) : (
        <div className="space-y-3">
          {grouped.map((group) => (
            <div key={group.kind} className="space-y-1.5">
              <h4 className="text-[11px] font-medium text-muted/90">{group.label}</h4>
              <ul className="space-y-1">
                {group.rows.map((item) => (
                  <li key={item.id}>
                    <button
                      type="button"
                      onClick={() => onSelectNode(item.targetNodeId)}
                      className="group flex w-full items-center gap-2 rounded-row border border-line/60 bg-surface/35 px-3 py-2 text-left text-xs transition-all duration-200 ease-[cubic-bezier(0.32,0.72,0,1)] hover:border-control hover:bg-ground"
                    >
                      <span className="shrink-0 text-muted transition-colors group-hover:text-accent" aria-hidden="true">
                        {item.direction === "out" ? (
                          <ArrowRight size={13} />
                        ) : item.direction === "in" ? (
                          <ArrowLeft size={13} />
                        ) : (
                          <ArrowLeftRight size={13} />
                        )}
                      </span>
                      <span className="min-w-0 flex-1 truncate text-[13px] text-text">{item.targetTitle}</span>
                      <span
                        className={`shrink-0 rounded-control px-1.5 py-0.5 text-[11px] ${
                          item.status === "active"
                            ? "border border-line/70 bg-ground text-text"
                            : "text-muted"
                        }`}
                      >
                        {item.status === "active" ? "已激活" : "观察中"}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
