import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { ArrowRight, BookOpen } from "lucide-react";
import { api, ApiError } from "../../api/client";
import type { MicroLessonProposal } from "../../api/types";
import { useToast } from "../Toast";

interface MicroLessonProposalCardProps {
  proposal: MicroLessonProposal;
  disabled?: boolean;
  onDismiss?: () => void;
}

function resolveMicroLessonHref(
  proposal: MicroLessonProposal,
  accepted?: { action_href?: string | null; route?: string | null; course_id?: string | null; lesson_id?: string | null; session_id?: string | null },
): string {
  const direct = accepted?.action_href ?? accepted?.route ?? proposal.action_href;
  if (direct && direct.startsWith("/")) return direct;
  const courseId = accepted?.course_id ?? proposal.course_id;
  const lessonId = accepted?.lesson_id ?? proposal.lesson_id;
  if (courseId && lessonId) return `/courses/${encodeURIComponent(courseId)}/lessons/${encodeURIComponent(lessonId)}`;
  if (courseId) return `/courses/${encodeURIComponent(courseId)}`;
  const sessionId = accepted?.session_id ?? proposal.session_id;
  if (sessionId) return `/teaching/${encodeURIComponent(sessionId)}`;
  return "/courses";
}

/**
 * 场景 1 · 对话卡点微课提议卡：
 * 左侧 3px 松烟黛青竖条，展示「3 分诊断 · 7 分讲解 · 5 分验证」，零阻断弹窗。
 */
export function MicroLessonProposalCard({
  proposal,
  disabled = false,
  onDismiss,
}: MicroLessonProposalCardProps) {
  const navigate = useNavigate();
  const toast = useToast();
  const [busy, setBusy] = useState<"accept" | "dismiss" | null>(null);
  const [dismissed, setDismissed] = useState(proposal.status === "dismissed");

  if (dismissed) return null;

  const suggestionId = proposal.suggestion_id ?? proposal.id;
  const diagnoseMin = proposal.diagnose_minutes ?? 3;
  const explainMin = proposal.explain_minutes ?? 7;
  const verifyMin = proposal.verify_minutes ?? 5;

  async function handleAccept() {
    if (disabled || busy) return;
    setBusy("accept");
    try {
      const result = suggestionId
        ? await api.acceptTeachingSuggestion(suggestionId)
        : undefined;
      onDismiss?.();
      navigate(resolveMicroLessonHref(proposal, result));
    } catch (error) {
      if (error instanceof ApiError && [404, 405, 501].includes(error.status)) {
        navigate(resolveMicroLessonHref(proposal));
      } else {
        toast(error);
      }
    } finally {
      setBusy(null);
    }
  }

  async function handleDismiss() {
    if (disabled || busy) return;
    setBusy("dismiss");
    try {
      if (suggestionId) {
        await api.dismissTeachingSuggestion(suggestionId);
      }
    } catch (error) {
      if (!(error instanceof ApiError && [404, 405, 501].includes(error.status))) {
        toast(error);
      }
    } finally {
      setBusy(null);
      setDismissed(true);
      onDismiss?.();
    }
  }

  return (
    <aside
      aria-label="针对性微课提议"
      className="mn-msg-enter mn-card-lift mt-2.5 rounded-row border border-line border-l-[3px] border-l-accent bg-ground px-3.5 py-3 shadow-card"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="inline-flex items-center gap-1.5 text-[12px] font-medium text-accent">
          <BookOpen size={13} aria-hidden="true" />
          卡点微课提议
          {proposal.subject_name && (
            <span className="rounded-full bg-surface px-2 py-0.5 text-[11px] font-normal text-muted">
              {proposal.subject_name}
            </span>
          )}
        </span>
        <span className="num text-[12px] text-muted">
          {diagnoseMin} 分诊断 · {explainMin} 分讲解 · {verifyMin} 分验证
        </span>
      </div>

      <p className="mt-1.5 text-[14px] font-medium leading-snug text-text">
        {proposal.title}
      </p>
      {proposal.reason && (
        <p className="mt-1 text-[13px] leading-relaxed text-muted">
          {proposal.reason}
        </p>
      )}

      <div className="mt-3 flex flex-wrap items-center gap-2">
        <button
          type="button"
          disabled={disabled || busy !== null}
          onClick={() => void handleAccept()}
          className="mn-press button-primary inline-flex h-8 items-center gap-1.5 rounded-control px-3 text-[13px] font-medium disabled:opacity-50"
        >
          <span>{busy === "accept" ? "开启中…" : "一键开启微课"}</span>
          <ArrowRight size={13} aria-hidden="true" />
        </button>
        <button
          type="button"
          disabled={disabled || busy !== null}
          onClick={() => void handleDismiss()}
          className="mn-press inline-flex h-8 items-center rounded-control px-2.5 text-[13px] text-muted transition-colors hover:bg-surface hover:text-text disabled:opacity-50"
        >
          暂不需要
        </button>
      </div>
    </aside>
  );
}
