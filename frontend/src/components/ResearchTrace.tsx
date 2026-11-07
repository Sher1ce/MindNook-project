import { Check, ChevronDown, ListChecks } from "lucide-react";
import type { ResearchMeta, ResearchStage } from "../api/types";

const liveLabels: Record<string, string> = {
  local_search: "正在检索本地资料…",
  query_rewrite: "正在改写检索词…",
  web_search: "正在联网检索…",
  fetch: "正在阅读网页…",
  generate: "正在整理答案…",
};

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
  return `${stage.stage}-${stage.current ?? ""}-${stage.page ?? ""}-${stage.detail ?? ""}`;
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
    default:
      return detail ? detail.replace(/^正在/, "").replace(/…$/, "") : "研究";
  }
}

type TraceMeta = ResearchMeta & { web_search_skipped_reason?: string | null };

function metaSummary(meta?: TraceMeta): string {
  if (!meta) return "";
  const searches = meta.web_searches ?? 0;
  const pages = meta.pages_read ?? 0;
  if (meta.web_search_used) {
    const parts = [searches ? `联网 ${searches} 次` : "已联网"];
    if (pages) parts.push(`阅读 ${pages} 页`);
    return parts.join(" · ");
  }
  if (searches) {
    return `联网搜索 ${searches} 次 · ${pages ? `阅读 ${pages} 页` : "未采用网页"}`;
  }
  const skipReason = meta.skip_reason ?? meta.web_search_skipped_reason;
  if (skipReason && ["timeout", "error", "fetch_failed", "no_results"].includes(skipReason)) {
    return "联网未采用网页";
  }
  return "仅使用资料库";
}

export function ResearchTrace({ stages = [], meta }: { stages?: ResearchStage[]; meta?: TraceMeta }) {
  const hasMeta = !!meta && (meta.web_search_used === true || (meta.web_searches ?? 0) > 0 || (meta.pages_read ?? 0) > 0);
  if (!stages.length && !hasMeta) return null;
  const entries: { key: string; label: string }[] = [];
  for (const stage of stages) {
    const key = stageKey(stage);
    if (entries[entries.length - 1]?.key === key) continue;
    entries.push({ key, label: stageSummary(stage) });
  }
  const summary = metaSummary(meta);
  return (
    <details className="group mb-3 rounded-row border border-line bg-canvas">
      <summary className="flex cursor-pointer list-none flex-wrap items-center gap-x-2 gap-y-1 px-3 py-2 text-[13px] text-muted [&::-webkit-details-marker]:hidden">
        <ListChecks size={15} aria-hidden="true" className="shrink-0 text-accent" />
        <span className="font-medium text-text">研究过程</span>
        {summary && <span className="num">{summary}</span>}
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
            <span className="min-w-0 break-words">{entry.label}</span>
          </li>
        ))}
        {!entries.length && <li className="text-[13px] text-muted">本次未返回详细过程。</li>}
      </ol>
    </details>
  );
}
