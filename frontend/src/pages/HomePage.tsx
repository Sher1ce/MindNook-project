import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ArrowRight, BookOpen, Clock, FolderOpen, Sparkles } from "lucide-react";
import { api } from "../api/client";
import type { Course, Document, Stats, WordbookStats } from "../api/types";
import { AssistantHints } from "../components/assistant/AssistantHints";
import { AgentWorkspace } from "../components/chat/AgentWorkspace";
import { OnboardingGuide } from "../components/OnboardingGuide";
import { SubjectModal } from "../components/SubjectModal";
import { useQuickAskRegister } from "../components/quickAsk/QuickAskContext";

/** 首页（/）：以学习 Agent 对话为核心主画布，右侧搭配紧凑今日学习上下文栏。 */
export function HomePage() {
  const navigate = useNavigate();
  useQuickAskRegister(null);
  const [courses, setCourses] = useState<Course[]>([]);
  const [stats, setStats] = useState<Stats | null>(null);
  const [statsChecked, setStatsChecked] = useState(false);
  const [knowledgeCount, setKnowledgeCount] = useState<number | null>(null);
  const [wordbookStats, setWordbookStats] = useState<WordbookStats | null>(null);
  const [documents, setDocuments] = useState<Document[]>([]);
  const [subjectCount, setSubjectCount] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [creatingSubject, setCreatingSubject] = useState(false);

  const loadHome = useCallback(async () => {
    setLoading(true);
    const [docsRes, subjectsRes, coursesRes, statsRes, kpRes, wbRes] = await Promise.allSettled([
      api.listDocuments(),
      api.listSubjects(),
      api.courses(),
      api.stats(),
      api.listKnowledgePoints(),
      api.wordbookStats(),
    ]);
    if (docsRes.status === "fulfilled") setDocuments(docsRes.value);
    if (subjectsRes.status === "fulfilled") setSubjectCount(subjectsRes.value.length);
    if (coursesRes.status === "fulfilled") setCourses(coursesRes.value);
    if (statsRes.status === "fulfilled") setStats(statsRes.value);
    if (kpRes.status === "fulfilled") setKnowledgeCount(kpRes.value.length);
    if (wbRes.status === "fulfilled") setWordbookStats(wbRes.value);
    setStatsChecked(true);
    setLoading(false);
  }, []);

  useEffect(() => { void loadHome(); }, [loadHome]);

  const activeCourse =
    courses.find((c) => c.total_lessons > 0 && c.completed_lessons < c.total_lessons)
    ?? courses[0]
    ?? null;
  const courseProgress = activeCourse && activeCourse.total_lessons > 0
    ? Math.round((activeCourse.completed_lessons / activeCourse.total_lessons) * 100)
    : 0;
  const pendingConfirm = documents.filter((d) => d.needs_confirmation || d.classification?.needs_confirmation).length;
  const failedDocs = documents.filter((d) => d.status === "failed").length;
  const reviewDue = stats?.review_due ?? 0;

  return (
    <>
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-[minmax(0,1fr)_296px]">
        {/* 主画布：Agent 对话核心 */}
        <div className="min-w-0">
          <AgentWorkspace embedded />
        </div>

        {/* 右侧紧凑学习上下文栏 */}
        <aside aria-label="今日学习概览" className="min-w-0 space-y-3.5">
          <OnboardingGuide
            documentCount={stats?.documents ?? null}
            subjectCount={subjectCount}
            loading={loading || !statsChecked}
            onCreateSubject={() => setCreatingSubject(true)}
            onImport={() => navigate("/library", { state: { onboardingImport: true } })}
          />

          {/* 继续学习 */}
          <section className="rounded-panel border border-line bg-ground p-4">
            <div className="mb-2 flex items-center justify-between gap-2">
              <span className="inline-flex items-center gap-1.5 text-xs font-medium text-muted">
                <Sparkles size={13} className="text-accent" /> 继续学习
              </span>
              {activeCourse && (
                <span className="num text-xs font-medium text-accent">{courseProgress}%</span>
              )}
            </div>
            {activeCourse ? (
              <>
                <h2 className="line-clamp-2 text-sm font-semibold text-text">{activeCourse.title}</h2>
                <p className="mt-1 text-xs text-muted">
                  已完成 {activeCourse.completed_lessons} / {activeCourse.total_lessons} 讲
                </p>
                <div className="mt-2.5 h-1.5 overflow-hidden rounded-full bg-surface">
                  <div className="h-full rounded-full bg-accent transition-all" style={{ width: `${courseProgress}%` }} />
                </div>
                <Link
                  to={`/courses/${encodeURIComponent(activeCourse.id)}`}
                  className="mt-3 inline-flex w-full items-center justify-center gap-1.5 rounded-control bg-accent px-3 py-2 text-xs font-medium text-accent-ink hover:opacity-90"
                >
                  继续学习 <ArrowRight size={13} />
                </Link>
              </>
            ) : (
              <div className="space-y-2.5">
                <p className="text-xs text-muted">还没有进行中的课程，可以从学科里生成一门。</p>
                <Link
                  to="/subjects"
                  className="inline-flex w-full items-center justify-center gap-1.5 rounded-control border border-line bg-surface px-3 py-2 text-xs font-medium text-text hover:border-accent/50"
                >
                  前往学习 <ArrowRight size={13} />
                </Link>
              </div>
            )}
          </section>

          {/* 今日待办 */}
          <section className="rounded-panel border border-line bg-ground p-4">
            <h2 className="mb-2.5 flex items-center gap-1.5 text-xs font-medium text-muted">
              <Clock size={13} /> 今日待办
            </h2>
            <div className="space-y-2 text-xs">
              <Link
                to="/practice"
                className="flex items-center justify-between rounded-row border border-line bg-surface/50 px-3 py-2 hover:border-accent/40"
              >
                <span className="text-text">到期错题复习</span>
                <span className="num font-medium text-accent">{reviewDue} 题</span>
              </Link>
              {(pendingConfirm > 0 || failedDocs > 0) && (
                <Link
                  to="/library"
                  className="flex items-center justify-between rounded-row border border-line bg-surface/50 px-3 py-2 hover:border-accent/40"
                >
                  <span className="text-text">资料待处理</span>
                  <span className="num font-medium text-warning">{pendingConfirm + failedDocs} 份</span>
                </Link>
              )}
            </div>
          </section>

          {/* 精简学习数字 */}
          <section className="rounded-panel border border-line bg-ground p-4">
            <div className="grid grid-cols-3 gap-2 text-center">
              <Link to="/library" className="rounded-row p-2 hover:bg-surface/70">
                <FolderOpen size={14} className="mx-auto text-muted" />
                <p className="num mt-1 text-sm font-semibold text-text">{stats?.documents ?? documents.length}</p>
                <p className="text-[11px] text-muted">资料</p>
              </Link>
              <Link to="/knowledge/heatmap" className="rounded-row p-2 hover:bg-surface/70">
                <BookOpen size={14} className="mx-auto text-muted" />
                <p className="num mt-1 text-sm font-semibold text-text">{knowledgeCount ?? stats?.cards ?? 0}</p>
                <p className="text-[11px] text-muted">知识点</p>
              </Link>
              <Link to="/english" className="rounded-row p-2 hover:bg-surface/70">
                <Sparkles size={14} className="mx-auto text-muted" />
                <p className="num mt-1 text-sm font-semibold text-text">{wordbookStats?.total ?? 0}</p>
                <p className="text-[11px] text-muted">生词本</p>
              </Link>
            </div>
          </section>

          <AssistantHints />
        </aside>
      </div>

      {creatingSubject && (
        <SubjectModal
          onClose={() => setCreatingSubject(false)}
          onSaved={() => { setCreatingSubject(false); void loadHome(); }}
        />
      )}
    </>
  );
}
