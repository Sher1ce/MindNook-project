import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { Document, DocumentSummary } from "../api/types";
import { Button } from "./Button";
import { MarkdownAnswer } from "./MarkdownAnswer";
import { KnowledgeChips } from "./KnowledgeDetails";
import { Skeleton } from "./Skeleton";

export function DocumentSummarySection({ document, onStatus }: { document: Document; onStatus: (status: DocumentSummary["status"]) => void }) {
  const [data, setData] = useState<DocumentSummary>({ status: document.summary_status ?? "none", summary: null, knowledge_points: [] });
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    let active = true;
    setLoading(true);
    api.getDocumentSummary(document.id).then((result) => { if (active) { setData(result); setError(""); } }).catch((error: unknown) => { if (active) setError(error instanceof Error ? error.message : "摘要加载失败"); }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [document.id, retry]);
  async function generate() {
    if (busy) return;
    setBusy(true); setError("");
    try {
      const result = await api.summarizeDocument(document.id);
      setData({ ...result, status: "ready" });
      onStatus("ready");
    } catch (error) {
      setError(error instanceof Error ? error.message : "摘要生成失败");
      setData((old) => ({ ...old, status: "failed" }));
      onStatus("failed");
    } finally { setBusy(false); }
  }
  return <section className="mt-6 space-y-4 border-t border-slate-200/70 pt-5" aria-busy={busy}>
    <h3 className="font-semibold">AI 摘要与知识点</h3>
    {loading ? <Skeleton /> : <>
      {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
      {data.status === "ready" && !busy && <><MarkdownAnswer content={data.summary || "暂无摘要正文"} /><KnowledgeChips points={data.knowledge_points} /></>}
      {data.status === "failed" && <p className="text-sm text-red-600">AI 摘要生成失败，请重试。</p>}
      {error && data.status !== "failed" ? <Button onClick={() => setRetry((n) => n + 1)}>重新加载摘要</Button> : data.status !== "ready" && <Button busy={busy} disabled={document.status !== "ready"} onClick={() => void generate()}>{busy ? "正在分析资料…" : data.status === "failed" ? "重试" : "生成 AI 摘要与知识点"}</Button>}
      {busy && <p role="status" className="num text-xs text-slate-500">预计需要 10–20 秒，请稍候</p>}
    </>}
  </section>;
}
