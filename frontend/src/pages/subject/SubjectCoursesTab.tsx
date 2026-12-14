// Domain: assets - subject detail views and resource state.
import { Button } from "../../components/Button";
import { EmptyState } from "../../components/EmptyState";
import { ResourceState } from "./ResourceState";
import type { SubjectData } from "./useSubjectData";
import { useNavigate } from "react-router-dom";
import { PlayCircle } from "lucide-react";
import { CourseCard } from "../../components/CourseCard";
import { currentGeneration, useCourseGeneration } from "../../components/course/useCourseGeneration";

type Props = {
courses: SubjectData["courses"]; documents: SubjectData["documents"]; busy: string; subjectId: string; requireDocuments: (action: () => void) => void; setWizard: (value: boolean) => void;
};

export function SubjectCoursesTab({ courses, documents, busy, subjectId, requireDocuments, setWizard }: Props) {
  const navigate = useNavigate();
  const { results } = useCourseGeneration(courses.data ?? []);
  return (
    <section id="subject-courses" aria-label="课程">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg font-medium">课程与学习进度</h2>
        <Button variant="secondary" className="min-h-11" onClick={() => navigate(`/learning/${encodeURIComponent(subjectId)}`)}>
          <PlayCircle size={16} aria-hidden="true" />开始学习
        </Button>
      </div>
      <ResourceState {...courses}>
        {!courses.data?.length ? (
          <EmptyState
            title="还没有课程"
            description="选择本学科资料，设置学习目标和学时，生成可逐课学习的课程。"
            action={
              <Button
                className="min-h-11"
                variant="secondary"
                disabled={!!busy || documents.loading}
                onClick={() => requireDocuments(() => setWizard(true))}
              >
                生成课程
              </Button>
            }
          />
        ) : (
          <div className="grid gap-4 sm:grid-cols-2">
            {courses.data.map((course) => (
              <CourseCard key={course.id} course={course} generation={currentGeneration(course, results[course.id])} />
            ))}
          </div>
        )}
      </ResourceState>
    </section>
  );
}
