import { Suspense, lazy, useCallback, useEffect, useLayoutEffect, useState } from "react";
import { Routes, Route, Navigate, useLocation, useNavigate, useParams, useSearchParams, type Location } from "react-router-dom";
import { useQuickAsk } from "./components/quickAsk/QuickAskContext";
import { Layout } from "./components/Layout";
import { DesktopTitleBar } from "./components/DesktopTitleBar";
import { LaunchSplash } from "./components/LaunchSplash";
import { ScratchpadDrawer } from "./components/ScratchpadDrawer";
import { RouteFallback } from "./components/RouteFallback";
import { EmptyState } from "./components/EmptyState";
import { Button } from "./components/Button";
import { Spinner } from "./components/Spinner";
import { Link } from "react-router-dom";
import { OnboardingProvider } from "./components/OnboardingGuide";
import { NativeShareSheet } from "./components/NativeShareSheet";
import { useAuth } from "./contexts/AuthContext";
import { r7PlanEnabled } from "./utils/r7";
import { recordRouteVisit, resolveStartupRedirectTarget } from "./utils/startupResume";

const CommandPalette = lazy(() => import("./components/CommandPalette").then(({ CommandPalette }) => ({ default: CommandPalette })));
const AuthPage = lazy(() => import("./pages/AuthPage").then(({ AuthPage }) => ({ default: AuthPage })));
const HomePage = lazy(() => import("./pages/HomePage").then(({ HomePage }) => ({ default: HomePage })));
const OnboardingPage = lazy(() => import("./pages/OnboardingPage").then(({ OnboardingPage }) => ({ default: OnboardingPage })));

const LibraryPage = lazy(() => import("./pages/LibraryPage").then(({ LibraryPage }) => ({ default: LibraryPage })));
const DocumentDetailPage = lazy(() => import("./pages/DocumentDetailPage").then(({ DocumentDetailPage }) => ({ default: DocumentDetailPage })));
const SubjectsPage = lazy(() => import("./pages/SubjectsPage").then(({ SubjectsPage }) => ({ default: SubjectsPage })));

const PaperAnalysisPage = lazy(() => import("./pages/PaperAnalysisPage").then(({ PaperAnalysisPage }) => ({ default: PaperAnalysisPage })));
const PaperComparePage = lazy(() => import("./pages/PaperComparePage").then(({ PaperComparePage }) => ({ default: PaperComparePage })));
const SubjectDetailPage = lazy(() => import("./pages/SubjectDetailPage").then(({ SubjectDetailPage }) => ({ default: SubjectDetailPage })));
const ChatPage = lazy(() => import("./pages/ChatPage").then(({ ChatPage }) => ({ default: ChatPage })));
const CoursesPage = lazy(() => import("./pages/CoursesPage").then(({ CoursesPage }) => ({ default: CoursesPage })));
const CourseOrSubjectRoute = lazy(() => import("./pages/CourseOrSubjectRoute").then(({ CourseOrSubjectRoute }) => ({ default: CourseOrSubjectRoute })));
const LessonPage = lazy(() => import("./pages/LessonPage").then(({ LessonPage }) => ({ default: LessonPage })));
const LearningPage = lazy(() => import("./pages/LearningPage").then(({ LearningPage }) => ({ default: LearningPage })));
const TeachingSessionPage = lazy(() => import("./pages/TeachingSessionPage").then(({ TeachingSessionPage }) => ({ default: TeachingSessionPage })));
const OcrPage = lazy(() => import("./pages/OcrPage").then(({ OcrPage }) => ({ default: OcrPage })));
const KnowledgePage = lazy(() => import("./pages/KnowledgePage").then(({ KnowledgePage }) => ({ default: KnowledgePage })));
const KnowledgeHeatmapPage = lazy(() => import("./pages/KnowledgeHeatmapPage"));
const EnglishPage = lazy(() => import("./pages/EnglishPage").then(({ EnglishPage }) => ({ default: EnglishPage })));
const CardsPage = lazy(() => import("./pages/CardsPage").then(({ CardsPage }) => ({ default: CardsPage })));
const SettingsPage = lazy(() => import("./pages/SettingsPage").then(({ SettingsPage }) => ({ default: SettingsPage })));
const PracticePage = lazy(() => import("./pages/PracticePage").then(({ PracticePage }) => ({ default: PracticePage })));
const ToolsPage = lazy(() => import("./pages/ToolsPage").then(({ ToolsPage }) => ({ default: ToolsPage })));
const NotesArchivePage = lazy(() => import("./pages/NotesArchivePage").then(({ NotesArchivePage }) => ({ default: NotesArchivePage })));
const NoteDetailPage = lazy(() => import("./pages/NoteDetailPage").then(({ NoteDetailPage }) => ({ default: NoteDetailPage })));
const MemoriesPage = lazy(() => import("./pages/MemoriesPage").then(({ MemoriesPage }) => ({ default: MemoriesPage })));
const WisdomReportPage = lazy(() => import("./pages/WisdomReportPage").then(({ WisdomReportPage }) => ({ default: WisdomReportPage })));

export function App() {
  const location = useLocation();
  const navigate = useNavigate();
  const backgroundLocation = (location.state as { backgroundLocation?: Location } | null)?.backgroundLocation;
  const { loading, statusError, authEnabled, authenticated, refresh } = useAuth();
  const [searchOpen, setSearchOpen] = useState(false);
  const [searchFocus, setSearchFocus] = useState(0);
  const [searchHelp, setSearchHelp] = useState(false);
  const [scratchpadOpen, setScratchpadOpen] = useState(false);
  const { setOpen: setQuickAskOpen, toggle: toggleQuickAsk } = useQuickAsk();
  const toggleScratchpad = useCallback(() => {
    setScratchpadOpen((prev) => !prev);
  }, []);
  const openSearch = useCallback((help = false) => {
    setQuickAskOpen(false);
    setSearchHelp(help);
    setSearchOpen(true);
    setSearchFocus(value => value + 1);
  }, [setQuickAskOpen]);

  // Register before QuickAskProvider's passive effect so search owns Ctrl+K.
  useLayoutEffect(() => {
    if (loading || (authEnabled && !authenticated)) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.isComposing) return;
      const key = event.key.toLowerCase();
      if (
        ((event.ctrlKey || event.metaKey) && event.shiftKey && !event.altKey && key === "s")
        || (event.altKey && !event.ctrlKey && !event.metaKey && !event.shiftKey && key === "n")
      ) {
        event.preventDefault();
        event.stopImmediatePropagation();
        if (!event.repeat) toggleScratchpad();
        return;
      }
      if (event.altKey) return;
      if ((event.ctrlKey || event.metaKey) && (key === "k" || (key === "j" && !event.shiftKey))) {
        event.preventDefault();
        event.stopImmediatePropagation();
        if (event.repeat) return;
        if (key === "k") openSearch();
        else { setSearchOpen(false); toggleQuickAsk(); }
      } else if ((event.ctrlKey || event.metaKey) && !event.shiftKey && (key === "1" || key === "2" || key === "3")) {
        event.preventDefault();
        event.stopImmediatePropagation();
        if (event.repeat) return;
        navigate(key === "1" ? "/" : key === "2" ? "/courses" : "/report");
      } else if (key === "?" && !event.ctrlKey && !event.metaKey && !event.repeat) {
        const target = event.target;
        if (target instanceof Element && target.closest('input, textarea, select, [contenteditable]:not([contenteditable="false"]), [role="textbox"]')) return;
        event.preventDefault();
        openSearch(true);
      }
    };
    window.addEventListener("keydown", onKeyDown, true);
    return () => window.removeEventListener("keydown", onKeyDown, true);
  }, [loading, authEnabled, authenticated, navigate, openSearch, toggleQuickAsk, toggleScratchpad]);

  if (loading) {
    return (
      <>
        <LaunchSplash />
        <DesktopTitleBar />
        <div className="flex min-h-dvh items-center justify-center bg-transparent pt-[var(--desktop-titlebar-height)] text-sm text-muted">
          <span className="inline-flex items-center gap-2"><Spinner />正在加载 MindNook…</span>
        </div>
      </>
    );
  }
  if (statusError) {
    return (
      <>
        <LaunchSplash />
        <DesktopTitleBar />
        <div className="flex min-h-dvh items-center justify-center bg-transparent px-4 pt-[var(--desktop-titlebar-height)]">
          <EmptyState
            title="暂时无法连接 MindNook 服务"
            description={statusError}
            action={<Button onClick={() => void refresh()}>重新连接</Button>}
          />
        </div>
      </>
    );
  }
  if (authEnabled && !authenticated) {
    return (
      <>
        <LaunchSplash />
        <DesktopTitleBar />
        <Suspense
          fallback={
            <div className="flex min-h-dvh items-center justify-center bg-transparent pt-[var(--desktop-titlebar-height)] text-sm text-muted">
              <span className="inline-flex items-center gap-2"><Spinner />正在加载 MindNook…</span>
            </div>
          }
        >
          <AuthPage />
        </Suspense>
      </>
    );
  }

  return (
    <OnboardingProvider>
    <StartupRouteGuard />
    <LaunchSplash />
    <DesktopTitleBar
      showTools
      scratchpadOpen={scratchpadOpen}
      onToggleScratchpad={toggleScratchpad}
    />
    <ScratchpadDrawer
      open={scratchpadOpen}
      onClose={() => setScratchpadOpen(false)}
    />
    <NativeShareSheet />
    {searchOpen && (
      <Suspense fallback={null}>
        <CommandPalette focusRequest={searchFocus} showHelp={searchHelp} onClose={() => setSearchOpen(false)} />
      </Suspense>
    )}
    <Routes location={backgroundLocation ?? location}>
      <Route element={<Layout onSearch={openSearch} scratchpadOpen={scratchpadOpen} onToggleScratchpad={toggleScratchpad} />}>
        <Route index element={<HomePage />} />
        <Route path="library" element={<LibraryPage />} />
        <Route path="library/document/:documentId" element={<DocumentDetailPage />} />
        <Route path="papers" element={<PaperAnalysisPage />} />
        <Route path="papers/compare" element={<PaperComparePage />} />
        <Route path="practice" element={<PracticePage />} />
        <Route path="tools" element={<ToolsPage />} />
        <Route path="notes/archive" element={<NotesArchivePage />} />
        <Route path="notes/:noteId" element={<NoteDetailPage />} />
        <Route path="subjects" element={<SubjectsPage />} />
        <Route path="subjects/:subjectId" element={<SubjectDetailPage />} />
        <Route path="learning/:subjectId" element={<LearningPage />} />
        <Route path="teaching/:sessionId" element={<TeachingSessionPage />} />
        <Route path="knowledge" element={<KnowledgePage />} />
        <Route path="knowledge/heatmap" element={<KnowledgeHeatmapPage />} />
        <Route path="courses" element={<CoursesPage />} />
        <Route path="courses/:courseId" element={<CourseOrSubjectRoute />} />
        <Route path="courses/:courseId/lessons/:lessonId" element={<LessonPage />} />
        <Route path="learn/:lessonId" element={<LearnLessonRedirect />} />
        <Route path="english" element={<EnglishPage />} />
        <Route path="words" element={<Navigate to="/english?tab=words" replace />} />
        <Route path="chat" element={<ChatPage />} />
        <Route path="ocr" element={<OcrPage />} />
        <Route path="cards" element={<CardsPage />} />
        <Route path="report" element={<WisdomReportPage />} />
        <Route path="memories" element={<MemoriesPage />} />
        <Route path="wisdom" element={<MemoriesPage />} />
        <Route path="workspace" element={<Navigate to="/notes/archive?tab=workspace" replace />} />
        {/* 旧路径保留可用：统一落到练习页对应 Tab，避免两套入口各写一遍页面。
            R7：/today 直达今日分区；/quiz 保留 quiz / question 参数；/review 保留 item / subject_id 参数。 */}
        <Route path="today" element={<Navigate to={r7PlanEnabled ? "/practice?tab=today" : "/practice"} replace />} />
        <Route path="quiz" element={<QuizRedirect />} />
        <Route path="review" element={<ReviewRedirect />} />
        <Route path="good-questions" element={<Navigate to="/practice?tab=good-questions" replace />} />
        <Route path="cram" element={<Navigate to="/practice?tab=cram" replace />} />
        <Route
          path="*"
          element={
            <EmptyState
              title="页面不存在"
              action={
                <Link className="text-accent" to="/">
                  返回首页
                </Link>
              }
            />
          }
        />
      </Route>
      <Route
        path="/onboarding"
        element={
          <Suspense fallback={<RouteFallback />}>
            <OnboardingPage />
          </Suspense>
        }
      />
      <Route
        path="/settings"
        element={
          <Suspense fallback={<RouteFallback />}>
            <SettingsPage />
          </Suspense>
        }
      />
    </Routes>
    {backgroundLocation && (
      <Routes>
        <Route
          path="/settings"
          element={
            <Suspense fallback={null}>
              <SettingsPage />
            </Suspense>
          }
        />
      </Routes>
    )}
    </OnboardingProvider>
  );
}

/** 启动续接守卫：记录真实学习路径，并在每会话首次打开 / 时按偏好跳转。 */
function StartupRouteGuard() {
  const location = useLocation();
  const navigate = useNavigate();

  useEffect(() => {
    if (location.pathname === "/") {
      const target = resolveStartupRedirectTarget();
      if (target) {
        navigate(target, { replace: true });
      }
      return;
    }
    recordRouteVisit(location.pathname, location.search);
  }, [location.pathname, location.search, navigate]);

  return null;
}

/** /quiz 旧深链：quiz / question 查询参数完整带到练习页出题分区。 */
function QuizRedirect() {
  const [params] = useSearchParams();
  const next = new URLSearchParams({ tab: "quiz" });
  const quiz = params.get("quiz");
  const question = params.get("question");
  if (quiz) next.set("quiz", quiz);
  if (question) next.set("question", question);
  return <Navigate to={`/practice?${next.toString()}`} replace />;
}

/** /review 旧深链：item / subject_id 查询参数完整带到练习页错题分区。 */
function ReviewRedirect() {
  const [params] = useSearchParams();
  const next = new URLSearchParams({ tab: "review" });
  const item = params.get("item");
  const subjectId = params.get("subject_id");
  if (item) next.set("item", item);
  if (subjectId) next.set("subject_id", subjectId);
  return <Navigate to={`/practice?${next.toString()}`} replace />;
}

/** /learn/:lessonId 快捷深链：带 course_id 时直达对应课时，否则回退至课程列表。 */
function LearnLessonRedirect() {
  const { lessonId = "" } = useParams<{ lessonId: string }>();
  const [params] = useSearchParams();
  const courseId = params.get("course_id") || params.get("courseId");
  if (courseId && lessonId) {
    return <Navigate to={`/courses/${encodeURIComponent(courseId)}/lessons/${encodeURIComponent(lessonId)}`} replace />;
  }
  return <Navigate to="/courses" replace />;
}
