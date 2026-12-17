import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { api } from "../api/client";
import { Skeleton } from "../components/Skeleton";
import { CourseDetailPage } from "./CourseDetailPage";
import { SubjectWorkspacePage } from "./SubjectWorkspacePage";

type ResolvedKind = "loading" | "subject" | "course";

/**
 * 统一解析 /courses/:courseId：
 * - 若参数匹配在学学科 ID，则进入双轨学科工作区（SubjectWorkspacePage）
 * - 否则保持原有课程详情页（CourseDetailPage）与课时学习链路
 */
export function CourseOrSubjectRoute() {
  const { courseId = "" } = useParams<{ courseId: string }>();
  const [kind, setKind] = useState<ResolvedKind>("loading");

  useEffect(() => {
    let alive = true;
    setKind("loading");
    void api
      .listSubjects()
      .then((subjects) => {
        if (!alive) return;
        const isSubject = subjects.some((s) => s.id === courseId);
        setKind(isSubject ? "subject" : "course");
      })
      .catch(() => {
        if (alive) setKind("course");
      });
    return () => {
      alive = false;
    };
  }, [courseId]);

  if (kind === "loading") {
    return (
      <div className="space-y-4">
        <Skeleton className="h-8 w-52" />
        <Skeleton rows={4} rowClassName="h-24" />
      </div>
    );
  }

  if (kind === "subject") {
    return <SubjectWorkspacePage subjectId={courseId} />;
  }

  return <CourseDetailPage />;
}
