import {
  Brain, Check, ChevronDown, ClipboardCheck, Database, Globe, Layers, ListChecks, Sparkles, Terminal, Wrench,
} from "lucide-react";
import type { ResearchMeta, ResearchStage } from "../api/types";

const liveLabels: Record<string, string> = {
  local_search: "正在检索本地资料…",
  query_rewrite: "正在改写检索词…",
  web_search: "正在联网检索…",
  fetch: "正在阅读网页…",
  generate: "正在整理答案…",
  agent_tools: "正在调用学习工具…",
};

interface ToolVisual {
  label: string;
  Icon: typeof Wrench;
}

const TOOL_VISUALS: Record<string, ToolVisual> = {
  search_chunks: { label: "检索资料片段", Icon: Database },
  get_topic_snapshot: { label: "拉取主题快照", Icon: Layers },
  run_code_sandbox: { label: "沙盒演算验证", Icon: Terminal },
  web_search: { label: "联网检索", Icon: Globe },
  list_mistakes: { label: "查错题记录", Icon: ClipboardCheck },
  pull_mistake_drill: { label: "抽薄弱点微练", Icon: ClipboardCheck },
  query_wisdom_spine: { label: "查智慧主干", Icon: Brain },
  record_learner_memory: { label: "沉淀学习记忆", Icon: Brain },
  suggest_workspace_actions: { label: "生成行动建议", Icon: Sparkles },
};

function toolVisual(name: string): ToolVisual {
  if (TOOL_VISUALS[name]) return TOOL_VISUALS[name];
  if (name.includes("mistake") || name.includes("quiz") || name.includes("review")) {
    return { label: name, Icon: ClipboardCheck };
  }
  if (name.includes("memory") || name.includes("wisdom") || name.includes("knowledge")) {
    return { label: name, Icon: Brain };
  }
  if (name.includes("doc") || name.includes("chunk") || name.includes("search")) {
    return { label: name, Icon: Database };
  }
  return { label: name, Icon: Wrench };
}

export function stageText(stage: ResearchStage): string {
  const detail = stage.detail?.trim();
  if (stage.stage === "web_search") {
    if (stage.current !== undefined && stage.total !== undefined) {
      return `正在联网（${stage.current}/${stage.total}）…`;
    }
    return detail || liveLabels.web_search;
  }
  if (stage.stage === "fetch") {
    const page = stage.page ?? stage.current;
    if (page !== undefined) return `正在阅读第 ${page} 页…`;
    return detail || liveLabels.fetch;
  }
  return detail || liveLabels[stage.stage] || "正在研究…";
}

export function stageKey(stage: ResearchStage | null): string {
  if (!stage) return "preparing";
  const tools = stage.tools?.join(",") ?? "";
  return `${stage.stage}-${stage.current ?? ""}-${stage.page ?? ""}-${tools}-${stage.detail ?? ""}`;
}

function stageSummary(stage: ResearchStage): string {
  const detail = stage.detail?.trim();
  switch (stage.stage) {
    case "local_search":
      return "检索本地资料";
    case "query_rewrite":
      return "改写检索词";
    case "web_search":
      if (stage.current !== undefined && stage.total !== undefined) return `联网检索（${stage.current}/${stage.total}）`;
      if (detail) return detail.replace(/^正在/, "").replace(/…$/, "");
      return "联网检索";
    case "fetch": {
      const page = stage.page ?? stage.current;
      if (page !== undefined) return `阅读第 ${page} 页`;
      if (detail) return detail.replace(/^正在/, "").replace(/…$/, "");
      return "阅读网页";
    }
    case "generate":
      return "整理答案";
    case "agent_tools":
      return detail ? detail.replace(/^正在/, "").replace(/…$/, "") : "调用学习工具";
    default:
      return detail ? detail.replace(/^正在/, "").replace(/…$/, "") : "研究";
  }
}

type TraceMeta = ResearchMeta & { web_search_skipped_reason?: string | null };

function metaSummary(meta?: TraceMeta, toolCount = 0): string {
  const parts: string[] = [];
  if (toolCount > 0) parts.push(`调用 ${toolCount} 项工具`);
  if (!meta) return parts.join(" · ");
  const searches = meta.web_searches ?? 0;
  const pages = meta.pages_read ?? 0;
  if (meta.web_search_used) {
    parts.push(searches ? `联网 ${searches} 次` : "已联网");
    if (pages) parts.push(`阅读 ${pages} 页`);
    return parts.join(" · ");
  }
  if (searches) {
    parts.push(`联网搜索 ${searches} 次`, pages ? `阅读 ${pages} 页` : "未采用网页");
    return parts.join(" · ");
  }
  const skipReason = meta.skip_reason ?? meta.web_search_skipped_reason;
  if (skipReason && ["timeout", "error", "fetch_failed", "no_results"].includes(skipReason)) {
    parts.push("联网未采用网页");
    return parts.join(" · ");
  }
  parts.push("仅使用资料库");
  return parts.join(" · ");
}

export function ResearchTrace({ stages = [], meta }: { stages?: ResearchStage[]; meta?: TraceMeta }) {
  const hasMeta = !!meta && (meta.web_search_used === true || (meta.web_searches ?? 0) > 0 || (meta.pages_read ?? 0) > 0);
  if (!stages.length && !hasMeta) return null;
  const entries: { key: string; label: string; tools: string[] }[] = [];
  const uniqueTools = new Set<string>();
  for (const stage of stages) {
    const key = stageKey(stage);
    if (entries[entries.length - 1]?.key === key) continue;
    const tools = stage.tools ?? [];
    tools.forEach((t) => uniqueTools.add(t));
    entries.push({ key, label: stageSummary(stage), tools });
  }
  const summary = metaSummary(meta, uniqueTools.size);
  return (
    <details className="group mb-3 rounded-row border border-line bg-canvas/90 transition-colors hover:border-control">
      <summary className="flex cursor-pointer list-none flex-wrap items-center gap-x-2 gap-y-1 px-3 py-2 text-[13px] text-muted [&::-webkit-details-marker]:hidden">
        <ListChecks size={15} aria-hidden="true" className="shrink-0 text-accent" />
        <span className="font-medium text-text">研究过程</span>
        {summary && <span className="num text-xs text-muted">{summary}</span>}
        <ChevronDown
          size={15}
          aria-hidden="true"
          className="ml-auto shrink-0 transition-transform duration-150 ease-out group-open:rotate-180"
        />
      </summary>
      <ol className="space-y-2 border-t border-line px-3 py-3">
        {entries.map((entry, index) => (
          <li key={`${entry.key}-${index}`} className="flex items-start gap-2 text-[13px] text-muted">
            <Check size={14} aria-hidden="true" className="mt-0.5 shrink-0 text-positive" />
            <div className="min-w-0 flex-1 space-y-1.5">
              <span className="block break-words text-text/90">{entry.label}</span>
              {entry.tools.length > 0 && (
                <div className="flex flex-wrap gap-1.5">
                  {entry.tools.map((toolName) => {
                    const { label, Icon } = toolVisual(toolName);
                    return (
                      <span
                        key={toolName}
                        className="inline-flex items-center gap-1 rounded-full border border-line bg-ground px-2 py-0.5 text-[11px] font-medium text-muted"
                      >
                        <Icon size={11} className="shrink-0 text-accent" aria-hidden="true" />
                        <span>{label}</span>
                      </span>
                    );
                  })}
                </div>
              )}
            </div>
          </li>
        ))}
        {!entries.length && <li className="text-[13px] text-muted">本次未返回详细过程。</li>}
      </ol>
    </details>
  );
}
