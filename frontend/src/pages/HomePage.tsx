import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ArrowRight, BookMarked, BookOpen, Clock, FileText, FolderOpen, Sparkles } from "lucide-react";
import { api } from "../api/client";
import type { Course, Document, Stats, WordbookStats } from "../api/types";
import { AssistantHints } from "../components/assistant/AssistantHints";
import { AgentWorkspace } from "../components/chat/AgentWorkspace";
import { CheckinCard } from "../components/home/CheckinCard";
import { QuickReviewCard } from "../components/home/QuickReviewCard";
import { courseHeroItem } from "../components/home/ContinueLearningStrip";
import { OnboardingGuide } from "../components/OnboardingGuide";
import { SubjectModal } from "../components/SubjectModal";
import { useQuickAskRegister } from "../components/quickAsk/QuickAskContext";
import { DAILY_XP_GOAL, readTodayXp, touchToday } from "../utils/streak";

const RIGHT_PANE_PREF_KEY = "ai_learner_right_pane_open_v1";
const WIDE_DESKTOP_QUERY = "(min-width: 1200px)";

function readInitialRightOpen(): boolean {
  if (typeof window === "undefined") return false;
  if (!window.matchMedia(WIDE_DESKTOP_QUERY).matches) return false;
  try {
    const saved = localStorage.getItem(RIGHT_PANE_PREF_KEY);
    if (saved === "0") return false;
    if (saved === "1") return true;
  } catch {
    /* ignore */
  }
  return true;
}

const taskLinkClass = "mn-press flex min-h-10 items-center justify-between gap-2 rounded-row px-2 text-[13px] transition-colors hover:bg-surface/60 hover:underline";
const statLinkClass = "mn-press min-w-0 px-2 py-2.5 text-center transition-colors hover:bg-surface/65";

/** 首页（/）：全屏工作台风格对话主画布 + 右侧滑出学习总览检查栏。 */
export function HomePage() {
  const navigate = useNavigate();
  useQuickAskRegister(null);
  const [courses, setCourses] = useState<Course[]>([]);
  const [stats, setStats] = useState<Stats | null>(null);
  const [statsChecked, setStatsChecked] = useState(false);
  const [knowledgeCount, setKnowledgeCount] = useState<number | null>(null);
  const [wordbookStats, setWordbookStats] = useState<WordbookStats | null>(null);
  const [loadError, setLoadError] = useState(false);
  const [documents, setDocuments] = useState<Document[]>([]);
  const [subjectCount, setSubjectCount] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [creatingSubject, setCreatingSubject] = useState(false);
  const [rightOpen, setRightOpen] = useState<boolean>(readInitialRightOpen);
  const [xp, setXp] = useState(0);
  const [streakInfo, setStreakInfo] = useState({ streak: 1, weekDays: 1 });

  const handleToggleRight = useCallback(() => {
    setRightOpen((prev) => {
      const next = !prev;
      if (typeof window !== "undefined" && window.matchMedia(WIDE_DESKTOP_QUERY).matches) {
        try {
          localStorage.setItem(RIGHT_PANE_PREF_KEY, next ? "1" : "0");
        } catch {
          /* ignore */
        }
      }
      return next;
    });
  }, []);

  const loadHome = useCallback(async () => {
    setLoading(true);
    setLoadError(false);
    setStreakInfo(touchToday());
    setXp(readTodayXp());
    const results = await Promise.allSettled([
      api.listDocuments(),
      api.listSubjects(),
      api.courses(),
      api.stats(),
      api.listKnowledgePoints(),
      api.wordbookStats(),
    ]);
    const [docsRes, subjectsRes, coursesRes, statsRes, kpRes, wbRes] = results;
    if (docsRes.status === "fulfilled") setDocuments(docsRes.value);
    if (subjectsRes.status === "fulfilled") setSubjectCount(subjectsRes.value.length);
    if (coursesRes.status === "fulfilled") setCourses(coursesRes.value);
    if (statsRes.status === "fulfilled") setStats(statsRes.value);
    if (kpRes.status === "fulfilled") setKnowledgeCount(kpRes.value.length);
    if (wbRes.status === "fulfilled") setWordbookStats(wbRes.value);
    if (results.some((r) => r.status === "rejected")) setLoadError(true);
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
  const pendingConfirm = documents.filter((d) => d.needs_confirmation || d.classification?.needs_confirmation).length;
  const failedDocs = documents.filter((d) => d.status === "failed").length;
  const reviewDue = stats?.review_due ?? 0;
  const recentDocs = [...documents]
    .sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at))
    .slice(0, 4);

  const rightPanel = (
    <div className="home-editorial editorial-ui mx-auto w-full max-w-xl space-y-5 px-1 pt-3">
      <header className="border-b border-line pb-4">
        <h2 className="font-display text-2xl font-normal leading-tight tracking-[-0.02em]">
          今天，继续学习
        </h2>
        <p className="mt-1 text-[13px] leading-relaxed text-muted">接续课程，查看今天的练习与进度。</p>
      </header>

      {loadError && (
        <div role="alert" className="flex items-center justify-between gap-2 rounded-row border border-warning/40 bg-surface px-3 py-2 text-[13px] text-text">
          <span>部分学情数据加载失败，当前展示可能不完整。</span>
          <button
            type="button"
            onClick={() => void loadHome()}
            className="editorial-press shrink-0 font-medium text-accent hover:underline"
          >
            重新加载
          </button>
        </div>
      )}

      <OnboardingGuide
        documentCount={stats?.documents ?? null}
        subjectCount={subjectCount}
        loading={loading || !statsChecked}
        onCreateSubject={() => setCreatingSubject(true)}
        onImport={() => navigate("/library", { state: { onboardingImport: true } })}
      />

      {/* 1. 继续学习（含下一讲具体标题） */}
      <section className="editorial-surface mn-card-lift rounded-panel border border-line bg-ground p-3.5">
        <div className="mb-2 flex items-center justify-between gap-2">
          <h3 className="font-sans text-[13px] font-medium text-muted">继续学习</h3>
          {activeCourse && <span className="tabular-nums shrink-0 text-[13px] font-medium text-accent">{courseProgress}%</span>}
        </div>
        {heroCourse ? (
          <>
            <p className="line-clamp-2 break-words text-sm font-medium text-text">{heroCourse.title}</p>
            {heroCourse.meta && <p className="tabular-nums mt-1 line-clamp-2 break-words text-[13px] text-muted">{heroCourse.meta}</p>}
            <div className="mt-3 h-1 overflow-hidden rounded-full bg-surface">
              <div className="h-full rounded-full bg-accent transition-[width] duration-300 ease-out" style={{ width: `${courseProgress}%` }} />
            </div>
            <Link
              to={heroCourse.href}
              className="editorial-press mt-2 inline-flex min-h-8 items-center gap-1 text-[13px] font-medium text-accent hover:underline"
            >
              {heroCourse.action}课程 <ArrowRight size={12} />
            </Link>
          </>
        ) : (
          <Link to="/courses" className="editorial-press inline-flex min-h-8 items-center gap-1 text-[13px] font-medium text-accent hover:underline">
            前往课程选择 <ArrowRight size={12} />
          </Link>
        )}
      </section>

      {/* 2. 每日打卡与学习海报 */}
      <CheckinCard
        xp={xp}
        xpGoal={DAILY_XP_GOAL}
        fallbackStreak={streakInfo.streak}
        fallbackWeekDays={streakInfo.weekDays}
      />

      {/* 3. 今日待办 */}
      <section>
        <h3 className="mb-1 flex items-center gap-1.5 font-sans text-sm font-medium text-text">
          <Clock size={14} className="text-muted" aria-hidden="true" /> 今日待办
        </h3>
        <div className="divide-y divide-line border-y border-line">
          <Link
            to="/practice"
            className={taskLinkClass}
          >
            <span className="text-text">到期错题复习</span>
            <span className="tabular-nums shrink-0 font-medium text-accent">{reviewDue} 题</span>
          </Link>
          <Link
            to="/english"
            className={taskLinkClass}
          >
            <span className="inline-flex items-center gap-1.5 text-text"><BookMarked size={12} className="text-muted" aria-hidden="true" /> 单词打卡</span>
            <span className="tabular-nums shrink-0 text-muted">{wordbookStats?.total ?? 0} 词</span>
          </Link>
          <Link
            to="/practice?tab=quiz"
            className={taskLinkClass}
          >
            <span className="text-text">考试自测</span>
            <span className="shrink-0 font-medium text-accent">生成新题</span>
          </Link>
          {(pendingConfirm > 0 || failedDocs > 0) && (
            <Link
              to="/library"
              className={taskLinkClass}
            >
              <span className="text-text">资料待处理</span>
              <span className="tabular-nums shrink-0 font-medium text-warning">{pendingConfirm + failedDocs} 份</span>
            </Link>
          )}
        </div>
      </section>

      {/* 4. 学习概览 */}
      <section>
        <h3 className="mb-2 font-sans text-sm font-medium text-text">学习概览</h3>
        <div className="grid grid-cols-3 divide-x divide-line overflow-hidden rounded-panel border border-line bg-ground">
          <Link to="/library" className={statLinkClass}>
            <div className="inline-flex items-center justify-center gap-1 text-muted">
              <FolderOpen size={12} aria-hidden="true" />
              <span className="text-[12px]">资料</span>
            </div>
            <p className="tabular-nums mt-0.5 break-words text-base font-medium text-text">{stats?.documents ?? documents.length}</p>
          </Link>
          <Link to="/knowledge/heatmap" className={statLinkClass}>
            <div className="inline-flex items-center justify-center gap-1 text-muted">
              <BookOpen size={12} aria-hidden="true" />
              <span className="text-[12px]">知识点</span>
            </div>
            <p className="tabular-nums mt-0.5 break-words text-base font-medium text-text">{knowledgeCount !== null ? knowledgeCount : "—"}</p>
          </Link>
          <Link to="/english" className={statLinkClass}>
            <div className="inline-flex items-center justify-center gap-1 text-muted">
              <Sparkles size={12} aria-hidden="true" />
              <span className="text-[12px]">生词本</span>
            </div>
            <p className="tabular-nums mt-0.5 break-words text-base font-medium text-text">{wordbookStats?.total ?? 0}</p>
          </Link>
        </div>
      </section>

      {/* 5. 最近资料快捷列表 */}
      <section className="pb-2">
        <div className="mb-2 flex items-center justify-between gap-2">
          <h3 className="font-sans text-sm font-medium text-text">最近资料</h3>
          <Link to="/library" className="editorial-press tabular-nums text-[13px] text-accent hover:underline">
            全部 ({documents.length})
          </Link>
        </div>
        {!recentDocs.length ? (
          <p className="text-[13px] text-muted">暂无资料，去资料库上传一份即可开始。</p>
        ) : (
          <ul className="divide-y divide-line border-y border-line text-[13px]">
            {recentDocs.map((doc) => (
              <li key={doc.id}>
                <Link
                  to={`/library?document=${encodeURIComponent(doc.id)}`}
                  title={doc.title}
                  className="editorial-press flex min-h-10 items-center gap-2 rounded-row px-2 text-text hover:underline"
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
        topContent={<QuickReviewCard />}
        embedded
        rightOpen={rightOpen}
        continueLearningHref={heroCourse?.href ?? "/courses"}
        starterSuggestions={{
          course: heroCourse ? {
            title: heroCourse.lessonTitle ? `继续${heroCourse.lessonTitle}` : `${heroCourse.action}课程｜${heroCourse.title}`,
            href: heroCourse.href,
          } : undefined,
          review: reviewDue > 0 ? { title: `复习 ${reviewDue} 道到期题`, href: "/practice?tab=review" } : undefined,
        }}
        onToggleRight={handleToggleRight}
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
