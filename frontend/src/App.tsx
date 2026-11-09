import { Routes, Route, Navigate } from "react-router-dom";
import { Layout } from "./components/Layout";
import { LibraryPage } from "./pages/LibraryPage";
import { PaperAnalysisPage } from "./pages/PaperAnalysisPage";
import { PaperComparePage } from "./pages/PaperComparePage";
import { TodayPage } from "./pages/TodayPage";
import { SubjectsPage } from "./pages/SubjectsPage";
import { SubjectDetailPage } from "./pages/SubjectDetailPage";
import { ChatPage } from "./pages/ChatPage";
import { QuizPage } from "./pages/QuizPage";
import { CoursesPage } from "./pages/CoursesPage";
import { CourseDetailPage } from "./pages/CourseDetailPage";
import { LessonPage } from "./pages/LessonPage";
import { OcrPage } from "./pages/OcrPage";
import { ReviewPage } from "./pages/ReviewPage";
import { GoodQuestionsPage } from "./pages/GoodQuestionsPage";
import { KnowledgePage } from "./pages/KnowledgePage";
import { CramPage } from "./pages/CramPage";
import { EnglishPage } from "./pages/EnglishPage";
import { CardsPage } from "./pages/CardsPage";
import { SettingsPage } from "./pages/SettingsPage";
import { EmptyState } from "./components/EmptyState";
import { Link } from "react-router-dom";
import { PracticePage } from "./pages/PracticePage";
import { ToolsPage } from "./pages/ToolsPage";
export function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<LibraryPage />} />
        <Route path="library" element={<LibraryPage />} />
        <Route path="papers" element={<PaperAnalysisPage />} />
        <Route path="papers/compare" element={<PaperComparePage />} />
        <Route path="practice" element={<PracticePage />} />
        <Route path="tools" element={<ToolsPage />} />
        <Route path="today" element={<TodayPage />} />
        <Route path="subjects" element={<SubjectsPage />} />
        <Route path="subjects/:subjectId" element={<SubjectDetailPage />} />
        <Route path="knowledge" element={<KnowledgePage />} />
        <Route path="courses" element={<CoursesPage />} />
        <Route path="courses/:courseId" element={<CourseDetailPage />} />
        <Route path="courses/:courseId/lessons/:lessonId" element={<LessonPage />} />
        <Route path="english" element={<EnglishPage />} />
        <Route path="words" element={<Navigate to="/english?tab=words" replace />} />
        <Route path="cram" element={<CramPage />} />
        <Route path="chat" element={<ChatPage />} />
        <Route path="quiz" element={<QuizPage />} />
        <Route path="ocr" element={<OcrPage />} />
        <Route path="review" element={<ReviewPage />} />
        <Route path="good-questions" element={<GoodQuestionsPage />} />
        <Route path="cards" element={<CardsPage />} />
        <Route path="settings" element={<SettingsPage />} />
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
  );
}
