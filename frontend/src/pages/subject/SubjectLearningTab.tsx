// Domain: assets - subject detail views and resource state.
import { Button } from "../../components/Button";
import type { SubjectData } from "./useSubjectData";
import { useNavigate } from "react-router-dom";
import { PlayCircle } from "lucide-react";
import type { SubjectTab } from "./SubjectTabs";

type Props = {
courses: SubjectData["courses"]; subjectId: string; setTab: (tab: SubjectTab) => void;
};

export function SubjectLearningTab({ courses, subjectId, setTab }: Props) {
  const navigate = useNavigate();
  const learningCourse = courses.data?.[0] ?? null;
  return (
    <section id="subject-learning" aria-label="学习">
      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_300px]">
        <div className="min-w-0 rounded-panel border border-line bg-ground p-5 sm:p-6">
          <p className="flex items-center gap-2 text-[13px] text-muted">
            <PlayCircle size={16} aria-hidden="true" className="text-accent" />
            逐块学习
          </p>
          <h2 className="mt-2 max-w-[28ch] break-words text-2xl font-normal text-text">
            从一块讲义开始
          </h2>
          <p className="mt-2 max-w-[52ch] text-[13px] leading-6 text-muted">
            助教先讲一块，再配几道题。提交后看判分、错因和易错点，
            答错可以再试一次，也可以请助教换个讲法。学完一块，继续下一块。
          </p>
          <div className="mt-5 flex flex-wrap gap-2">
            <Button
              className="min-h-11"
              variant="secondary"
              onClick={() => navigate(`/learning/${encodeURIComponent(subjectId)}`)}
            >
              <PlayCircle size={16} aria-hidden="true" />
              开始学习
            </Button>
            <Button
              className="min-h-11"
              variant="secondary"
              onClick={() => setTab("courses")}
            >
              课程与进度
            </Button>
          </div>
          <div className="mt-5 border-t border-line pt-4">
            {courses.loading ? (
              <p role="status" className="text-[13px] text-muted">正在读取课程…</p>
            ) : learningCourse ? (
              <p className="break-words text-[13px] leading-6 text-muted">
                当前课程：<span className="text-text">{learningCourse.title}</span>
                <span className="num ml-2">
                  {learningCourse.completed_lessons} / {learningCourse.total_lessons} 课时完成
                </span>
              </p>
            ) : (
              <p className="break-words text-[13px] leading-6 text-muted">
                还没有课程。先到课程页生成课程，再回来逐块学习。
              </p>
            )}
          </div>
        </div>
        <aside className="min-w-0 rounded-panel border border-line bg-surface p-5">
          <h3 className="text-sm font-semibold text-text">学习方式</h3>
          <ol className="mt-3 space-y-3">
            {[
              "讲义：按小节切块，跟着助教的节奏读。",
              "练习：每块配 1–3 题，提交后立刻反馈。",
              "记录：作答、对错与用时自动写进学科档案。",
            ].map((item, index) => (
              <li key={item} className="flex min-w-0 items-start gap-2.5 text-[13px] leading-6 text-muted">
                <span
                  aria-hidden="true"
                  className="num mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full border border-control text-[13px] text-text"
                >
                  {index + 1}
                </span>
                <span className="min-w-0 break-words">{item}</span>
              </li>
            ))}
          </ol>
        </aside>
      </div>
    </section>
  );
}
