// API 客户端：quiz 域。由 ../client（barrel）统一导出，勿从页面直接引用本文件。
import { id, json, request } from "./core";
import type { EvidenceContext, QuestionType, QuestionVariant, Quiz, QuizResult, QuizSummary } from "../types";

export const quizApi = {
  generateQuiz: (document_ids: string[], count: number, types: QuestionType[], difficulty: "easy" | "medium" | "hard") =>
    request<Quiz>("/quizzes/generate", json("POST", { document_ids, count, types, difficulty })),
  quizzes: (subjectId?: string) => request<QuizSummary[]>(subjectId ? `/quizzes?subject_id=${id(subjectId)}` : "/quizzes"),
  quiz: (key: string, signal?: AbortSignal) => request<Quiz>(`/quizzes/${id(key)}`, { signal }),
  submitQuiz: (key: string, answers: ({ question_id: string; answer: string } & EvidenceContext)[], source: "quiz" | "variant" = "quiz") =>
    request<QuizResult>(`/quizzes/${id(key)}/submit`, json("POST", { answers, source })),
  generateVariant: (quizId: string, questionId: string) =>
    request<QuestionVariant>(`/quizzes/${id(quizId)}/questions/${id(questionId)}/variant`, json("POST")),
  correctQuizAnswer: (key: string, questionId: string, answer: string, reason?: string) =>
    request<Partial<QuizResult["results"][number]>>(`/quizzes/${id(key)}/questions/${id(questionId)}/answer-correction`, json("POST", { answer, reason })),
};
