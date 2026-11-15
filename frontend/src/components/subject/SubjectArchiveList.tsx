// Domain: 资 - 学科档案的分组列表：大类可折叠 → 学科为行 → 课程收在学科行下。
import clsx from "clsx";
import type { ReactNode } from "react";
import { ChevronRight } from "lucide-react";
import { Link } from "react-router-dom";
import type { Course, Subject } from "../../api/types";
import { ActionMenu } from "../ActionMenu";
import { CourseStatusBadge } from "../CourseStatusBadge";
import { coursePercent } from "../../utils/courses";
import { subjectStyle } from "../../utils/colors";
import type { SubjectGroup, SubjectMetrics } from "./useSubjectsOverview";

export type SubjectActions = {
  busy: boolean;
  onEdit: (subject: Subject) => void;
  onHistory: (subject: Subject) => void;
  onArchive: (subject: Subject) => void;
  onDelete: (subject: Subject) => void;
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
};

/** 表头与数据行共用一套列宽，保证「表头常驻」时列始终对齐。 */
const ROW_GRID = "grid grid-cols-[minmax(0,1fr)_48px] items-center gap-x-3 xl:grid-cols-[minmax(0,1fr)_104px_84px_96px_76px_100px_56px_44px] xl:gap-x-2";

const COLUMNS = [
  { label: "学科", hint: "名称与一句话描述" },
  { label: "资料 / 片段", hint: "资料数与切片片段数", align: "text-right" },
  { label: "知识点", hint: "该学科已提炼的知识点数", align: "text-right" },
  { label: "掌握度", hint: "能独立做及以上占全部知识点的比例", align: "text-right" },
  { label: "到期复习", hint: "今天到期的复习数", align: "text-right" },
  { label: "最近活动", hint: "最近一次作答证据的时间", align: "text-right" },
  { label: "", hint: "进入学科" },
];

function fullStamp(value: string | null): string | undefined {
  if (!value) return undefined;
  const date = new Date(/Z$|[+-]\d{2}:\d{2}$/.test(value) ? value : `${value}Z`);
  return Number.isNaN(date.getTime()) ? undefined : date.toLocaleString("zh-CN");
}

/** 最近活动只给「今天 / 昨天 / N 天前」，更久远的给日期，避免长串时间挤占行宽。 */
export function relativeDay(value: string | null): string {
  if (!value) return "—";
  const date = new Date(/Z$|[+-]\d{2}:\d{2}$/.test(value) ? value : `${value}Z`);
  if (Number.isNaN(date.getTime())) return "—";
  const days = Math.floor((Date.now() - date.getTime()) / 86_400_000);
  if (days <= 0) return "今天";
  if (days === 1) return "昨天";
  if (days < 30) return `${days} 天前`;
  return date.toLocaleDateString("zh-CN", { year: "numeric", month: "2-digit", day: "2-digit" });
}

function Metric({ name, label, children, title }: { name: string; label: string; children: ReactNode; title?: string }) {
  return (
    <span data-metric={name} className="min-w-0 xl:text-right" title={title}>
      <span className="mr-1 text-muted xl:sr-only">{label}</span>
      {children}
    </span>
  );
}

function dash(value: number | null): string {
  return value === null ? "—" : String(value);
}

function SubjectRow({ subject, metrics, courses, expanded, onToggleCourses, actions }: {
  subject: Subject;
  metrics: SubjectMetrics | undefined;
  courses: Course[];
  expanded: boolean;
  onToggleCourses: () => void;
  actions: SubjectActions;
}) {
  const stats = metrics ?? { documents: subject.document_count, chunks: subject.chunk_count, knowledge: null, mastered: null, mastery: null, due: null, activity: null };
  const due = stats.due ?? 0;
  return (
    <li data-subject={subject.id} style={subjectStyle(subject.id)} className="border-t border-line first:border-t-0">
      <div className={clsx(ROW_GRID, "min-h-[60px] px-3 py-1.5 md:px-4")}>
        <div className="flex min-w-0 items-stretch gap-2.5">
          {/* §8：学科是主角 —— 4px 学科色条 + 17/700 名称 + 行内迷你进度条 */}
          <span aria-hidden="true" className="w-1 shrink-0 rounded-full bg-[var(--subject-color)]" />
          <div className="min-w-0 py-0.5">
            <Link to={`/subjects/${encodeURIComponent(subject.id)}`}
              className="flex min-w-0 items-center gap-2 text-[17px] font-bold leading-6 text-text hover:underline">
              <span aria-hidden="true" className="subject-dot" />
              <span className="min-w-0 break-words">{subject.name}</span>
            </Link>
            <p className="truncate text-[13px] leading-[18px] text-muted" title={subject.description || "暂无描述"}>
              {subject.description || "—"}
            </p>
          </div>
        </div>
        <div className="num col-span-2 row-start-2 flex flex-wrap items-center gap-x-3 text-[13px] text-muted xl:contents">
          <Metric name="documents" label="资料">{stats.documents}<span className="text-muted"> / {stats.chunks}</span></Metric>
          <Metric name="knowledge" label="知识点">{dash(stats.knowledge)}</Metric>
          <Metric name="mastery" label="掌握" title={stats.mastery === null ? "还没有知识点" : `已掌握 ${stats.mastered} / 共 ${stats.knowledge} 个知识点`}>
            {stats.mastery === null ? "—" : (
              <>
                {/* §8：进度条为主，旁边给一档小字百分比（0% 时条形为零宽，光靠条看不出进度） */}
                <span className="hidden items-center gap-1.5 sm:inline-flex">
                  <span
                    role="progressbar"
                    aria-label={`掌握度 ${stats.mastery}%`}
                    aria-valuemin={0}
                    aria-valuemax={100}
                    aria-valuenow={stats.mastery}
                    className="inline-block h-1.5 w-12 overflow-hidden rounded-control bg-active align-middle"
                  >
                    <span
                      className={clsx("block h-full rounded-control", stats.mastery >= 50 ? "bg-positive" : "bg-accent")}
                      style={{ width: `${Math.max(0, Math.min(100, stats.mastery))}%` }}
                    />
                  </span>
                  <span className="num text-[13px] text-muted">{stats.mastery}%</span>
                </span>
                <span className="num text-[13px] text-muted sm:hidden">{stats.mastery}%</span>
              </>
            )}
          </Metric>
          <Metric name="due" label="到期" title={stats.due === null ? "复习数据暂不可用" : `今天到期 ${due} 个复习点`}>
            <span className={clsx(due > 0 ? "font-medium text-warning" : "text-muted")}>{stats.due === null ? "—" : due}</span>
          </Metric>
          <Metric name="activity" label="最近" title={fullStamp(stats.activity)}>
            {relativeDay(stats.activity)}
          </Metric>
        </div>
        <Link to={`/subjects/${encodeURIComponent(subject.id)}`}
          className="hidden min-h-9 items-center justify-self-end text-[13px] text-accent hover:underline xl:inline-flex">
          进入
        </Link>
        <div className="col-start-2 row-start-1 justify-self-end xl:col-auto xl:row-auto">
          <ActionMenu label={`${subject.name}的操作`}>
            <button disabled={actions.busy} onClick={() => actions.onEdit(subject)}>重命名 / 编辑</button>
            <button disabled={actions.busy || subject.document_count === 0}
              title={subject.document_count === 0 ? "先上传资料" : undefined}
              onClick={() => actions.onArchive(subject)}>生成学科归档</button>
            <button disabled={actions.busy} onClick={() => actions.onHistory(subject)}>归档历史</button>
            <button disabled={actions.busy} className="text-negative" onClick={() => actions.onDelete(subject)}>删除</button>
          </ActionMenu>
        </div>
      </div>
      {courses.length > 0 && (
        <div className="pb-1 pl-2 xl:pl-6">
          <button type="button" data-course-toggle={subject.id} aria-expanded={expanded} onClick={onToggleCourses}
            className="flex min-h-12 w-full items-center gap-2 pl-6 pr-4 text-left text-[14px] font-semibold text-text hover:bg-surface">
            <ChevronRight size={14} aria-hidden="true" className={clsx("shrink-0 transition-transform duration-150", expanded && "rotate-90")} />
            {courses.length} 门课程
          </button>
          {expanded && (
            <ul aria-label={`${subject.name}的课程`} className="pb-1">
              {courses.map((course) => (
                <li key={course.id}>
                  <Link to={`/courses/${encodeURIComponent(course.id)}`}
                    className="flex min-h-12 flex-wrap items-center gap-x-3 gap-y-1 pl-9 pr-4 text-[14px] font-semibold hover:bg-surface">
                    <span className="min-w-0 flex-1 break-words">{course.title}</span>
                    <CourseStatusBadge status={course.status} />
                    <span className="num w-10 shrink-0 text-right text-muted">{Math.round(coursePercent(course))}%</span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </li>
  );
}

export function SubjectArchiveList({ groups, metrics, courses, collapsedGroups, onToggleGroup, expandedCourses, onToggleCourses, actions }: Props) {
  return (
    <section aria-label="学科分组列表" className="min-w-0 rounded-panel border border-line bg-ground">
      <div aria-hidden="true" data-list-header className={clsx(
        ROW_GRID,
        "sticky top-0 z-10 hidden rounded-t-panel border-b border-line bg-ground px-4 py-2 text-[13px] text-muted xl:grid",
      )}>
        {COLUMNS.map((column) => <span key={column.label} className={column.align} title={column.hint}>{column.label}</span>)}
        <span />
      </div>
      <ul className="divide-y divide-line">
        {groups.map((group) => {
          const collapsed = collapsedGroups.includes(group.id);
          const panelId = `subject-group-${group.id}`;
          return (
            <li key={group.id} data-group={group.id}>
              <h2 className="m-0">
                <button type="button" data-group-toggle={group.id} aria-expanded={!collapsed} aria-controls={panelId}
                  onClick={() => onToggleGroup(group.id)}
                  className="sticky top-0 z-[5] flex min-h-10 w-full items-center gap-2 bg-canvas px-3 text-left text-text md:px-4 xl:top-9">
                  <ChevronRight size={14} aria-hidden="true"
                    className={clsx("shrink-0 text-muted transition-transform duration-150", !collapsed && "rotate-90")} />
                  <span className="min-w-0 flex-1 truncate text-[13px] font-semibold tracking-[0.02em]">{group.name}</span>
                  <span className="num shrink-0 text-[13px] text-muted">{group.subjects.length} 个学科</span>
                </button>
              </h2>
              <ul id={panelId} hidden={collapsed}>
                {group.subjects.map((subject) => (
                  <SubjectRow key={subject.id} subject={subject} metrics={metrics[subject.id]}
                    courses={courses[subject.id] ?? []} expanded={expandedCourses.includes(subject.id)}
                    onToggleCourses={() => onToggleCourses(subject.id)} actions={actions} />
                ))}
              </ul>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
