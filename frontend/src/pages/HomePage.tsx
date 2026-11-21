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

/** 首页（/）：默认呈现干净的 Antigravity 风格全屏对话画布，右侧检查栏默认收起并支持平滑展开。 */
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
  const [rightOpen, setRightOpen] = useState(false);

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

  const rightSummary = reviewDue > 0
    ? `${reviewDue} 待复习`
    : activeCourse
      ? "继续学习"
      : undefined;

  const rightPanel = (
    <div className="space-y-5">
      <OnboardingGuide
        documentCount={stats?.documents ?? null}
        subjectCount={subjectCount}
        loading={loading || !statsChecked}
        onCreateSubject={() => setCreatingSubject(true)}
        onImport={() => navigate("/library", { state: { onboardingImport: true } })}
      />

      {/* 无边框轻量分组：参考 Antigravity 右侧栏 */}
      <section className="border-b border-line/70 pb-4">
        <div className="mb-1.5 flex items-center justify-between gap-2">
          <span className="text-[11px] font-medium uppercase tracking-wide text-muted">继续学习</span>
          {activeCourse && <span className="num text-xs font-medium text-accent">{courseProgress}%</span>}
        </div>
        {activeCourse ? (
          <>
            <h2 className="line-clamp-2 text-sm font-medium text-text">{activeCourse.title}</h2>
            <p className="mt-1 text-xs text-muted">
              已完成 {activeCourse.completed_lessons} / {activeCourse.total_lessons} 讲
            </p>
            <div className="mt-2 h-1 overflow-hidden rounded-full bg-surface">
              <div className="h-full rounded-full bg-accent transition-all" style={{ width: `${courseProgress}%` }} />
            </div>
            <Link
              to={`/courses/${encodeURIComponent(activeCourse.id)}`}
              className="mt-2.5 inline-flex items-center gap-1 text-xs font-medium text-accent hover:underline"
            >
              进入课程 <ArrowRight size={12} />
            </Link>
          </>
        ) : (
          <Link to="/subjects" className="inline-flex items-center gap-1 text-xs font-medium text-accent hover:underline">
            前往学科选择课程 <ArrowRight size={12} />
          </Link>
        )}
      </section>

      <section className="border-b border-line/70 pb-4">
        <h2 className="mb-2 flex items-center gap-1.5 text-[11px] font-medium uppercase tracking-wide text-muted">
          <Clock size={12} /> 今日待办
        </h2>
        <div className="space-y-1 text-xs">
          <Link
            to="/practice"
            className="flex items-center justify-between rounded-row px-2 py-1.5 transition-colors hover:bg-ground"
          >
            <span className="text-text">到期错题复习</span>
            <span className="num font-medium text-accent">{reviewDue} 题</span>
          </Link>
          {(pendingConfirm > 0 || failedDocs > 0) && (
            <Link
              to="/library"
              className="flex items-center justify-between rounded-row px-2 py-1.5 transition-colors hover:bg-ground"
            >
              <span className="text-text">资料待处理</span>
              <span className="num font-medium text-warning">{pendingConfirm + failedDocs} 份</span>
            </Link>
          )}
        </div>
      </section>

      <section className="pb-2">
        <div className="grid grid-cols-3 gap-1 text-center">
          <Link to="/library" className="rounded-row py-2 transition-colors hover:bg-ground">
            <FolderOpen size={14} className="mx-auto text-muted" />
            <p className="num mt-1 text-sm font-semibold text-text">{stats?.documents ?? documents.length}</p>
            <p className="text-[11px] text-muted">资料</p>
          </Link>
          <Link to="/knowledge/heatmap" className="rounded-row py-2 transition-colors hover:bg-ground">
            <BookOpen size={14} className="mx-auto text-muted" />
            <p className="num mt-1 text-sm font-semibold text-text">{knowledgeCount ?? stats?.cards ?? 0}</p>
            <p className="text-[11px] text-muted">知识点</p>
          </Link>
          <Link to="/english" className="rounded-row py-2 transition-colors hover:bg-ground">
            <Sparkles size={14} className="mx-auto text-muted" />
            <p className="num mt-1 text-sm font-semibold text-text">{wordbookStats?.total ?? 0}</p>
            <p className="text-[11px] text-muted">生词本</p>
          </Link>
        </div>
      </section>

      <AssistantHints />
    </div>
  );

  return (
    <>
      <AgentWorkspace
        embedded
        rightOpen={rightOpen}
        rightSummary={rightSummary}
        onToggleRight={() => setRightOpen((v) => !v)}
        rightSidebar={rightPanel}
      />
      {creatingSubject && (
        <SubjectModal
          onClose={() => setCreatingSubject(false)}
          onSaved={() => { setCreatingSubject(false); void loadHome(); }}
        />
      )}
    </>
  );
}
