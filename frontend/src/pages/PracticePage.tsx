import { PageHeader } from "../components/PageHeader";
import { PageTabs } from "../components/PageTabs";
import { TodayPage } from "./TodayPage";
import { QuizPage } from "./QuizPage";
import { ReviewPage } from "./ReviewPage";
import { GoodQuestionsPage } from "./GoodQuestionsPage";
import { CramPage } from "./CramPage";
import { LearningSuggestionCard } from "../components/LearningSuggestionCard";

export function PracticePage() {
  return <>
    <PageHeader title="练习" description="从今日任务开始，用自测和复习巩固所学" />
    <PageTabs id="practice" label="练习分区" tabs={[
      { value: "today", label: "今日任务", content: <><LearningSuggestionCard /><TodayPage embedded /></> },
      { value: "quiz", label: "自测", content: <QuizPage embedded /> },
      { value: "review", label: "错题本", content: <ReviewPage embedded /> },
      { value: "good-questions", label: "好题库", content: <GoodQuestionsPage embedded /> },
      { value: "cram", label: "考试救急", content: <CramPage embedded /> },
    ]} />
  </>;
}
