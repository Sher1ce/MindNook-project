import { useEffect, useId, useState, type ReactNode } from "react";
import { CheckCircle2, ChevronDown, ChevronUp, CircleHelp, History, ListChecks, MessageSquareText, XCircle } from "lucide-react";
import { api } from "../api/client";
import type { KnowledgeEvidence } from "../api/types";
import { Button } from "./Button";
import { Spinner } from "./Spinner";

const sourceLabels: Record<string, string> = {
  quiz: "自测",
  photo: "拍照作业",
  lesson: "上课",
  self: "自评",
  review: "复习",
  variant: "变式题",
  explain: "讲明白",
  correction: "订正",
};

function formatEvidenceTime(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString("zh-CN", {
    year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit",
  });
}

function Flag({ tone, children }: { tone: "positive" | "warning" | "negative" | "muted"; children: ReactNode }) {
  const classes = {
    positive: "badge-positive",
    warning: "badge-warning",
    negative: "badge-negative",
    muted: "bg-surface text-muted",
  } as const;
  return <span className={`inline-flex items-center rounded-control px-1.5 py-0.5 text-[13px] leading-5 ${classes[tone]}`}>{children}</span>;
}

function EvidenceRow({ evidence }: { evidence: KnowledgeEvidence }) {
  const graded = typeof evidence.correct === "boolean";
  const correct = evidence.correct === true;
  const usedHint = evidence.used_hint === true;
  const usedAnswer = evidence.used_answer === true;
  const independent = evidence.independent ?? (correct && !usedHint && !usedAnswer);
  const stem = (evidence.question_stem ?? evidence.question_summary ?? "").trim();
  const explanation = evidence.source === "explain";
  // 自评 / 上课 / 讲明白不是作答流水，不显示「独立 / 非独立」，避免误读成判分。
  const answerLike = ["quiz", "photo", "review", "variant", "correction"].includes(evidence.source);
  return <li className="min-w-0 rounded-row border border-line bg-ground p-3">
    <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1.5">
      {graded
        ? correct
          ? <CheckCircle2 size={17} className="shrink-0 text-positive" aria-hidden="true" />
          : <XCircle size={17} className="shrink-0 text-negative" aria-hidden="true" />
        : explanation
          ? <MessageSquareText size={17} className="shrink-0 text-muted" aria-hidden="true" />
          : <CircleHelp size={17} className="shrink-0 text-muted" aria-hidden="true" />}
      <span className={`text-[13px] font-medium ${graded ? (correct ? "text-positive" : "text-negative") : "text-muted"}`}>
        {graded ? (correct ? "答对" : "答错") : explanation ? "已提交" : "未判分"}
      </span>
      <span className="rounded-control bg-surface px-1.5 py-0.5 text-[13px] leading-5 text-text">{sourceLabels[evidence.source] ?? "其他"}</span>
      {answerLike && usedAnswer && <Flag tone="negative">看答案</Flag>}
      {answerLike && usedHint && <Flag tone="warning">提示</Flag>}
      {answerLike && !usedAnswer && !usedHint && independent && <Flag tone="positive">独立</Flag>}
      {answerLike && !usedAnswer && !usedHint && !independent && <Flag tone="muted">非独立</Flag>}
      <time className="num basis-full break-words text-[13px] text-muted sm:ml-auto sm:basis-auto" dateTime={evidence.created_at}>{formatEvidenceTime(evidence.created_at)}</time>
    </div>
    {stem && <p className="mt-2 line-clamp-2 break-words text-[13px] leading-5 text-muted">题干：{stem}</p>}
  </li>;
}

/**
 * 折叠的证据区：展开时才请求，逐条显示来源、对错、独立性、时间与题干摘要。
 * 只展示题干，不展示答案，避免在复习时被剧透。
 */
export function KnowledgeEvidencePanel({ knowledgePointId, count, refreshToken = 0 }: {
  knowledgePointId: string;
  count?: number | null;
  refreshToken?: number;
}) {
  const panelId = useId();
  const [open, setOpen] = useState(false);
  const [rows, setRows] = useState<KnowledgeEvidence[] | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);

  useEffect(() => {
    setOpen(false);
    setRows(null);
    setError("");
  }, [knowledgePointId]);

  useEffect(() => {
    if (!open) return;
    let active = true;
    setLoading(true);
    setError("");
    api.knowledgeEvidence(knowledgePointId)
      .then(data => { if (active) setRows(Array.isArray(data) ? data : []); })
      .catch((cause: unknown) => { if (active) setError(cause instanceof Error ? cause.message : "证据加载失败，请重试"); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [knowledgePointId, open, refreshToken, retry]);

  const countLabel = typeof count === "number" && Number.isFinite(count) ? count : null;
  return <section className="min-w-0 rounded-panel border border-line bg-surface p-3" aria-label="作答证据">
    <button
      type="button"
      aria-expanded={open}
      aria-controls={panelId}
      onClick={() => setOpen(value => !value)}
      className="flex min-h-11 w-full min-w-0 items-center justify-between gap-3 rounded-control px-1 text-left"
    >
      <span className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-0.5 text-sm font-semibold text-text">
        <History size={16} className="shrink-0 text-muted" aria-hidden="true" />
        <span>证据</span>
        {countLabel !== null && <span className="num text-[13px] font-normal text-muted">{countLabel} 条</span>}
      </span>
      {open ? <ChevronUp size={18} className="shrink-0 text-muted" aria-hidden="true" /> : <ChevronDown size={18} className="shrink-0 text-muted" aria-hidden="true" />}
    </button>
    {open && <div id={panelId} className="mt-1 border-t border-line pt-3">
      {loading ? <p role="status" className="flex items-center gap-2 py-2 text-[13px] text-muted"><Spinner />正在读取证据…</p>
        : error ? <div className="space-y-2 py-2"><p role="alert" className="text-[13px] text-negative">{error}</p><Button variant="secondary" className="min-h-11" onClick={() => setRetry(value => value + 1)}>重新加载</Button></div>
        : !rows?.length ? <div className="rounded-row border border-dashed border-control bg-ground px-3 py-4 text-center">
          <ListChecks size={20} className="mx-auto text-muted" aria-hidden="true" />
          <p className="mt-2 text-sm font-medium text-text">还没有作答证据</p>
          <p className="mt-1 text-[13px] leading-5 text-muted">做几道题就会记录证据，答对、提示、看答案都会如实记下。</p>
        </div>
        : <ul className="space-y-2" aria-label="作答证据列表">{rows.map(evidence => <EvidenceRow key={evidence.id} evidence={evidence} />)}</ul>}
    </div>}
  </section>;
}
