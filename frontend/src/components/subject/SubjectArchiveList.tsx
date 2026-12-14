// Domain: 资 - 学科档案按大类展示学科卡片及关联课程。
import clsx from "clsx";
import { ArrowRight, ChevronRight } from "lucide-react";
import { Link, useNavigate } from "react-router-dom";
import type { Course, Subject } from "../../api/types";
import { coursePercent } from "../../utils/courses";
import { subjectStyle } from "../../utils/colors";
import { ActionMenu } from "../ActionMenu";
import { CourseStatusBadge } from "../CourseStatusBadge";
import type { SubjectGroup, SubjectMetrics } from "./useSubjectsOverview";

export type SubjectActions = {
  busy: boolean;
  onEdit: (subject: Subject) => void;
  onHistory: (subject: Subject) => void;
  onArchive: (subject: Subject) => void;
  onDelete: (subject: Subject) => void;
};

export type SubjectSelection = {
  active: boolean;
  selectedIds: Set<string>;
  onToggle: (id: string) => void;
};

type Props = {
  groups: SubjectGroup[];
  metrics: Record<string, SubjectMetrics>;
  courses: Record<string, Course[]>;
  collapsedGroups: string[];
  onToggleGroup: (id: string) => void;
  expandedCourses: string[];
  onToggleCourses: (id: string) => void;
  actions: SubjectActions;
  selection?: SubjectSelection;
};

const COURSE_PREVIEW_COUNT = 2;

function parseActivity(value: string | null | undefined): Date | null {
  if (!value) return null;
  const date = new Date(/Z$|[+-]\d{2}:\d{2}$/.test(value) ? value : `${value}Z`);
  return Number.isNaN(date.getTime()) ? null : date;
}

function relativeDay(date: Date): string {
  const days = Math.floor((Date.now() - date.getTime()) / 86_400_000);
  if (days <= 0) return "今天";
  if (days === 1) return "昨天";
  if (days < 30) return `${days} 天前`;
  return date.toLocaleDateString("zh-CN", { year: "numeric", month: "2-digit", day: "2-digit" });
}

function SubjectCourses({ subject, courses, expanded, onToggle }: {
  subject: Subject;
  courses: Course[];
  expanded: boolean;
  onToggle: () => void;
}) {
  const listId = `subject-courses-${subject.id}`;
  const extra = courses.length - COURSE_PREVIEW_COUNT;
  const visibleCourses = expanded ? courses : courses.slice(0, COURSE_PREVIEW_COUNT);

  return (
    <div className="mt-auto border-t border-line pt-1">
      <ul id={listId} aria-label={`${subject.name}的课程`}>
        {visibleCourses.map((course) => (
          <li key={course.id}>
            <Link
              to={`/courses/${encodeURIComponent(course.id)}`}
              className="flex min-h-11 items-center gap-2 rounded-control px-2 py-1 text-[13px] hover:bg-surface"
            >
              <span className="min-w-0 flex-1 truncate font-medium" title={course.title}>{course.title}</span>
              <CourseStatusBadge status={course.status} />
              <span className="num shrink-0 text-muted">{Math.round(coursePercent(course))}%</span>
            </Link>
          </li>
        ))}
      </ul>
      {extra > 0 && (
        <button
          type="button"
          data-course-toggle={subject.id}
          aria-expanded={expanded}
          aria-controls={listId}
          onClick={onToggle}
          className="inline-flex min-h-11 items-center gap-1 rounded-control px-2 text-[13px] font-medium text-muted hover:bg-surface hover:text-text"
        >
          <ChevronRight size={14} aria-hidden="true" className={clsx("shrink-0", expanded && "rotate-90")} />
          {expanded ? "收起更多课程" : `另有 ${extra} 门课程`}
        </button>
      )}
    </div>
  );
}

function SubjectCard({ subject, metrics, courses, expanded, onToggleCourses, actions, selection }: {
  subject: Subject;
  metrics: SubjectMetrics | undefined;
  courses: Course[];
  expanded: boolean;
  onToggleCourses: () => void;
  actions: SubjectActions;
  selection?: SubjectSelection;
}) {
  const navigate = useNavigate();
  const href = `/subjects/${encodeURIComponent(subject.id)}`;
  const description = subject.description?.trim();
  const knowledge = metrics?.knowledge;
  const mastery = metrics?.mastery;
  const due = metrics?.due ?? 0;
  const activity = parseActivity(metrics?.activity);
  const selecting = Boolean(selection?.active);
  const selected = Boolean(selecting && selection?.selectedIds.has(subject.id));

  return (
    <li
      data-subject={subject.id}
      style={subjectStyle(subject.id)}
      onClick={(event) => {
        if (selecting) {
          if (event.target instanceof Element && event.target.closest("input[type='checkbox']")) return;
          selection?.onToggle(subject.id);
          return;
        }
        if (event.target instanceof Element && event.target.closest("a, button, [role='menu'], [role='menuitem']")) return;
        navigate(href);
      }}
      className={clsx(
        "flex min-w-0 cursor-pointer flex-col rounded-panel border bg-ground p-4 transition-[border-color,box-shadow,transform] duration-150",
        selected
          ? "border-accent bg-surface/60 shadow-sm"
          : "border-line hover:border-accent/50 hover:shadow-sm",
      )}
    >
      <div className="flex items-start justify-between gap-2">
        <h3 className="m-0 min-w-0 font-sans text-[15px] font-semibold leading-6 tracking-normal">
          {selecting ? (
            <span className="flex min-h-9 items-start gap-2 py-1.5 text-text">
              <span aria-hidden="true" className="subject-dot mt-2" />
              <span className="line-clamp-2 min-w-0 [overflow-wrap:anywhere]" title={subject.name}>{subject.name}</span>
            </span>
          ) : (
            <Link to={href} className="flex min-h-9 items-start gap-2 py-1.5 text-text underline-offset-4 hover:underline">
              <span aria-hidden="true" className="subject-dot mt-2" />
              <span className="line-clamp-2 min-w-0 [overflow-wrap:anywhere]" title={subject.name}>{subject.name}</span>
            </Link>
          )}
        </h3>
        <div className="shrink-0 pt-1.5">
          {selecting ? (
            <input
              type="checkbox"
              checked={selected}
              disabled={actions.busy}
              aria-label={`选择学科「${subject.name}」`}
              onChange={() => selection?.onToggle(subject.id)}
              className="h-4 w-4 cursor-pointer accent-[var(--accent)]"
            />
          ) : (
            <ActionMenu label={`${subject.name}的操作`}>
              <button disabled={actions.busy} onClick={() => actions.onEdit(subject)}>重命名 / 编辑</button>
              <button disabled={actions.busy || subject.document_count === 0}
                title={subject.document_count === 0 ? "先上传资料" : undefined}
                onClick={() => actions.onArchive(subject)}>生成学科归档</button>
              <button disabled={actions.busy} onClick={() => actions.onHistory(subject)}>归档历史</button>
              <button disabled={actions.busy} className="text-negative" onClick={() => actions.onDelete(subject)}>删除</button>
            </ActionMenu>
          )}
        </div>
      </div>
      {description && (
        <p className="m-0 line-clamp-2 text-[13px] leading-5 text-muted [overflow-wrap:anywhere]" title={description}>{description}</p>
      )}
      <div className="num mt-3 flex flex-wrap gap-x-3 gap-y-1 text-[13px] text-muted">
        <span data-metric="documents">
          <span className="font-semibold text-text">{metrics?.documents ?? subject.document_count}</span> 份资料
        </span>
        {knowledge != null && (
          <span data-metric="knowledge"><span className="font-semibold text-text">{knowledge}</span> 个知识点</span>
        )}
      </div>
      {mastery != null && (
        <div data-metric="mastery" className="mt-2 flex items-center gap-2 text-[13px] text-muted"
          title={`已掌握 ${metrics?.mastered} / 共 ${knowledge} 个知识点`}>
          <span className="shrink-0">掌握度</span>
          <span
            role="progressbar"
            aria-label={`掌握度 ${mastery}%`}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={mastery}
            className="h-1.5 min-w-0 flex-1 overflow-hidden rounded-control bg-active"
          >
            <span className="block h-full rounded-control bg-accent" style={{ width: `${Math.max(0, Math.min(100, mastery))}%` }} />
          </span>
          <span className="num shrink-0">{mastery}%</span>
        </div>
      )}
      {(due > 0 || activity) && (
        <div className="num mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-[13px]">
          {due > 0 && (
            <span data-metric="due" className="font-medium text-warning" title={`今天到期 ${due} 个复习点`}>
              {due} 项复习到期
            </span>
          )}
          {activity && (
            <time data-metric="activity" className="text-muted" dateTime={activity.toISOString()} title={activity.toLocaleString("zh-CN")}>
              最近活动 · {relativeDay(activity)}
            </time>
          )}
        </div>
      )}
      <Link to={href} aria-label={`进入学科：${subject.name}`}
        className="mt-1 inline-flex min-h-11 items-center gap-1.5 self-start text-[13px] font-semibold text-accent underline-offset-4 hover:underline">
        进入学科
        <ArrowRight size={15} aria-hidden="true" />
      </Link>
      {courses.length > 0 && (
        <SubjectCourses subject={subject} courses={courses} expanded={expanded} onToggle={onToggleCourses} />
      )}
    </li>
  );
}

export function SubjectArchiveList({ groups, metrics, courses, collapsedGroups, onToggleGroup, expandedCourses, onToggleCourses, actions, selection }: Props) {
  return (
    <section aria-label="学科分组列表" className="min-w-0">
      <ul className="space-y-5">
        {groups.map((group) => {
          const collapsed = collapsedGroups.includes(group.id);
          const panelId = `subject-group-${group.id}`;
          return (
            <li key={group.id} data-group={group.id}>
              <h2 className="sticky top-0 z-[5] m-0 bg-canvas">
                <button type="button" data-group-toggle={group.id} aria-expanded={!collapsed} aria-controls={panelId}
                  onClick={() => onToggleGroup(group.id)}
                  className="flex min-h-11 w-full items-center gap-2 rounded-control px-2 text-left text-text hover:bg-surface">
                  <ChevronRight size={14} aria-hidden="true"
                    className={clsx("shrink-0 text-muted", !collapsed && "rotate-90")} />
                  <span className="min-w-0 flex-1 truncate text-[13px] font-semibold tracking-[0.02em]">{group.name}</span>
                  <span className="num shrink-0 text-[13px] text-muted">{group.subjects.length} 个学科</span>
                </button>
              </h2>
              <ul id={panelId} hidden={collapsed} className={collapsed ? "hidden" : "mt-2 grid gap-3 sm:grid-cols-2 xl:grid-cols-3"}>
                {group.subjects.map((subject) => (
                  <SubjectCard key={subject.id} subject={subject} metrics={metrics[subject.id]}
                    courses={courses[subject.id] ?? []} expanded={expandedCourses.includes(subject.id)}
                    onToggleCourses={() => onToggleCourses(subject.id)} actions={actions} selection={selection} />
                ))}
              </ul>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
