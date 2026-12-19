import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { BookOpen, X } from "lucide-react";
import { api, ApiError } from "../../api/client";
import type { CourseDraftSuggestion, TeachingSuggestion } from "../../api/types";
import { useToast } from "../Toast";

export const COURSE_DRAFTS_CHANGED_EVENT = "mindnook:course-drafts-changed";

export function notifyCourseDraftsChanged(): void {
  if (typeof window !== "undefined") {
    window.dispatchEvent(new CustomEvent(COURSE_DRAFTS_CHANGED_EVENT));
  }
}

function toCourseDraft(item: TeachingSuggestion): CourseDraftSuggestion {
  return {
    id: item.id,
    suggestion_id: item.id,
    title: item.title,
    subject_id: item.subject_id ?? null,
    subject_name: item.subject_name ?? null,
    document_id: item.document_id ?? null,
    document_title: item.document_title ?? null,
    course_id: item.course_id ?? null,
    lesson_count: item.lesson_count ?? null,
    reason: item.reason ?? item.summary ?? null,
    action_href: item.action_href ?? null,
    status: item.status,
    created_at: item.created_at ?? null,
  };
}

interface CourseDraftBannerProps {
  initialDrafts?: CourseDraftSuggestion[];
  subjectId?: string | null;
  refreshKey?: number;
  className?: string;
}

/**
 * 场景 2 · 传资料自动备课草稿条：
 * 单行紧凑（≤44px），松烟黛青主按钮「一键开读」+「忽略」，无草稿时静默隐藏。
 */
export function CourseDraftBanner({
  initialDrafts,
  subjectId,
  refreshKey = 0,
  className = "",
}: CourseDraftBannerProps) {
  const navigate = useNavigate();
  const toast = useToast();
  const [drafts, setDrafts] = useState<CourseDraftSuggestion[]>(() =>
    (initialDrafts ?? []).filter((item) => item.status !== "dismissed" && item.status !== "accepted"),
  );
  const [dismissedIds, setDismissedIds] = useState<Set<string>>(() => new Set());
  const [busyId, setBusyId] = useState<string | null>(null);

  useEffect(() => {
    if (!initialDrafts) return;
    setDrafts(initialDrafts.filter((item) => item.status !== "dismissed" && item.status !== "accepted"));
  }, [initialDrafts]);

  const fetchDrafts = useCallback(async () => {
    try {
      const items = await api.listTeachingSuggestions({
        status: "pending",
        ...(subjectId && subjectId !== "none" ? { subjectId } : {}),
      });
      const courseDrafts = items.filter(
        (item) => item.kind === "chapter_course" || item.kind === "course_draft",
      );
      setDrafts(courseDrafts.map(toCourseDraft));
    } catch {
      /* 静默降级：不弹红框 */
    }
  }, [subjectId]);

  useEffect(() => {
    if (initialDrafts === undefined || refreshKey > 0) {
      void fetchDrafts();
    }
  }, [fetchDrafts, initialDrafts, refreshKey]);

  useEffect(() => {
    const onChanged = () => { void fetchDrafts(); };
    window.addEventListener(COURSE_DRAFTS_CHANGED_EVENT, onChanged);
    return () => window.removeEventListener(COURSE_DRAFTS_CHANGED_EVENT, onChanged);
  }, [fetchDrafts]);

  const active = drafts.find((item) => !dismissedIds.has(item.id));
  if (!active) return null;

  const current = active;
  const suggestionId = current.suggestion_id ?? current.id;
  const isBusy = busyId === current.id;

  async function handleAccept() {
    if (isBusy) return;
    setBusyId(current.id);
    try {
      const result = await api.acceptTeachingSuggestion(suggestionId);
      const target = result.action_href
        ?? result.route
        ?? (result.course_id ? `/courses/${encodeURIComponent(result.course_id)}` : null)
        ?? current.action_href
        ?? (current.course_id ? `/courses/${encodeURIComponent(current.course_id)}` : "/courses");
      setDismissedIds((old) => new Set(old).add(current.id));
      navigate(target);
    } catch (error) {
      if (error instanceof ApiError && [404, 405, 501].includes(error.status)) {
        const fallback = current.action_href ?? (current.course_id ? `/courses/${encodeURIComponent(current.course_id)}` : "/courses");
        navigate(fallback);
      } else {
        toast(error);
      }
    } finally {
      setBusyId(null);
    }
  }

  async function handleDismiss() {
    if (isBusy) return;
    setBusyId(current.id);
    try {
      await api.dismissTeachingSuggestion(suggestionId);
    } catch (error) {
      if (!(error instanceof ApiError && [404, 405, 501].includes(error.status))) {
        toast(error);
      }
    } finally {
      setBusyId(null);
      setDismissedIds((old) => new Set(old).add(current.id));
    }
  }

  const meta = [
    active.subject_name,
    active.lesson_count ? `${active.lesson_count} 讲` : null,
  ].filter(Boolean).join(" · ");

  return (
    <div
      role="status"
      aria-label="自动备课草稿"
      className={`flex h-10 max-h-[44px] min-w-0 items-center gap-2 rounded-row border border-accent/25 bg-accent-soft/55 px-3 text-[13px] ${className}`.trim()}
    >
      <BookOpen size={14} className="shrink-0 text-accent" aria-hidden="true" />
      <span className="min-w-0 flex-1 truncate text-text">
        <span className="font-medium text-accent">备课草稿</span>
        <span className="mx-1.5 text-muted">·</span>
        <span>{active.title}</span>
        {meta && <span className="ml-1.5 hidden text-[12px] text-muted sm:inline">({meta})</span>}
      </span>
      <button
        type="button"
        disabled={isBusy}
        onClick={() => void handleAccept()}
        className="button-primary inline-flex h-7 shrink-0 items-center rounded-control px-2.5 text-[12px] font-medium disabled:opacity-50"
      >
        {isBusy ? "开启中…" : "一键开读"}
      </button>
      <button
        type="button"
        disabled={isBusy}
        onClick={() => void handleDismiss()}
        aria-label="忽略此备课草稿"
        className="inline-flex h-7 shrink-0 items-center gap-0.5 rounded-control px-2 text-[12px] text-muted transition-colors hover:bg-ground/70 hover:text-text disabled:opacity-50"
      >
        <span className="hidden sm:inline">忽略</span>
        <X size={13} aria-hidden="true" />
      </button>
    </div>
  );
}
