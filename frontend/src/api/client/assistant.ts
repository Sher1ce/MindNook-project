// Domain: shared - Q9 全局学习助手（只读问答 + 主动提醒 + 开关）。
import { json, request } from "./core";
import type { AssistantAnchors, AssistantAnswer, AssistantHints, AssistantSettings, AssistantSurface } from "../types";

export const askAssistant = (body: { surface: AssistantSurface; anchors?: AssistantAnchors; question: string }) =>
  request<AssistantAnswer>("/ai/assistant/ask", json("POST", { surface: body.surface, anchors: body.anchors ?? {}, question: body.question }));

export const assistantHints = () => request<AssistantHints>("/ai/assistant/hints");

export const assistantSettings = () => request<AssistantSettings>("/ai/assistant/settings");

/** 后端是 PUT（不是 PATCH），整对象提交。 */
export const saveAssistantSettings = (body: AssistantSettings) =>
  request<AssistantSettings>("/ai/assistant/settings", { ...json("PUT", body) });

export const assistantApi = { askAssistant, assistantHints, assistantSettings, saveAssistantSettings };
