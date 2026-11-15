// Domain: 复 - Q1 单词目标 / 分组 / 两阶段会话 / 周测。
import { id, json, request } from "./core";
import type {
  WordAnswerResult, WordGoal, WordPlan, WordRating, WordSession, WordSessionSummary,
} from "../types";

export const wordPlan = (date?: string) =>
  request<WordPlan>(`/words/plan${date ? `?${new URLSearchParams({ date })}` : ""}`);

export const createWordGoal = (body: { book: string; target_per_week: number; start_date?: string; deadline?: string }) =>
  request<WordGoal>("/words/goals", json("POST", body));

export const startWordSession = (body: { goal_id: string; group_index: number }) =>
  request<WordSession>("/words/sessions", json("POST", body));

export const getWordSession = (key: string) => request<WordSession>(`/words/sessions/${id(key)}`);

export const selfCheckWordSession = (key: string, ratings: Record<string, WordRating>) =>
  request<WordSession>(`/words/sessions/${id(key)}/self-check`, json("POST", { ratings }));

export const answerWordQuestion = (key: string, body: { word_id: string; option: string }) =>
  request<WordAnswerResult>(`/words/sessions/${id(key)}/answer`, json("POST", body));

export const finishWordSession = (key: string) =>
  request<WordSessionSummary>(`/words/sessions/${id(key)}/finish`, json("POST"));

/** 周测：由服务端生成（重复调用复用），再用返回会话走同一 answer/finish。 */
export const startWordStageQuiz = (stageId: string) =>
  request<{ id?: string; session_id?: string; session?: WordSession }>(`/words/stages/${id(stageId)}/quiz`, json("POST"));

export const wordPlanApi = {
  wordPlan, createWordGoal, startWordSession, getWordSession,
  selfCheckWordSession, answerWordQuestion, finishWordSession, startWordStageQuiz,
};
