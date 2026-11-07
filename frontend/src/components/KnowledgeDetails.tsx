import { EmptyState } from "./EmptyState";
import { useToast } from "./Toast";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { KpDetail } from "../api/types";
import { Modal } from "./Modal";
import { MarkdownAnswer } from "./MarkdownAnswer";
import { Button } from "./Button";
import { Skeleton } from "./Skeleton";
import type { CSSProperties } from "react";
import { masteryTone, subjectStyle } from "../utils/colors";

export function MasteryBar({ value }: { value: number }) {
  const mastery = Number.isFinite(value) ? Math.max(0, Math.min(100, value)) : 0;
  return <div className="flex items-center gap-3">
    <svg role="progressbar" aria-label="掌握度" aria-valuemin={0} aria-valuemax={100} aria-valuenow={mastery} viewBox="0 0 40 40" width="40" height="40" className="shrink-0">
      <circle cx="20" cy="20" r="16" fill="none" stroke="var(--border)" strokeWidth="3" />
      <circle cx="20" cy="20" r="16" fill="none" stroke={`var(--${masteryTone(mastery)})`} strokeWidth="3" pathLength="100" strokeDasharray={`${mastery} 100`} transform="rotate(-90 20 20)" />
    </svg>
    <p className="num text-sm text-muted">掌握度 <span className="font-medium text-text">{mastery.toFixed(1)}%</span></p>
  </div>;
}

export function ImportanceBlocks({ value }: { value: number }) {
  const importance = Number.isFinite(value) ? Math.max(0, Math.min(5, Math.round(value))) : 0;
  return <div className="flex items-center gap-2" role="img" aria-label={`重要度 ${importance} / 5`}>
    <span aria-hidden="true" className="text-xs text-muted">重要度 {importance} / 5</span>
    <span className="flex gap-1">{Array.from({ length: 5 }, (_, index) => <span key={index} aria-hidden="true" style={{ "--importance-strength": `${40 + index * 15}%` } as CSSProperties} className={`h-2 w-2 rounded-sm ${index < importance ? "importance-block" : "bg-rule"}`} />)}</span>
  </div>;
}

export function KnowledgeChips({ points }: { points: { id: string; name: string }[] }) {
  return <div className="flex flex-wrap gap-2">{points.map((point) => <Link key={point.id} to={`/knowledge?kp=${encodeURIComponent(point.id)}`} className="rounded-full bg-surface px-3 py-1 text-[13px] text-accent hover:bg-surface">{point.name}</Link>)}</div>;
}

export function KnowledgeDetails({ id, onClose, onReviewed }: { id: string; onClose: () => void; onReviewed?: () => Promise<void> }) {
  const toast = useToast();
  const [detail, setDetail] = useState<KpDetail | null>(null);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState("");
  async function reviewed() {
    if (!onReviewed || saving) return;
    setSaving(true); setSaveError("");
    try { await onReviewed(); }
    catch (cause) { setSaveError(cause instanceof Error ? cause.message : "保存失败，请重试"); }
    finally { setSaving(false); }
  }
  useEffect(() => {
    let active = true;
    setDetail(null);
    setError("");
    api.getKnowledgePoint(id).then((data) => { if (active) setDetail(data); }).catch((error: unknown) => { if (active) { toast(error); setError(error instanceof Error ? error.message : "加载失败"); } });
    return () => { active = false; };
  }, [id, retry, toast]);
  return <Modal title={detail?.name ?? "知识点详情"} onClose={() => { if (!saving) onClose(); }}>
    {error ? <EmptyState title="知识点详情加载失败" description={error} action={<Button onClick={() => setRetry((n) => n + 1)}>重试</Button>} /> : !detail ? <Skeleton /> : <div className="space-y-5" style={subjectStyle(detail.subject_id)}>
      <p className="flex items-center gap-2 text-sm text-muted"><span className="subject-dot" aria-hidden="true" />{detail.subject_name || "未分类"}</p>
      <ImportanceBlocks value={detail.importance} />
      <p className="text-sm text-muted">{detail.summary}</p>
      <MasteryBar value={detail.mastery} />
      <MarkdownAnswer content={detail.detail || "暂无完整解析"} />
      <section>
        <h3 className="mb-2 font-semibold">来源资料</h3>
        {detail.documents.length ? <ul className="space-y-2">{detail.documents.map((doc) => <li key={doc.id}><Link className="text-sm text-accent underline" to={`/library?subject=${encodeURIComponent(detail.subject_id ?? "none")}`}>{doc.title}</Link></li>)}</ul> : <p className="text-sm text-muted">暂无来源资料</p>}
      </section>
      <section><h3 className="mb-2 font-semibold">关联错题</h3>{detail.questions.length ? <ul className="space-y-3">{detail.questions.map((question) => <li key={question.id} className="rounded-lg bg-canvas p-3"><p className="whitespace-pre-wrap break-words text-sm">{question.stem}</p><p className="num mt-1 text-[13px] text-negative">错 {question.wrong_count} 次</p></li>)}</ul> : <p className="text-sm text-muted">暂无关联错题</p>}</section>
      {onReviewed ? <div className="space-y-3"><Button busy={saving} onClick={() => void reviewed()}>已复习，继续</Button>{saveError && <p role="alert" className="text-sm text-negative">{saveError}</p>}</div> : <Link to="/review" className="inline-block rounded-control bg-accent px-4 py-2 text-sm text-white">去复习</Link>}
    </div>}
  </Modal>;
}
