import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { Classification } from "../api/types";
import { Button } from "./Button";

export function ClassifyResult({
  classification,
  onEdit,
  automatic = false,
  persistedSubjectId,
  persistedChapterId,
  onApplySuggestedChapter,
  applyingChapter = false,
  showCourseRecommendation = false,
}: {
  classification: Classification;
  onEdit: () => void;
  automatic?: boolean;
  persistedSubjectId?: string | null;
  persistedChapterId?: string | null;
  onApplySuggestedChapter?: (chapterId: string) => void | Promise<void>;
  applyingChapter?: boolean;
  showCourseRecommendation?: boolean;
}) {
  const effectiveSubjectId = persistedSubjectId !== undefined ? persistedSubjectId : (classification.subject_id ?? null);
  const effectiveChapterId = persistedChapterId !== undefined ? persistedChapterId : (classification.chapter_id ?? null);
  const suggestedChapterId = classification.chapter_id ?? null;
  const hasSuggestedChapter = Boolean(
    showCourseRecommendation &&
    suggestedChapterId &&
    persistedChapterId !== undefined &&
    persistedChapterId !== suggestedChapterId &&
    (!effectiveSubjectId || !classification.subject_id || effectiveSubjectId === classification.subject_id),
  );
  const [names, setNames] = useState({ subject: "", chapter: "", suggestedChapter: "" });

  useEffect(() => {
    let active = true;
    const needSubjects = Boolean(
      effectiveSubjectId && (effectiveSubjectId !== classification.subject_id || !classification.subject_name),
    );
    const needChapters = Boolean(
      (effectiveChapterId && (effectiveChapterId !== classification.chapter_id || !classification.chapter_name)) ||
      (hasSuggestedChapter && !classification.chapter_name),
    );
    void Promise.all([
      needSubjects ? api.listSubjects() : Promise.resolve([]),
      needChapters ? api.listChapters(effectiveSubjectId ?? undefined) : Promise.resolve([]),
    ]).then(([subjects, chapters]) => {
      if (!active) return;
      const candidateChapters = classification.candidates?.chapters ?? [];
      const findChapter = (id: string | null) =>
        chapters.find((c) => c.id === id)?.name
        || candidateChapters.find((c) => c.id === id)?.name
        || "";
      const candidateSubjects = classification.candidates?.subjects ?? [];
      setNames({
        subject: subjects.find((s) => s.id === effectiveSubjectId)?.name
          || candidateSubjects.find((s) => s.id === effectiveSubjectId)?.name
          || "",
        chapter: effectiveChapterId ? findChapter(effectiveChapterId) : "",
        suggestedChapter: suggestedChapterId ? findChapter(suggestedChapterId) : "",
      });
    }).catch(() => {});
    return () => { active = false; };
  }, [classification, effectiveSubjectId, effectiveChapterId, hasSuggestedChapter, suggestedChapterId]);

  const subjectLabel = effectiveSubjectId
    ? (effectiveSubjectId === classification.subject_id ? classification.subject_name : "") || names.subject || "所选学科"
    : "";
  const chapterLabel = effectiveChapterId
    ? (effectiveChapterId === classification.chapter_id ? classification.chapter_name : "") || names.chapter
    : "";
  const suggestedChapterLabel = hasSuggestedChapter
    ? classification.chapter_name || names.suggestedChapter || "推荐章节"
    : "";

  const rec = classification.course_recommendation;
  const courseHref = rec?.course_id
    ? (rec.lesson_id
      ? `/courses/${encodeURIComponent(rec.course_id)}/lessons/${encodeURIComponent(rec.lesson_id)}`
      : `/courses/${encodeURIComponent(rec.course_id)}`)
    : null;

  return (
    <div role="status" className="mb-4 space-y-2 rounded-lg border border-positive badge-positive p-3 text-sm text-positive">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <span className="min-w-0 flex-1 break-words">
          {effectiveSubjectId
            ? `${automatic ? "已自动归到" : "已归到"} ${[subjectLabel, chapterLabel].filter(Boolean).join(" · ")}`
            : "已保存（未归属学科）"}
        </span>
        <Button variant="secondary" className="shrink-0" onClick={onEdit}>修改</Button>
      </div>
      {showCourseRecommendation && (
        <div className="space-y-1.5 border-t border-positive/20 pt-2 text-[13px] text-text">
          {hasSuggestedChapter && suggestedChapterId ? (
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="min-w-0 flex-1 break-words text-muted">
                建议章节：<span className="font-medium text-text">{suggestedChapterLabel}</span>
              </span>
              {onApplySuggestedChapter && (
                <Button
                  variant="secondary"
                  className="!min-h-8 shrink-0 !px-2.5 text-xs"
                  busy={applyingChapter}
                  onClick={() => void onApplySuggestedChapter(suggestedChapterId)}
                >
                  应用建议章节
                </Button>
              )}
            </div>
          ) : !effectiveChapterId ? (
            <p className="break-words text-muted">章节建议：暂无匹配章节</p>
          ) : null}
          {rec && rec.course_id && courseHref ? (
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="min-w-0 flex-1 break-words text-muted">
                推荐课程：<span className="font-medium text-text">{rec.course_title || "对应课程"}</span>
                {rec.lesson_id
                  ? <> · 课时：<span className="font-medium text-text">{rec.lesson_title || "对应课时"}</span></>
                  : " · 暂无匹配课时"}
              </span>
              <Link to={courseHref} className="shrink-0 font-medium text-accent underline underline-offset-2">
                {rec.lesson_id ? "查看课时" : "查看课程"}
              </Link>
            </div>
          ) : (
            <p className="break-words text-muted">课程建议：暂无匹配的课程或课时</p>
          )}
        </div>
      )}
    </div>
  );
}
