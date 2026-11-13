import { useCallback, useLayoutEffect, useState } from "react";
import { Routes, Route, Navigate } from "react-router-dom";
import { CommandPalette } from "./components/CommandPalette";
import { useQuickAsk } from "./components/quickAsk/QuickAskContext";
import { Layout } from "./components/Layout";
import { LibraryPage } from "./pages/LibraryPage";
import { PaperAnalysisPage } from "./pages/PaperAnalysisPage";
import { PaperComparePage } from "./pages/PaperComparePage";
import { SubjectsPage } from "./pages/SubjectsPage";
import { SubjectDetailPage } from "./pages/SubjectDetailPage";
import { ChatPage } from "./pages/ChatPage";
import { CoursesPage } from "./pages/CoursesPage";
import { CourseDetailPage } from "./pages/CourseDetailPage";
import { LessonPage } from "./pages/LessonPage";
import { LearningPage } from "./pages/LearningPage";
import { TeachingSessionPage } from "./pages/TeachingSessionPage";
import { OcrPage } from "./pages/OcrPage";
import { KnowledgePage } from "./pages/KnowledgePage";
import KnowledgeHeatmapPage from "./pages/KnowledgeHeatmapPage";
import { EnglishPage } from "./pages/EnglishPage";
import { CardsPage } from "./pages/CardsPage";
import { SettingsPage } from "./pages/SettingsPage";
import { EmptyState } from "./components/EmptyState";
import { Link } from "react-router-dom";
import { PracticePage } from "./pages/PracticePage";
import { ToolsPage } from "./pages/ToolsPage";
import { NotesArchivePage } from "./pages/NotesArchivePage";
import { OnboardingProvider } from "./components/OnboardingGuide";
export function App() {
  const [searchOpen, setSearchOpen] = useState(false);
  const [searchFocus, setSearchFocus] = useState(0);
  const [searchHelp, setSearchHelp] = useState(false);
  const { setOpen: setQuickAskOpen, toggle: toggleQuickAsk } = useQuickAsk();
  const openSearch = useCallback((help = false) => {
    setQuickAskOpen(false);
    setSearchHelp(help);
    setSearchOpen(true);
    setSearchFocus(value => value + 1);
  }, [setQuickAskOpen]);

  // Register before QuickAskProvider's passive effect so search owns Ctrl+K.
  useLayoutEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.isComposing || event.altKey) return;
      const key = event.key.toLowerCase();
      if ((event.ctrlKey || event.metaKey) && (key === "k" || (key === "j" && !event.shiftKey))) {
        event.preventDefault();
        event.stopImmediatePropagation();
        if (event.repeat) return;
        if (key === "k") openSearch();
        else { setSearchOpen(false); toggleQuickAsk(); }
      } else if (key === "?" && !event.ctrlKey && !event.metaKey && !event.repeat) {
        const target = event.target;
        if (target instanceof Element && target.closest('input, textarea, select, [contenteditable]:not([contenteditable="false"]), [role="textbox"]')) return;
        event.preventDefault();
        openSearch(true);
      }
    };
    window.addEventListener("keydown", onKeyDown, true);
    return () => window.removeEventListener("keydown", onKeyDown, true);
  }, [openSearch, toggleQuickAsk]);

  return (
    <OnboardingProvider>
    {searchOpen && <CommandPalette focusRequest={searchFocus} showHelp={searchHelp} onClose={() => setSearchOpen(false)} />}
    <Routes>
      <Route element={<Layout onSearch={openSearch} />}>
        <Route index element={<LibraryPage />} />
        <Route path="library" element={<LibraryPage />} />
        <Route path="papers" element={<PaperAnalysisPage />} />
        <Route path="papers/compare" element={<PaperComparePage />} />
        <Route path="practice" element={<PracticePage />} />
        <Route path="tools" element={<ToolsPage />} />
        <Route path="notes/archive" element={<NotesArchivePage />} />
        <Route path="subjects" element={<SubjectsPage />} />
        <Route path="subjects/:subjectId" element={<SubjectDetailPage />} />
        <Route path="learning/:subjectId" element={<LearningPage />} />
        <Route path="teaching/:sessionId" element={<TeachingSessionPage />} />
        <Route path="knowledge" element={<KnowledgePage />} />
        <Route path="knowledge/heatmap" element={<KnowledgeHeatmapPage />} />
        <Route path="courses" element={<CoursesPage />} />
        <Route path="courses/:courseId" element={<CourseDetailPage />} />
        <Route path="courses/:courseId/lessons/:lessonId" element={<LessonPage />} />
        <Route path="english" element={<EnglishPage />} />
        <Route path="words" element={<Navigate to="/english?tab=words" replace />} />
        <Route path="chat" element={<ChatPage />} />
        <Route path="ocr" element={<OcrPage />} />
        <Route path="cards" element={<CardsPage />} />
        <Route path="settings" element={<SettingsPage />} />
        {/* 旧路径保留可用：统一落到练习页对应 Tab，避免两套入口各写一遍页面。 */}
        <Route path="today" element={<Navigate to="/practice" replace />} />
        <Route path="quiz" element={<Navigate to="/practice?tab=quiz" replace />} />
        <Route path="review" element={<Navigate to="/practice?tab=review" replace />} />
        <Route path="good-questions" element={<Navigate to="/practice?tab=good-questions" replace />} />
        <Route path="cram" element={<Navigate to="/practice?tab=cram" replace />} />
        <Route
          path="*"
          element={
            <EmptyState
              title="页面不存在"
              action={
                <Link className="text-accent" to="/">
                  返回资料库
                </Link>
              }
            />
          }
        />
      </Route>
    </Routes>
    </OnboardingProvider>
  );
}
