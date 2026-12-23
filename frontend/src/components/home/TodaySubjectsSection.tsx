import { useState } from "react";
import { Link } from "react-router-dom";
import { LayoutGroup, motion } from "motion/react";
import { ArrowRight, ChevronDown, Plus, Upload } from "lucide-react";
import type { EnglishStage, HomeCourseCard, HomeSubjectItem } from "../../api/types";
import { ENGLISH_STAGE_OPTIONS, englishStageLabel } from "../onboarding/onboardingOptions";

interface TodaySubjectsSectionProps {
  subjects: HomeSubjectItem[];
  courses: HomeCourseCard[];
  activeSubjectId: string | null;
  switchingSubject: boolean;
  onSelectSubject: (subjectId: string | null) => void;
  onCreateSubject: () => void;
}

const COURSE_TOP_BAR: Record<HomeCourseCard["tone"], string> = {
  accent: "bg-accent",
  jade: "bg-jade",
  amber: "bg-amber",
};

const COURSE_PROGRESS_BAR: Record<HomeCourseCard["tone"], string> = {
  accent: "bg-accent",
  jade: "bg-jade",
  amber: "bg-amber",
};

export function TodaySubjectsSection({
  subjects,
  courses,
  activeSubjectId,
  switchingSubject,
  onSelectSubject,
  onCreateSubject,
}: TodaySubjectsSectionProps) {
  const [englishStage, setEnglishStage] = useState<EnglishStage>("cet4");
  const visibleCourses = (
    activeSubjectId
      ? courses.filter((course) => !course.subject_id || course.subject_id === activeSubjectId)
      : courses
  ).slice(0, 3);

  const selectedSubject = subjects.find((item) => item.id === activeSubjectId) ?? null;
  const isEnglishSelected = Boolean(
    selectedSubject && (selectedSubject.name.includes("英语") || selectedSubject.english_stage),
  );
  const currentEnglishStage = selectedSubject?.english_stage ?? englishStage;

  return (
    <section aria-label="今天想学什么">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="font-sans text-[15px] font-semibold text-text">今天想学什么？</h2>
          {isEnglishSelected && (
            <div className="relative inline-flex items-center">
              <select
                aria-label="选择当前英语阶段"
                value={currentEnglishStage}
                onChange={(event) => setEnglishStage(event.target.value as EnglishStage)}
                className="h-7 appearance-none rounded-full border border-amber/35 bg-amber-soft pl-2.5 pr-6 py-0 text-[12px] font-medium text-amber"
              >
                {ENGLISH_STAGE_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
              <ChevronDown
                size={12}
                aria-hidden="true"
                className="pointer-events-none absolute right-2 top-1/2 -translate-y-1/2 text-amber"
              />
            </div>
          )}
        </div>

        <div className="flex items-center gap-1.5">
          {selectedSubject && (
            <Link
              to={`/courses/${encodeURIComponent(selectedSubject.id)}`}
              className="mn-press inline-flex h-7 items-center gap-1 rounded-control border border-accent/35 bg-accent-soft px-2.5 text-[12px] font-medium text-accent transition-colors hover:border-accent/60"
            >
              <span>进入{selectedSubject.name}工作区</span>
              <ArrowRight size={12} aria-hidden="true" />
            </Link>
          )}
          <button
            type="button"
            onClick={onCreateSubject}
            className="mn-press inline-flex h-7 items-center gap-1 rounded-control border border-line bg-ground px-2.5 text-[12px] text-muted transition-colors hover:border-control hover:text-text"
          >
            <Plus size={12} aria-hidden="true" />
            <span>添加学科</span>
          </button>
          <Link
            to="/library"
            className="mn-press inline-flex h-7 items-center gap-1 rounded-control border border-line bg-ground px-2.5 text-[12px] text-muted transition-colors hover:border-control hover:text-text"
          >
            <Upload size={12} aria-hidden="true" />
            <span>上传课件</span>
          </Link>
        </div>
      </div>

      {/* 学科胶囊条：layoutId 平滑滑动 */}
      <LayoutGroup id="home-subject-pills">
        <div
          role="tablist"
          aria-label="切换今日聚焦学科"
          className="mt-3 flex flex-wrap items-center gap-1.5"
        >
          <button
            type="button"
            role="tab"
            aria-selected={activeSubjectId === null}
            disabled={switchingSubject}
            onClick={() => onSelectSubject(null)}
            className={`relative isolate h-8 rounded-full px-3 text-[12px] font-medium transition-colors ${
              activeSubjectId === null ? "text-accent" : "text-muted hover:text-text"
            }`}
          >
            {activeSubjectId === null && (
              <motion.span
                layoutId="home-subject-pill-bg"
                transition={{ duration: 0.18, ease: [0.22, 1, 0.36, 1] }}
                className="pointer-events-none absolute inset-0 -z-10 rounded-full border border-accent/30 bg-accent-soft"
              />
            )}
            全部学科
          </button>

          {subjects.map((subject) => {
            const active = activeSubjectId === subject.id;
            const isEnglish = subject.name.includes("英语") || Boolean(subject.english_stage);
            const stageTag = isEnglish
              ? (subject.track_label ?? englishStageLabel(subject.english_stage ?? englishStage))
              : subject.track_label;
            return (
              <button
                key={subject.id}
                type="button"
                role="tab"
                aria-selected={active}
                disabled={switchingSubject}
                onClick={() => onSelectSubject(subject.id)}
                className={`relative isolate inline-flex h-8 items-center gap-1.5 rounded-full px-3 text-[12px] font-medium transition-colors ${
                  active ? "text-accent" : "text-muted hover:text-text"
                }`}
              >
                {active && (
                  <motion.span
                    layoutId="home-subject-pill-bg"
                    transition={{ duration: 0.18, ease: [0.22, 1, 0.36, 1] }}
                    className="pointer-events-none absolute inset-0 -z-10 rounded-full border border-accent/30 bg-accent-soft"
                  />
                )}
                <span>{subject.name}</span>
                {stageTag && (
                  <span className="rounded-full bg-amber-soft px-1.5 py-0.2 text-[10px] font-medium text-amber">
                    {stageTag}
                  </span>
                )}
              </button>
            );
          })}
        </div>
      </LayoutGroup>

      {/* 3 列均匀课程续学卡 */}
      {visibleCourses.length > 0 ? (
        <div className="mn-stagger mt-3.5 grid grid-cols-1 gap-3.5 md:grid-cols-3">
          {visibleCourses.map((course) => (
            <Link
              key={course.id}
              to={course.href}
              className="mn-card-lift mn-press group relative flex flex-col justify-between overflow-hidden rounded-panel border border-line bg-ground p-4 pt-4.5"
            >
              <span
                aria-hidden="true"
                className={`absolute inset-x-0 top-0 h-[2.5px] ${COURSE_TOP_BAR[course.tone]}`}
              />
              <div>
                <div className="flex items-center justify-between gap-2 text-[11px] text-muted">
                  <span className="truncate">{course.subject_name || "课程"}</span>
                  <span className="num shrink-0 font-medium text-text">
                    {course.progress_percent}%
                  </span>
                </div>
                <h3 className="mt-1.5 line-clamp-2 font-sans text-[14px] font-semibold leading-snug text-text group-hover:text-accent">
                  {course.title}
                </h3>
                {course.next_lesson_title && (
                  <p className="mt-1 line-clamp-1 text-[12px] text-muted">
                    下一节：{course.next_lesson_title}
                  </p>
                )}
              </div>

              <div className="mt-3.5">
                <div className="h-1.5 overflow-hidden rounded-full bg-surface">
                  <div
                    className={`h-full rounded-full transition-[width] duration-300 ${COURSE_PROGRESS_BAR[course.tone]}`}
                    style={{ width: `${course.progress_percent}%` }}
                  />
                </div>
                <div className="mt-2 flex items-center justify-between text-[11px] text-muted">
                  <span className="num">
                    已完成 {course.completed_lessons} / {course.total_lessons} 节
                  </span>
                  <span className="inline-flex items-center gap-0.5 font-medium text-accent">
                    继续 <ArrowRight size={11} aria-hidden="true" />
                  </span>
                </div>
              </div>
            </Link>
          ))}
        </div>
      ) : (
        <div className="mt-3.5 flex flex-wrap items-center justify-between gap-3 rounded-panel border border-dashed border-control bg-right-pane px-4 py-4">
          <div className="text-[13px] text-muted">
            {activeSubjectId ? "该学科还没有生成的课程，可以去课程页或上传课件自动生成。" : "还没有进行中的课程，从一份资料或课程向导开始吧。"}
          </div>
          <Link
            to={activeSubjectId ? `/courses/${encodeURIComponent(activeSubjectId)}` : "/courses"}
            className="button-secondary inline-flex h-8 items-center gap-1 rounded-control px-3 text-[12px] font-medium"
          >
            {activeSubjectId ? "进入学科工作区" : "前往我的课程"} <ArrowRight size={12} aria-hidden="true" />
          </Link>
        </div>
      )}
    </section>
  );
}
