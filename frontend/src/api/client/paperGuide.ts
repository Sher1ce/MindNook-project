// API 客户端：F1 论文四阶段导读。由 ../client（barrel）统一导出，勿从页面直接引用本文件。
import { id, request } from "./core";
import { paperRequest } from "./papers";
import type { GuideAnswerResult, GuideRevealResult, PaperGuide } from "../types";

export const paperGuideApi = {
  /** 生成导读（幂等：已生成则直接复用）。生成可能耗时，沿用论文域的超时包装。 */
  createPaperGuide: (analysisKey: string) =>
    paperRequest<PaperGuide>(`/papers/${id(analysisKey)}/guide`, {}, 120000),
  /** 读取导读；404 时 detail 区分“尚未生成”（可生成）与“开关关闭/资源不存在”（入口隐藏）。 */
  paperGuide: (analysisKey: string) =>
    request<PaperGuide>(`/papers/${id(analysisKey)}/guide`),
  /** 提交检查点答案：答对推进到下一阶段，答错返回误解解释与重讲建议；
   *  判分响应不含答案/解析，答案需显式调 paperGuideReveal 才返回。 */
  answerGuideCheckpoint: (analysisKey: string, stage: number, answer: string) =>
    paperRequest<GuideAnswerResult>(`/papers/${id(analysisKey)}/guide/${stage}/answer`, { answer }, 60000),
  /** 显式揭示当前阶段检查点的答案与解析（未作答/未解锁 → 422）。 */
  paperGuideReveal: (analysisKey: string, stage: number) =>
    paperRequest<GuideRevealResult>(`/papers/${id(analysisKey)}/guide/${stage}/reveal`, {}, 60000),
};
