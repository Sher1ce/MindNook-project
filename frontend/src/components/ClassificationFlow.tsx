import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { Classification, ClassificationResponse, ClassificationSelection, Document } from "../api/types";
import { ClassifyConfirm, emptyCandidates } from "./ClassifyConfirm";
import { ClassifyResult } from "./ClassifyResult";
import { useToast } from "./Toast";
import { Button } from "./Button";

export function ClassificationFlow({
  response,
  recordId,
  kind,
  automatic,
  canConfirm = true,
  manualLocked = false,
  onResolved,
  onUpdated,
  onManualApplied,
}: {
  response: ClassificationResponse;
  recordId: string;
  kind: "document" | "question";
  automatic?: boolean;
  canConfirm?: boolean;
  manualLocked?: boolean;
  onResolved?: () => void;
  onUpdated?: () => void | Promise<void>;
  onManualApplied?: (selection: { subject_id: string | null; chapter_id: string | null }) => void;
}) {
  const toast = useToast();
  const doc = kind === "document" && "id" in response ? (response as Document) : undefined;
  const docSubjectId = doc ? (doc.subject_id ?? null) : undefined;
  const docChapterId = doc ? (doc.chapter_id ?? null) : undefined;
  const initial = response.classification;
  const needsConfirmation = Boolean((response.needs_confirmation || initial?.needs_confirmation) && !manualLocked);
  const [userEdited, setUserEdited] = useState(false);
  const [userOpened, setUserOpened] = useState(false);
  const [applyingChapter, setApplyingChapter] = useState(false);
  const [editing, setEditing] = useState(Boolean(needsConfirmation));
  const [appliedScope, setAppliedScope] = useState<{ subject_id: string | null; chapter_id: string | null } | null>(null);
  const [classification, setClassification] = useState<Classification | null>(() => {
    if (manualLocked && doc) {
      return {
        subject_id: doc.subject_id ?? null,
        subject_name: doc.subject_name ?? null,
        chapter_id: doc.chapter_id ?? null,
        chapter_name: doc.chapter_name ?? null,
        auto: false,
        needs_confirmation: false,
      };
    }
    if (!initial || needsConfirmation) return null;
    return initial;
  });

  useEffect(() => {
    if (manualLocked && !userEdited) {
      setEditing(false);
      if (doc) {
        setClassification({
          subject_id: doc.subject_id ?? null,
          subject_name: doc.subject_name ?? null,
          chapter_id: doc.chapter_id ?? null,
          chapter_name: doc.chapter_name ?? null,
          auto: false,
          needs_confirmation: false,
        });
      }
    }
  }, [manualLocked, userEdited, doc]);

  const effectivePersistedSubjectId = appliedScope ? appliedScope.subject_id : docSubjectId;
  const effectivePersistedChapterId = appliedScope ? appliedScope.chapter_id : docChapterId;

  async function confirm(value: ClassificationSelection) {
    if (kind === "document") {
      await api.updateDocument(recordId, {
        subjectId: value.subject_id,
        chapter_id: value.chapter_id,
        knowledge_point_ids: value.knowledge_point_ids,
      });
    } else {
      await api.updateQuestion(recordId, {
        subject_id: value.subject_id,
        chapter_id: value.chapter_id,
        knowledge_point_ids: value.knowledge_point_ids,
      });
    }
    const keepCourseRec = initial?.course_recommendation && value.subject_id === initial.subject_id
      ? initial.course_recommendation
      : (kind === "document" ? null : undefined);
    const next: Classification = {
      ...value,
      auto: false,
      needs_confirmation: false,
      ...(keepCourseRec !== undefined ? { course_recommendation: keepCourseRec } : {}),
    };
    setUserEdited(true);
    setAppliedScope({ subject_id: value.subject_id, chapter_id: value.chapter_id });
    setClassification(next);
    setEditing(false);
    onManualApplied?.({ subject_id: value.subject_id, chapter_id: value.chapter_id });
    onResolved?.();
    // A refresh failure must not make a successful PATCH appear to have failed.
    try {
      const subjects = value.subject_id ? await api.listSubjects() : [];
      const chapters = value.chapter_id ? await api.listChapters(value.subject_id ?? undefined) : [];
      const named = {
        ...next,
        subject_name: subjects.find((s) => s.id === value.subject_id)?.name,
        chapter_name: chapters.find((c) => c.id === value.chapter_id)?.name,
      };
      setClassification(named);
      toast(`已归类到 ${[named.subject_name, named.chapter_name].filter(Boolean).join(" · ") || "未分类"}`, "success");
    } catch (error) { toast(error); }
    try { await onUpdated?.(); } catch (error) { toast(error); }
  }

  async function applySuggestedChapter(chapterId: string) {
    if (kind !== "document" || applyingChapter) return;
    const targetSubjectId = effectivePersistedSubjectId ?? initial?.subject_id ?? null;
    if (!targetSubjectId) return;
    setApplyingChapter(true);
    try {
      await api.updateDocument(recordId, { subjectId: targetSubjectId, chapter_id: chapterId });
      const next: Classification = {
        ...(classification ?? initial ?? {}),
        subject_id: targetSubjectId,
        chapter_id: chapterId,
        auto: false,
        needs_confirmation: false,
      };
      setUserEdited(true);
      setAppliedScope({ subject_id: targetSubjectId, chapter_id: chapterId });
      setClassification(next);
      onManualApplied?.({ subject_id: targetSubjectId, chapter_id: chapterId });
      onResolved?.();
      try {
        const [subjects, chapters] = await Promise.all([
          api.listSubjects(),
          api.listChapters(targetSubjectId),
        ]);
        const subjectName = subjects.find((s) => s.id === targetSubjectId)?.name ?? next.subject_name;
        const chapterName = chapters.find((c) => c.id === chapterId)?.name ?? next.chapter_name;
        setClassification({ ...next, subject_name: subjectName, chapter_name: chapterName });
        toast(`已应用章节 ${[subjectName, chapterName].filter(Boolean).join(" · ")}`, "success");
      } catch (error) { toast(error); }
      try { await onUpdated?.(); } catch (error) { toast(error); }
    } catch (error) {
      toast(error);
    } finally {
      setApplyingChapter(false);
    }
  }

  if (!initial && !needsConfirmation && !classification) return null;

  const suggestionText = [initial?.subject_name, initial?.chapter_name].filter(Boolean).join(" · ");
  const courseRec = initial?.course_recommendation;
  const courseHref = courseRec?.course_id
    ? (courseRec.lesson_id
      ? `/courses/${encodeURIComponent(courseRec.course_id)}/lessons/${encodeURIComponent(courseRec.lesson_id)}`
      : `/courses/${encodeURIComponent(courseRec.course_id)}`)
    : null;

  return (
    <>
      {classification && (
        <ClassifyResult
          classification={classification}
          automatic={Boolean(automatic && classification.auto)}
          persistedSubjectId={effectivePersistedSubjectId}
          persistedChapterId={effectivePersistedChapterId}
          onApplySuggestedChapter={kind === "document" ? applySuggestedChapter : undefined}
          applyingChapter={applyingChapter}
          showCourseRecommendation={kind === "document"}
          onEdit={() => { setUserOpened(true); setEditing(true); }}
        />
      )}
      {!classification && needsConfirmation && (
        <div role="status" className="mb-4 space-y-2 rounded-lg badge-warning p-3 text-sm text-warning">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="min-w-0 flex-1 break-words font-medium">内容已保存，分类待确认</span>
            <Button variant="secondary" className="shrink-0" onClick={() => { setUserOpened(true); setEditing(true); }}>选择分类</Button>
          </div>
          <div className="space-y-1 text-[13px] text-muted">
            <p className="break-words">
              {initial?.degraded
                ? (initial.reason || "分类暂不可用，请手动确认")
                : suggestionText
                  ? `AI 建议（待确认）：${suggestionText}${initial?.reason ? `（${initial.reason}）` : ""}`
                  : (initial?.reason ? `未匹配到明确学科：${initial.reason}` : "暂无明确分类建议，请手动选择")}
            </p>
            {kind === "document" && initial && (
              courseRec && courseRec.course_id && courseHref ? (
                <p className="flex flex-wrap items-center gap-2 break-words">
                  <span>
                    推荐课程：<span className="font-medium text-text">{courseRec.course_title || "对应课程"}</span>
                    {courseRec.lesson_id
                      ? <> · 课时：<span className="font-medium text-text">{courseRec.lesson_title || "对应课时"}</span></>
                      : " · 暂无匹配课时"}
                  </span>
                  <Link to={courseHref} className="font-medium text-accent underline underline-offset-2">
                    {courseRec.lesson_id ? "查看课时" : "查看课程"}
                  </Link>
                </p>
              ) : (
                <p className="break-words">课程建议：暂无匹配的课程或课时</p>
              )
            )}
          </div>
        </div>
      )}
      {editing && (canConfirm || userOpened) && (
        <ClassifyConfirm
          candidates={initial?.candidates ?? response.candidates ?? emptyCandidates}
          initial={classification ?? initial ?? undefined}
          currentSelection={doc ? { subject_id: effectivePersistedSubjectId ?? null, chapter_id: effectivePersistedChapterId ?? null } : undefined}
          onConfirm={confirm}
          onCancel={() => { setEditing(false); setUserOpened(false); onResolved?.(); }}
        />
      )}
    </>
  );
}
