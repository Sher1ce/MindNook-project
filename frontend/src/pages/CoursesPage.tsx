import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Plus } from "lucide-react";
import { api } from "../api/client";
import type { Course } from "../api/types";
import { Button } from "../components/Button";
import { CourseCard } from "../components/CourseCard";
import { CourseWizardModal } from "../components/CourseWizardModal";
import { EmptyState } from "../components/EmptyState";
import { PageHeader } from "../components/PageHeader";
import { useToast } from "../components/Toast";
import { courseErrorMessage } from "../utils/courses";

export function CoursesPage() {
  const toast = useToast();
  const navigate = useNavigate();
  const [courses, setCourses] = useState<Course[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [wizard, setWizard] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      setCourses(await api.courses());
    } catch (cause) {
      toast(cause);
      setError(courseErrorMessage(cause, "课程服务暂时不可用，请稍后重试。"));
    } finally {
      setLoading(false);
    }
  }, [toast]);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <>
      <PageHeader
        title="课程"
        description="把资料串成一条学习路径，按课时推进并留下进度"
        actions={<Button onClick={() => setWizard(true)}><Plus size={16} aria-hidden="true" />生成课程</Button>}
      />

      {loading ? (
        <div role="status" aria-label="正在加载课程" className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          <span className="sr-only">正在加载课程</span>
          {[0, 1, 2].map((item) => (
            <div key={item} aria-hidden="true" className="rounded-panel border border-line bg-ground p-5">
              <div className="flex items-center justify-between gap-3">
                <div className="h-4 w-24 animate-pulse rounded bg-surface" />
                <div className="h-6 w-16 animate-pulse rounded-control bg-surface" />
              </div>
              <div className="mt-4 h-5 w-3/4 animate-pulse rounded bg-surface" />
              <div className="mt-2 h-4 w-full animate-pulse rounded bg-surface" />
              <div className="mt-6 h-1.5 w-full animate-pulse rounded-control bg-surface" />
              <div className="mt-3 flex items-center justify-between">
                <div className="h-4 w-16 animate-pulse rounded bg-surface" />
                <div className="h-4 w-24 animate-pulse rounded bg-surface" />
              </div>
            </div>
          ))}
        </div>
      ) : error ? (
        <EmptyState
          title="课程加载失败"
          description={error}
          action={<Button variant="secondary" onClick={() => void load()}>重试</Button>}
        />
      ) : !courses.length ? (
        <EmptyState
          title="还没有课程"
          description="选几份资料，生成一条按课时推进的学习路径。"
          action={<Button onClick={() => setWizard(true)}>生成第一门课程</Button>}
        />
      ) : (
        <div className="stagger-list grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {courses.map((course) => <CourseCard key={course.id} course={course} />)}
        </div>
      )}

      {wizard && (
        <CourseWizardModal
          onClose={() => setWizard(false)}
          onCreated={(course) => {
            setWizard(false);
            toast("课程已生成", "success");
            navigate(`/courses/${course.id}`);
          }}
        />
      )}
    </>
  );
}
