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
import { Star, ArrowRight } from "lucide-react";
import { masteryTone, subjectStyle } from "../utils/colors";
import { useCartoonTheme } from "../hooks/useCartoonTheme";
import { useQuickAskRegister } from "./quickAsk/QuickAskContext";
import { UnderstandingState } from "./UnderstandingState";

export function MasteryBar({ value, decorated = false }: { value: number; decorated?: boolean }) {
  const mastery = Number.isFinite(value) ? Math.max(0, Math.min(100, value)) : 0;
  return <div className="flex items-center gap-3">
    <div className="relative h-[52px] w-[52px] shrink-0">
      <svg role="progressbar" aria-label="掌握度" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(mastery)} viewBox="0 0 40 40" width="52" height="52">
        {decorated && (
          <circle
            cx="20" cy="20" r="18.2" fill="none"
            stroke="var(--subject-color, var(--muted))" strokeWidth="1.2"
            strokeDasharray="2 2.8" opacity=".55"
          />
        )}
        <circle cx="20" cy="20" r="16" fill="none" stroke="var(--ring-track)" strokeWidth="3.5" />
        <circle cx="20" cy="20" r="16" fill="none" stroke={`var(--${masteryTone(mastery)})`} strokeWidth="3.5" strokeLinecap="round" pathLength="100" strokeDasharray={`${mastery} 100`} transform="rotate(-90 20 20)" className="animate-ring-fill" />
      </svg>
      <span className="num absolute inset-0 flex items-center justify-center text-[13px] font-semibold text-text">{Math.round(mastery)}</span>
    </div>
    <p className="num text-sm text-muted">掌握度 <span className="font-medium text-text">{mastery.toFixed(1)}%</span></p>
  </div>;
}

export function ImportanceBlocks({ value }: { value: number }) {
  const cartoon = useCartoonTheme();
  const importance = Number.isFinite(value) ? Math.max(0, Math.min(5, Math.round(value))) : 0;
  if (cartoon) {
    return <div className="flex items-center gap-2" role="img" aria-label={`重要度 ${importance} / 5`}>
      <span className="text-[13px] text-muted">重要度</span>
      <span
        className="cartoon-pop inline-flex items-center gap-1.5 rounded-full px-2.5 py-1"
        style={{ background: "color-mix(in srgb, var(--star, #ffca3a) 24%, white)" }}
      >
        <span className="flex items-center gap-0.5" aria-hidden="true">
          {Array.from({ length: 5 }, (_, index) => (
            <Star
              key={index}
              size={13}
              strokeWidth={2.4}
              style={{ color: index < importance ? "#a96b00" : "var(--control-border)" }}
              fill={index < importance ? "currentColor" : "none"}
            />
          ))}
        </span>
        <span className="num text-[12px] font-bold" style={{ color: "var(--xp-ink, #3d2b00)" }}>{importance}/5</span>
      </span>
    </div>;
  }
  return <div className="flex items-center gap-2" role="img" aria-label={`重要度 ${importance} / 5`}>
    <span className="text-[13px] text-muted">重要度 {importance} / 5</span>
    <span className="flex gap-0.5" aria-hidden="true">
      {Array.from({ length: 5 }, (_, index) => (
        <Star key={index} size={14} className={index < importance ? "text-warning" : "text-control"} fill={index < importance ? "currentColor" : "none"} />
      ))}
    </span>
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
  // 知识点详情是「问 AI」上下文的主要来源；页面级 FAB 读取这份登记。
  useQuickAskRegister(detail ? {
    knowledge_point_id: detail.id,
    ...(detail.subject_id ? { subject_id: detail.subject_id } : {}),
    label: detail.name,
    mastery: detail.mastery,
  } : { knowledge_point_id: id }, 2);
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
      <UnderstandingState status={detail.understanding_status} mastery={detail.mastery} />
      <p className="text-xs text-muted">累计独立答对至少 2 次后开始升级；独立答对 +1，使用提示或答案 −1，间隔至少 24 小时的独立复测通过 +2。熟练掌握还需最近 3 次均独立答对。</p>
      <MarkdownAnswer content={detail.detail || "暂无完整解析"} />
      <section>
        <h3 className="mb-2 font-semibold">来源资料</h3>
        {detail.documents.length ? <ul className="space-y-2">{detail.documents.map((doc) => <li key={doc.id}><Link className="text-sm text-accent underline" to={`/library?subject=${encodeURIComponent(detail.subject_id ?? "none")}`}>{doc.title}</Link></li>)}</ul> : <p className="text-sm text-muted">暂无来源资料</p>}
      </section>
      <section><h3 className="mb-2 font-semibold">关联错题</h3>{detail.questions.length ? <ul className="space-y-3">{detail.questions.map((question) => <li key={question.id} className="rounded-lg bg-canvas p-3"><p className="whitespace-pre-wrap break-words text-sm">{question.stem}</p><p className="num mt-1 text-[13px] text-negative">错 {question.wrong_count} 次</p></li>)}</ul> : <p className="text-sm text-muted">暂无关联错题</p>}</section>
      {onReviewed ? <div className="space-y-3"><Button busy={saving} className="w-full min-h-12 text-[15px] font-semibold" onClick={() => void reviewed()}>学会啦，下一张 <ArrowRight size={16} aria-hidden="true" /></Button>{saveError && <p role="alert" className="text-sm text-negative">{saveError}</p>}</div> : <Link to="/review" className="button-primary inline-flex min-h-12 w-full items-center justify-center gap-1.5 rounded-control px-4 text-[15px] font-semibold">去复习 <ArrowRight size={16} aria-hidden="true" /></Link>}
    </div>}
  </Modal>;
}
