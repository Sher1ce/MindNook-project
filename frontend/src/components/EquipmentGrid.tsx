import type { CSSProperties, ReactNode } from "react";
import clsx from "clsx";
import { Link } from "react-router-dom";
import { ArrowRight, BookOpen, GraduationCap, Plus } from "lucide-react";
import type { Course, KnowledgePoint, Subject } from "../api/types";
import { courseLessonCount, coursePercent } from "../utils/courses";
import { subjectStyle } from "../utils/colors";
import { ProgressBar } from "./ProgressBar";
import { useCartoonTheme } from "../hooks/useCartoonTheme";
import { BookStackIllustration, RocketIllustration, TrophyIllustration } from "./illustrations";

interface EquipmentGridProps {
  subjects: Subject[];
  courses: Course[];
  knowledgePoints: KnowledgePoint[];
}

function subjectMastery(points: KnowledgePoint[], subjectId: string): { count: number; avg: number } {
  const list = points.filter((point) => point.subject_id === subjectId);
  if (!list.length) return { count: 0, avg: 0 };
  return { count: list.length, avg: list.reduce((sum, point) => sum + point.mastery, 0) / list.length };
}

function EquipmentCard({
  to,
  icon,
  dot,
  title,
  subtitle,
  progressLabel,
  progress,
  cartoon = false,
  illustration,
}: {
  to: string;
  icon: ReactNode;
  dot?: CSSProperties;
  title: string;
  subtitle?: string | null;
  progressLabel: string;
  progress: number;
  cartoon?: boolean;
  illustration?: ReactNode;
}) {
  return (
    <Link
      to={to}
      aria-label={`进入：${title}`}
      className={clsx(
        "b-card b-card-hover flex min-w-0 flex-col gap-3 p-5 transition-[border-color] duration-150",
        cartoon && "relative overflow-hidden",
      )}
      style={cartoon ? { ...dot, background: "color-mix(in srgb, var(--subject-color, var(--accent)) 10%, white)" } : undefined}
    >
      {cartoon && illustration && (
        <span className="pointer-events-none absolute right-2 top-1" aria-hidden="true">{illustration}</span>
      )}
      <div className="flex items-center gap-2.5">
        {dot && <span className="subject-dot" style={dot} aria-hidden="true" />}
        <h3 className={clsx("min-w-0 flex-1 truncate text-base font-semibold text-text", cartoon && "pr-14")}>{title}</h3>
        {!cartoon && <span className="shrink-0 text-muted" aria-hidden="true">{icon}</span>}
      </div>
      {subtitle && <p className={clsx("line-clamp-2 min-h-10 text-[13px] leading-5 text-muted", cartoon && "pr-12")}>{subtitle}</p>}
      <div className="mt-auto pt-2">
        <div className="mb-1.5 flex items-baseline justify-between gap-2">
          <span className="text-[13px] text-muted">{progressLabel}</span>
          <span className="num text-[13px] font-medium text-text">{Math.round(progress)}%</span>
        </div>
        <ProgressBar value={progress} label={`${title} 的进度`} className={cartoon ? "cartoon-progress" : undefined} />
      </div>
      <span className="inline-flex items-center gap-1 text-[13px] font-medium text-accent">
        进入 <ArrowRight size={14} aria-hidden="true" />
      </span>
    </Link>
  );
}

/** 资料库首页的「学习装备」网格：学科 / 课程做成大卡片，一键进入。 */
export function EquipmentGrid({ subjects, courses, knowledgePoints }: EquipmentGridProps) {
  const cartoon = useCartoonTheme();
  const cards: ReactNode[] = [
    ...subjects.map((subject) => {
      const mastery = subjectMastery(knowledgePoints, subject.id);
      return (
        <EquipmentCard
          key={`subject:${subject.id}`}
          to={`/library?subject=${encodeURIComponent(subject.id)}`}
          icon={<BookOpen size={22} />}
          dot={subjectStyle(subject.id)}
          title={subject.name}
          subtitle={subject.description || `${subject.document_count} 份资料`}
          progressLabel={mastery.count ? `掌握 ${mastery.count} 个知识点` : `${subject.document_count} 份资料`}
          progress={mastery.avg}
          cartoon={cartoon}
          illustration={mastery.avg >= 70 ? <TrophyIllustration size={52} /> : <BookStackIllustration size={52} />}
        />
      );
    }),
    ...courses.map((course) => {
      const total = courseLessonCount(course);
      return (
        <EquipmentCard
          key={`course:${course.id}`}
          to={`/courses/${course.id}`}
          icon={<GraduationCap size={22} />}
          dot={subjectStyle(course.subject_id)}
          title={course.title}
          subtitle={course.goal ?? course.description ?? "学习路径"}
          progressLabel={`${total} 课时`}
          progress={coursePercent(course)}
          cartoon={cartoon}
          illustration={coursePercent(course) >= 100 ? <TrophyIllustration size={52} /> : <RocketIllustration size={52} />}
        />
      );
    }),
  ];

  return (
    <section aria-labelledby="equipment-title" className="mb-6">
      <div className="mb-4 flex flex-wrap items-baseline justify-between gap-2">
        <h2 id="equipment-title" className="text-lg font-semibold text-text">学习装备</h2>
        <span className="text-[13px] text-muted">选一门，一键开始</span>
      </div>
      {cards.length ? (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {cards}
        </div>
      ) : (
        <div className="b-card flex flex-col gap-4 p-6 text-center sm:flex-row sm:items-center sm:justify-between">
          <p className="text-sm text-muted">还没有学科或课程，先建一门再开始闯关吧。</p>
          <div className="flex flex-wrap justify-center gap-2">
            <Link to="/subjects" className="button-secondary inline-flex min-h-11 items-center gap-1.5 rounded-control px-4 py-2 text-sm"><Plus size={16} aria-hidden="true" />新建学科</Link>
            <Link to="/courses" className="button-primary inline-flex min-h-11 items-center gap-1.5 rounded-control px-4 py-2 text-sm">生成课程</Link>
          </div>
        </div>
      )}
    </section>
  );
}
