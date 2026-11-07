import { useRef, useState } from "react";
import { api } from "../api/client";
import type { ChatMessage, Document, WebCitation } from "../api/types";
import { Button } from "./Button";
import { useToast } from "./Toast";

const skippedMessages: Record<string, string> = {
  hit_local: "本地资料已覆盖，未联网",
  no_config: "未配置 Tavily，未联网",
  timeout: "联网超时，已用资料回答",
  no_results: "联网无结果",
  error: "联网失败，已用资料回答",
};

export function webSearchStatus(message: ChatMessage) {
  if (message.web_search_used) return "本次已联网检索";
  const reason = message.web_search_skipped_reason ?? "";
  return Object.prototype.hasOwnProperty.call(skippedMessages, reason) ? skippedMessages[reason] : null;
}

function safeUrl(value: string) {
  try {
    const url = new URL(value);
    return ["http:", "https:"].includes(url.protocol) ? url.href : null;
  } catch {
    return null;
  }
}

export function WebSources({ citations, onImported }: {
  citations?: WebCitation[];
  onImported: (document: Document) => void;
}) {
  const toast = useToast();
  const pending = useRef(new Set<string>());
  const [importing, setImporting] = useState<string[]>([]);
  const [imported, setImported] = useState<string[]>([]);

  async function ingest(url: string) {
    if (pending.current.has(url) || imported.includes(url)) return;
    pending.current.add(url);
    setImporting((old) => [...old, url]);
    try {
      const document = await api.ingestUrl(url, ["联网"]);
      setImported((old) => [...old, url]);
      onImported(document);
      toast("已导入资料库", "success");
    } catch (error) {
      toast(error);
    } finally {
      pending.current.delete(url);
      setImporting((old) => old.filter((value) => value !== url));
    }
  }

  if (!citations?.length) return null;
  return (
    <details className="mt-4 border-t border-slate-200/70 pt-3">
      <summary className="cursor-pointer text-sm text-slate-600">网页来源（{citations.length}）</summary>
      <ul className="mt-2 space-y-3">
        {citations.map((citation) => {
          const url = safeUrl(citation.url);
          return (
            <li key={`${citation.index}-${citation.url}`} className="flex min-w-0 flex-wrap items-center gap-2 text-sm">
              <span className="num shrink-0 text-slate-600">[W{citation.index}]</span>
              <span className="min-w-0 flex-1 truncate" title={citation.title}>{citation.title}</span>
              <span className="max-w-full truncate text-xs text-slate-600">{citation.domain}</span>
              {url ? (
                <a href={url} target="_blank" rel="noopener noreferrer" className="shrink-0 text-indigo-600 underline underline-offset-2" aria-label={`打开网页：${citation.title}`}>打开</a>
              ) : <span className="text-xs text-slate-600">链接不可用</span>}
              <Button variant="secondary" busy={url !== null && importing.includes(url)} disabled={!url || imported.includes(url)} onClick={() => { if (url) void ingest(url); }}>
                {url && imported.includes(url) ? "已导入" : "导入资料库"}
              </Button>
            </li>
          );
        })}
      </ul>
    </details>
  );
}
