import { CheckCircle2, Circle, Clock3, FileText, RotateCcw, type LucideIcon } from "lucide-react";
import type { CourseStatus, LessonStatus } from "../api/types";
import { courseStatusMeta, lessonStatusMeta } from "../utils/courses";
import { Badge } from "./Badge";

const lessonIcons: Record<LessonStatus, LucideIcon> = {
  not_started: Circle,
  in_progress: Clock3,
  completed: CheckCircle2,
  needs_review: RotateCcw,
};

const courseIcons: Record<CourseStatus, LucideIcon> = {
  draft: FileText,
  active: Clock3,
  completed: CheckCircle2,
};

export function LessonStatusBadge({ status }: { status: LessonStatus }) {
  const meta = lessonStatusMeta[status];
  const Icon = lessonIcons[status];
  return (
    <Badge tone={meta.tone}>
      <Icon size={12} aria-hidden="true" />
      {meta.label}
    </Badge>
  );
}

export function CourseStatusBadge({ status }: { status: CourseStatus }) {
  const meta = courseStatusMeta[status];
  const Icon = courseIcons[status];
  return (
    <Badge tone={meta.tone}>
      <Icon size={12} aria-hidden="true" />
      {meta.label}
    </Badge>
  );
}
