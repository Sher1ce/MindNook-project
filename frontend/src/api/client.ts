/**
 * API 客户端 barrel：真实实现已按领域拆分到 ./client/*。
 * 保留既有 `api.xxx(...)` 调用与 `from "../api/client"` 的导入方式。
 */
export * from "./client/core";
export * from "./client/auth";
export * from "./client/courses";
export * from "./client/documents";
export * from "./client/writing";
export * from "./client/papers";
export * from "./client/paperGuide";
export * from "./client/words";
export * from "./client/mistakes";
export * from "./client/learning";
export * from "./client/knowledge";
export * from "./client/quotes";
export * from "./client/chat";
export * from "./client/quiz";
export * from "./client/review";
export * from "./client/misc";
export * from "./client/dataPortability";
export * from "./client/memory";
export * from "./client/wisdom";
export * from "./client/workspace";
export * from "./client/checkin";
export * from "./client/artifacts";
export * from "./client/home";
export * from "./client/wisdomReport";
export * from "./client/automation";

import { coursesApi } from "./client/courses";
import { documentsApi } from "./client/documents";
import { writingApi } from "./client/writing";
import { papersApi } from "./client/papers";
import { paperGuideApi } from "./client/paperGuide";
import { wordsApi } from "./client/words";
import { mistakesApi } from "./client/mistakes";
import { learningApi } from "./client/learning";
import { knowledgeApi } from "./client/knowledge";
import { quotesApi } from "./client/quotes";
import { chatApi } from "./client/chat";
import { quizApi } from "./client/quiz";
import { reviewApi } from "./client/review";
import { miscApi } from "./client/misc";
import { dataPortabilityApi } from "./client/dataPortability";
import { notesApi } from "./client/notes";
import { assistantApi } from "./client/assistant";
import { wordPlanApi } from "./client/wordplan";
import { memoryApi } from "./client/memory";
import { wisdomApi } from "./client/wisdom";
import { workspaceApi } from "./client/workspace";
import { authApi } from "./client/auth";
import { checkinApi } from "./client/checkin";
import { artifactsApi } from "./client/artifacts";
import { homeApi } from "./client/home";
import { wisdomReportApi } from "./client/wisdomReport";
import { automationApi } from "./client/automation";

export const api = {
  ...authApi,
  ...checkinApi,
  ...artifactsApi,
  ...homeApi,
  ...wisdomReportApi,
  ...automationApi,
  ...coursesApi,
  ...documentsApi,
  ...writingApi,
  ...papersApi,
  ...paperGuideApi,
  ...wordsApi,
  ...mistakesApi,
  ...learningApi,
  ...knowledgeApi,
  ...notesApi,
  ...assistantApi,
  ...wordPlanApi,
  ...quotesApi,
  ...chatApi,
  ...quizApi,
  ...reviewApi,
  ...miscApi,
  ...dataPortabilityApi,
  ...memoryApi,
  ...wisdomApi,
  ...workspaceApi,
};
