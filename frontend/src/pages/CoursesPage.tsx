import { useCallback, useEffect, useMemo, useState } from "react";
import { acceptCourse, CourseRequestGate } from "../utils/courseRequests";
import { clearCourseGeneration, pendingCourseGeneration } from "../utils/courseGeneration";
import { useNavigate } from "react-router-dom";
import { CircleAlert, Plus } from "lucide-react";
import { api } from "../api/client";
import type { Course } from "../api/types";
import { Button } from "../components/Button";
import { ConfirmActionDialog } from "../components/ConfirmActionDialog";
import { CourseCard } from "../components/CourseCard";
import { CourseBootstrapModal } from "../components/CourseBootstrapModal";
import { CourseWizardModal } from "../components/CourseWizardModal";
import { currentGeneration, useCourseGeneration } from "../components/course/useCourseGeneration";
import { EmptyState } from "../components/EmptyState";
import { PageHeader } from "../components/PageHeader";
import { DomainSubNav, MATERIALS_NAV } from "../components/DomainSubNav";
import { DualTrackSubjectGrid } from "../components/courses/DualTrackSubjectGrid";
import { useToast } from "../components/Toast";
import { courseErrorMessage } from "../utils/courses";

import { CourseSpecConfirmCard } from "../components/chat/CourseSpecConfirmCard";
import { useSearchParams } from "react-router-dom";

export function CoursesPage() {
  const [query] = useSearchParams();
  const draftId = query.get("draft");
  const toast = useToast();
  const navigate = useNavigate();
  const [courses, setCourses] = useState<Course[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [wizard, setWizard] = useState(false);
  const [bootstrapOpen, setBootstrapOpen] = useState(false);
  const [pending, setPending] = useState(pendingCourseGeneration);
  const [cursor, setCursor] = useState<string | null>(null);
  const [total, setTotal] = useState(0);
  const [courseToDelete, setCourseToDelete] = useState<Course | null>(null);
  const requests = useMemo(() => new CourseRequestGate(), []);
  const { results: generation } = useCourseGeneration(courses);

  const load = useCallback(async (after?: string) => {
    const request = requests.begin();
    setLoading(true);
    setError("");
    try {
      const page = await api.coursePage(after, request.signal);
      if (!request.current()) return;
      setCourses(old => {
        const previous = new Map(old.map(course => [course.id, course]));
        const incoming = page.items.map(course => acceptCourse(previous.get(course.id) ?? null, course, course.id)!);
        return after ? [...old, ...incoming.filter(course => !previous.has(course.id))] : incoming;
      });
      setCursor(page.next_cursor);
      setTotal(page.total);
      const saved = pendingCourseGeneration();
      if (saved?.input.request_id) {
        try {
          const recovered = await api.courseGeneration(saved.input.request_id, request.signal);
          if (!request.current()) return;
          clearCourseGeneration(saved.input.request_id);
          setCourses(old => old.some(item => item.id === recovered.id) ? old : [recovered, ...old]);
        } catch { /* Missing results stay recoverable with the original request. */ }
      }
      if (request.current()) setPending(pendingCourseGeneration());
    } catch (cause) {
      if (!request.current()) return;
      toast(cause);
      setError(courseErrorMessage(cause, "课程服务暂时不可用，请稍后重试。"));
    } finally {
      if (request.current()) setLoading(false);
    }
  }, [toast, requests]);

  useEffect(() => {
    void load();
    const visible = () => { if (document.visibilityState === "visible") void load(); };
    window.addEventListener("focus", visible);
    document.addEventListener("visibilitychange", visible);
    const timer = window.setInterval(() => { if (pendingCourseGeneration()) visible(); }, 10000);
    return () => {
      requests.cancel(); clearInterval(timer);
      window.removeEventListener("focus", visible);
      document.removeEventListener("visibilitychange", visible);
    };
  }, [load, requests]);

  async function deleteCourse(course: Course) {
    await api.deleteCourse(course.id);
    requests.cancel();
    setCourses(current => current.filter(item => item.id !== course.id));
    setTotal(current => Math.max(0, current - 1));
    setLoading(false);
    toast("课程已删除", "success");
    if (cursor === course.id) void load();
  }

  const headerDescription = !loading && !error && total > 0
    ? `共 ${total} 门课程`
    : "选择一门课程继续推进，或按资料生成新路径";

  return (
    <>
      <DomainSubNav label="资料与课程导航" items={MATERIALS_NAV} />
      <PageHeader
        title="我的课程"
        description={headerDescription}
        primaryAction={<Button onClick={() => setWizard(true)}><Plus size={16} aria-hidden="true" />上传资料或生成课程</Button>}
      />

      {draftId && <CourseSpecConfirmCard key={draftId} draftId={draftId} />}
      <DualTrackSubjectGrid />

      {pending && <div role="status" className="mb-5 flex flex-wrap items-center justify-between gap-3 rounded-panel border border-line bg-right-pane px-4 py-3">
        <p className="flex min-w-0 items-center gap-2 text-sm text-text">
          <CircleAlert size={16} className="shrink-0 text-warning" aria-hidden="true" />
          <span className="min-w-0">上一次生成的结果还没确认，可以沿用原请求恢复，不会重复创建。</span>
        </p>
        <Button variant="secondary" onClick={() => setWizard(true)}>恢复生成</Button>
      </div>}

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
          description="有资料就勾选资料生成，没有也行——写下想学的主题，AI 会排出一条按课时推进的学习路径。"
          action={<Button onClick={() => setWizard(true)}>生成第一门课程</Button>}
        />
      ) : (
        <div className="stagger-list grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {courses.map((course) => <CourseCard key={course.id} course={course}
            generation={currentGeneration(course, generation[course.id])} onDelete={setCourseToDelete} />)}
        </div>
      )}

      {!loading && !error && cursor && <div className="mt-4 flex items-center gap-3">
        <Button variant="secondary" onClick={() => void load(cursor)}>加载更多课程</Button>
        <span className="text-sm text-muted">已显示 {courses.length} / {total} 门</span>
      </div>}

      {courseToDelete && (
        <ConfirmActionDialog
          title="删除课程"
          description={`确定删除《${courseToDelete.title}》及其课时？此操作无法撤销。知识点、资料和题目会保留。`}
          confirmLabel="删除课程"
          onConfirm={() => deleteCourse(courseToDelete)}
          onClose={() => setCourseToDelete(null)}
        />
      )}

      {wizard && (
        <CourseWizardModal
          onUseOutline={() => { setWizard(false); setBootstrapOpen(true); }}
          onClose={() => { setWizard(false); void load(); }}
          onCreated={(course) => {
            setWizard(false);
            const draft = course.bootstrap_meta?.degraded || course.bootstrap_meta?.partial_fallback;
            toast(draft ? "课程草稿已生成" : "课程已生成", "success");
            navigate(`/courses/${course.id}`);
          }}
        />
      )}

      {bootstrapOpen && (
        <CourseBootstrapModal
          onClose={() => setBootstrapOpen(false)}
          onCreated={(course) => {
            setBootstrapOpen(false);
            navigate(`/courses/${course.id}`);
          }}
        />
      )}
    </>
  );
}
