import { ArrowRight, BookOpen, Compass, LockKeyhole, MessageCircleQuestion, Sparkles } from "lucide-react";
import type { LessonGuidance, Question, QuizResult } from "../api/types";
import { buildGuidanceTutorPrompt } from "../utils/lessonGuidance";
import { EXAM_ASK_LOCK_TEXT } from "./exam/ExamMode";
import { Button } from "./Button";
import { VariantPractice } from "./VariantPractice";

export interface LessonGuidanceContext {
  lessonTitle: string;
  conceptSectionLabel: string | null;
  exampleSectionLabel: string | null;
  hasPilotBoard: boolean;
  hasNextLesson: boolean;
  examLocked: boolean;
  onNavigateSection: (sectionLabel: string | null) => void;
  onAskTutor: (prompt: string) => void;
  onNavigateTransferBoard: () => void;
  onContinueNext: () => void;
  onFocusQuestion: (questionId: string) => void;
}

export function LessonGuidanceCard({
  guidance,
  quizId,
  questions,
  results,
  context,
}: {
  guidance: LessonGuidance;
  quizId: string;
  questions: Question[];
  results: QuizResult["results"];
  context: LessonGuidanceContext;
}) {
  const targetQuestion = guidance.question_id
    ? questions.find((question) => question.id === guidance.question_id) ?? null
    : null;
  const targetResult = guidance.question_id
    ? results.find((entry) => entry.question_id === guidance.question_id) ?? null
    : null;
  const qLabel = targetQuestion ? `第 ${targetQuestion.ordinal} 题` : "本题";
  const tutorPrompt = buildGuidanceTutorPrompt(guidance, targetQuestion, targetResult, context.lessonTitle);

  if (guidance.action === "review_concept") {
    const targetSection = context.conceptSectionLabel;
    return (
      <div
        role="region"
        aria-label="学习建议"
        data-lesson-guidance="review_concept"
        className="mt-3 flex flex-col gap-3 rounded-row border border-line bg-surface px-4 py-3 sm:flex-row sm:items-center sm:justify-between"
      >
        <div className="min-w-0">
          <p className="flex items-center gap-1.5 text-sm font-medium text-text">
            <BookOpen size={15} className="shrink-0 text-accent" aria-hidden="true" />
            <span>建议先回看核心概念</span>
          </p>
          <p className="mt-0.5 text-[13px] leading-5 text-muted">
            {targetSection
              ? `先回到「${targetSection}」核对定义与适用条件，再对照${qLabel}解析。`
              : `先回到本节讲义梳理前提条件，再对照${qLabel}解析。`}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button onClick={() => context.onNavigateSection(targetSection)}>
            {targetSection ? `回到「${targetSection}」` : "回到本节讲义"}
          </Button>
          {targetQuestion && (
            <Button variant="secondary" onClick={() => context.onFocusQuestion(targetQuestion.id)}>
              定位{qLabel}
            </Button>
          )}
          <Button
            variant="ghost"
            disabled={context.examLocked}
            title={context.examLocked ? EXAM_ASK_LOCK_TEXT : undefined}
            onClick={() => context.onAskTutor(tutorPrompt)}
          >
            {context.examLocked ? <LockKeyhole size={14} aria-hidden="true" /> : <MessageCircleQuestion size={14} aria-hidden="true" />}
            {context.examLocked ? EXAM_ASK_LOCK_TEXT : "问助教概念"}
          </Button>
        </div>
      </div>
    );
  }

  if (guidance.action === "worked_example") {
    const assisted = Boolean(targetResult?.correct);
    return (
      <div
        role="region"
        aria-label="学习建议"
        data-lesson-guidance="worked_example"
        className="mt-3 flex flex-col gap-3 rounded-row border border-line bg-surface px-4 py-3 sm:flex-row sm:items-center sm:justify-between"
      >
        <div className="min-w-0">
          <p className="flex items-center gap-1.5 text-sm font-medium text-text">
            <Sparkles size={15} className="shrink-0 text-accent" aria-hidden="true" />
            <span>建议结合例题走一遍步骤</span>
          </p>
          <p className="mt-0.5 text-[13px] leading-5 text-muted">
            {assisted
              ? `${qLabel}借助了提示或猜测，用同类例题顺一遍推导会更稳。`
              : `${qLabel}还没有答对，可以请本节助教带做一道同类例题。`}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button
            disabled={context.examLocked}
            title={context.examLocked ? EXAM_ASK_LOCK_TEXT : undefined}
            onClick={() => context.onAskTutor(tutorPrompt)}
          >
            {context.examLocked ? <LockKeyhole size={14} aria-hidden="true" /> : <MessageCircleQuestion size={14} aria-hidden="true" />}
            {context.examLocked ? EXAM_ASK_LOCK_TEXT : "请助教带做例题"}
          </Button>
          {context.exampleSectionLabel && (
            <Button variant="secondary" onClick={() => context.onNavigateSection(context.exampleSectionLabel)}>
              看「{context.exampleSectionLabel}」
            </Button>
          )}
          {targetQuestion && (
            <Button variant="ghost" onClick={() => context.onFocusQuestion(targetQuestion.id)}>
              定位{qLabel}
            </Button>
          )}
        </div>
      </div>
    );
  }

  if (guidance.action === "transfer_practice") {
    return (
      <div
        role="region"
        aria-label="学习建议"
        data-lesson-guidance="transfer_practice"
        className="mt-3 space-y-3 rounded-row border border-line bg-surface px-4 py-3"
      >
        <div className="min-w-0">
          <p className="flex items-center gap-1.5 text-sm font-medium text-text">
            <Compass size={15} className="shrink-0 text-accent" aria-hidden="true" />
            <span>基础已过关，可试一道迁移题</span>
          </p>
          <p className="mt-0.5 text-[13px] leading-5 text-muted">
            {context.hasPilotBoard
              ? "可以直接到交互迁移画板换条件独立验算。"
              : `已独立答对${qLabel}等全部题目，可以再做一道换情境的题。`}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {context.hasPilotBoard ? (
            <Button onClick={context.onNavigateTransferBoard}>
              前往交互迁移练习<ArrowRight size={14} aria-hidden="true" />
            </Button>
          ) : targetQuestion && !context.examLocked ? null : (
            <Button
              disabled={context.examLocked}
              title={context.examLocked ? EXAM_ASK_LOCK_TEXT : undefined}
              onClick={() => context.onAskTutor(tutorPrompt)}
            >
              {context.examLocked ? <LockKeyhole size={14} aria-hidden="true" /> : <MessageCircleQuestion size={14} aria-hidden="true" />}
              {context.examLocked ? EXAM_ASK_LOCK_TEXT : "请助教出迁移题"}
            </Button>
          )}
          {targetQuestion && (
            <Button variant="ghost" onClick={() => context.onFocusQuestion(targetQuestion.id)}>
              回顾{qLabel}
            </Button>
          )}
        </div>
        {!context.hasPilotBoard && targetQuestion && !context.examLocked && (
          <VariantPractice quizId={quizId} questionId={targetQuestion.id} transfer />
        )}
      </div>
    );
  }

  if (guidance.action === "continue") {
    return (
      <div
        role="region"
        aria-label="学习建议"
        data-lesson-guidance="continue"
        className="mt-3 flex flex-col gap-3 rounded-row border border-line bg-surface px-4 py-3 sm:flex-row sm:items-center sm:justify-between"
      >
        <div className="min-w-0">
          <p className="text-sm font-medium text-text">本节练习已稳妥过关</p>
          <p className="mt-0.5 text-[13px] leading-5 text-muted">
            {context.hasNextLesson ? "本节课已完成且独立作答全对，可以继续下一课。" : "本节课已完成且独立作答全对，可返回课程总览。"}
          </p>
        </div>
        <Button onClick={context.onContinueNext}>
          {context.hasNextLesson ? "前往下一课" : "返回课程总览"}<ArrowRight size={14} aria-hidden="true" />
        </Button>
      </div>
    );
  }

  return null;
}
