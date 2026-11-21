import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ArrowRight, BookMarked, BookOpen, Clock, FileText, Flame, FolderOpen, Sparkles } from "lucide-react";
import { api } from "../api/client";
import type { Course, Document, Stats, WordbookStats } from "../api/types";
import { AssistantHints } from "../components/assistant/AssistantHints";
import { AgentWorkspace } from "../components/chat/AgentWorkspace";
import { courseHeroItem } from "../components/home/ContinueLearningStrip";
import { OnboardingGuide } from "../components/OnboardingGuide";
import { SubjectModal } from "../components/SubjectModal";
import { useQuickAskRegister } from "../components/quickAsk/QuickAskContext";
import { DAILY_XP_GOAL, readTodayXp, touchToday } from "../utils/streak";

/** 首页（/）：全屏 Antigravity 风格对话主画布 + 右侧滑出学习总览检查栏。 */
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
  const [xp, setXp] = useState(0);
  const [streakInfo, setStreakInfo] = useState({ streak: 1, weekDays: 1 });

  const loadHome = useCallback(async () => {
    setLoading(true);
    setStreakInfo(touchToday());
    setXp(readTodayXp());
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

  const heroCourse = courseHeroItem(courses);
  const activeCourse =
    courses.find((c) => c.total_lessons > 0 && c.completed_lessons < c.total_lessons)
    ?? courses[0]
    ?? null;
  const courseProgress = activeCourse && activeCourse.total_lessons > 0
    ? Math.round((activeCourse.completed_lessons / activeCourse.total_lessons) * 100)
    : 0;
  const xpPct = Math.min(100, Math.round((xp / DAILY_XP_GOAL) * 100));
  const pendingConfirm = documents.filter((d) => d.needs_confirmation || d.classification?.needs_confirmation).length;
  const failedDocs = documents.filter((d) => d.status === "failed").length;
  const reviewDue = stats?.review_due ?? 0;
  const recentDocs = [...documents]
    .sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at))
    .slice(0, 4);

  const rightSummary = reviewDue > 0
    ? `${reviewDue} 待复习`
    : heroCourse
      ? "继续学习"
      : undefined;

  const rightPanel = (
    <div className="space-y-5 pt-1">
      <OnboardingGuide
        documentCount={stats?.documents ?? null}
        subjectCount={subjectCount}
        loading={loading || !statsChecked}
        onCreateSubject={() => setCreatingSubject(true)}
        onImport={() => navigate("/library", { state: { onboardingImport: true } })}
      />

      {/* 1. 继续学习（含下一讲具体标题） */}
      <section className="border-b border-line/70 pb-4">
        <div className="mb-1.5 flex items-center justify-between gap-2">
          <span className="text-[11px] font-medium uppercase tracking-wide text-muted">继续学习</span>
          {activeCourse && <span className="num text-xs font-medium text-accent">{courseProgress}%</span>}
        </div>
        {heroCourse ? (
          <>
            <h2 className="line-clamp-2 text-sm font-medium text-text">{heroCourse.title}</h2>
            {heroCourse.meta && <p className="mt-1 line-clamp-2 text-xs text-muted">{heroCourse.meta}</p>}
            <div className="mt-2 h-1 overflow-hidden rounded-full bg-ground">
              <div className="h-full rounded-full bg-accent transition-all" style={{ width: `${courseProgress}%` }} />
            </div>
            <Link
              to={heroCourse.href}
              className="mt-2.5 inline-flex items-center gap-1 text-xs font-medium text-accent hover:underline"
            >
              {heroCourse.action}课程 <ArrowRight size={12} />
            </Link>
          </>
        ) : (
          <Link to="/subjects" className="inline-flex items-center gap-1 text-xs font-medium text-accent hover:underline">
            前往学科选择课程 <ArrowRight size={12} />
          </Link>
        )}
      </section>

      {/* 2. 今日节奏与经验 */}
      <section className="border-b border-line/70 pb-4">
        <div className="mb-1.5 flex items-center justify-between gap-2">
          <span className="flex items-center gap-1 text-[11px] font-medium uppercase tracking-wide text-muted">
            <Flame size={12} /> 今日节奏
          </span>
          <span className="num text-xs font-medium text-text">{xp} / {DAILY_XP_GOAL} XP</span>
        </div>
        <div className="h-1 overflow-hidden rounded-full bg-ground">
          <div className="h-full rounded-full bg-accent transition-all" style={{ width: `${xpPct}%` }} />
        </div>
        <p className="num mt-2 text-xs text-muted">
          连续学习 {streakInfo.streak} 天 · 本周 {streakInfo.weekDays} 天
        </p>
      </section>

      {/* 3. 今日待办 */}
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
          <Link
            to="/english"
            className="flex items-center justify-between rounded-row px-2 py-1.5 transition-colors hover:bg-ground"
          >
            <span className="inline-flex items-center gap-1.5 text-text"><BookMarked size={12} className="text-muted" /> 单词打卡</span>
            <span className="num text-muted">{wordbookStats?.total ?? 0} 词</span>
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

      {/* 4. 学习概览 */}
      <section className="border-b border-line/70 pb-4">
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

      {/* 5. 最近资料快捷列表 */}
      <section className="pb-2">
        <div className="mb-2 flex items-center justify-between gap-2">
          <span className="text-[11px] font-medium uppercase tracking-wide text-muted">最近资料</span>
          <Link to="/library" className="text-[11px] text-accent hover:underline">
            全部 ({documents.length})
          </Link>
        </div>
        {!recentDocs.length ? (
          <p className="text-xs text-muted">暂无资料，去资料库上传一份即可开始。</p>
        ) : (
          <ul className="space-y-1 text-xs">
            {recentDocs.map((doc) => (
              <li key={doc.id}>
                <Link
                  to={`/library?document=${encodeURIComponent(doc.id)}`}
                  title={doc.title}
                  className="flex items-center gap-2 rounded-row px-2 py-1.5 text-text transition-colors hover:bg-ground"
                >
                  <FileText size={12} className="shrink-0 text-muted" aria-hidden="true" />
                  <span className="min-w-0 flex-1 truncate">{doc.title}</span>
                </Link>
              </li>
            ))}
          </ul>
        )}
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
