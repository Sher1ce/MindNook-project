import type { LessonGuidance, Question, QuizResult } from "../api/types";

export const CONCEPT_SECTION_KEYWORDS = ["核心概念", "概念", "原理", "定义"];
export const EXAMPLE_SECTION_KEYWORDS = ["完整示例", "示例", "例题"];

/** 从讲义 Markdown 提取二级/三级小节标题（跳过代码块），用于无模型调用的定位跳转。 */
export function extractLessonSectionHeadings(markdown: string): string[] {
  const headings: string[] = [];
  let fence = "";
  for (const line of markdown.split(/\r?\n/)) {
    const marker = line.match(/^ {0,3}(`{3,}|~{3,})(.*)$/);
    if (fence) {
      if (marker && marker[1].startsWith(fence[0]) && marker[1].length >= fence.length && !marker[2].trim()) {
        fence = "";
      }
      continue;
    }
    if (marker) {
      fence = marker[1];
      continue;
    }
    const heading = line.match(/^ {0,3}#{2,3}\s+(.+?)\s*#*\s*$/)?.[1]?.trim();
    if (heading) headings.push(heading);
  }
  return headings;
}

export function findMatchingSectionLabel(headings: string[], keywords: string[]): string | null {
  for (const keyword of keywords) {
    const match = headings.find((heading) => heading.includes(keyword));
    if (match) return match;
  }
  return null;
}

export function findSectionHeadingElement(container: HTMLElement | null, sectionLabel: string | null): HTMLElement | null {
  if (!container) return null;
  const headings = Array.from(container.querySelectorAll<HTMLElement>("h2, h3"));
  if (sectionLabel) {
    const exact = headings.find((node) => node.textContent?.trim() === sectionLabel);
    if (exact) return exact;
    const partial = headings.find((node) => node.textContent?.includes(sectionLabel));
    if (partial) return partial;
  }
  return headings[0] ?? container;
}

export function scrollToLessonTarget(element: HTMLElement | null): void {
  if (!element || typeof window === "undefined") return;
  const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
  element.scrollIntoView({ behavior: reduced ? "auto" : "smooth", block: "start" });
  if (!element.hasAttribute("tabindex")) element.setAttribute("tabindex", "-1");
  element.focus({ preventScroll: true });
}

function summarizeStem(stem: string | undefined): string {
  if (!stem) return "";
  const compact = stem.replace(/\s+/g, " ").trim();
  if (!compact) return "";
  return compact.length > 48 ? `${compact.slice(0, 48)}…` : compact;
}

/** 构造面向本节助教的追问草稿；只引用题干与课程名称，不写入证据也不请求剧透答案。 */
export function buildGuidanceTutorPrompt(
  guidance: LessonGuidance,
  question: Question | null,
  _item: QuizResult["results"][number] | null,
  lessonTitle: string,
): string {
  const qRef = question ? `第 ${question.ordinal} 题` : "相关题目";
  const snippet = summarizeStem(question?.stem);
  const stemHint = snippet ? `（「${snippet}」）` : "";
  if (guidance.action === "review_concept") {
    return `针对本节随堂练习${qRef}${stemHint}，我在这类概念判断上容易出错。请先不要只给答案，结合「${lessonTitle}」的核心概念帮我梳理前提条件和易混点。`;
  }
  if (guidance.action === "worked_example") {
    return `针对本节随堂练习${qRef}${stemHint}，请结合「${lessonTitle}」的内容带我分步走一遍同类例题的推导过程（先讲思路和关键条件，不要只给最终结论）。`;
  }
  if (guidance.action === "transfer_practice") {
    return `我已经独立完成了本节随堂练习${qRef}${stemHint}。请结合「${lessonTitle}」出一道换个情境的迁移思考题考考我，先不要给出答案，等我作答后再点拨。`;
  }
  return "";
}

export function lessonActionCopy({
  completed,
  score,
  needsReview,
  hasQuiz,
}: {
  completed: boolean;
  score: number | null;
  needsReview: boolean;
  hasQuiz: boolean;
}): { title: string; hint: string } {
  if (completed) {
    return { title: "本节课已完成", hint: "可以再生成一套练习复习，或继续下一课。" };
  }
  if (score !== null) {
    return {
      title: `练习得分 ${score} 分`,
      hint: score < 60 ? "得分低于 60，标记完成后将记为需复习；建议再练一套。" : "可以标记本节课完成；之后仍可回来复习。",
    };
  }
  if (needsReview) {
    return { title: "这节课需要复习", hint: "建议重读内容并再练一套，完成后标记完成。" };
  }
  return {
    title: hasQuiz ? "完成随堂练习" : "随堂练习与完成",
    hint: "读完可生成 3–5 道练习题。自主完成仅记录学习进度。",
  };
}
