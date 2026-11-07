import type { PaperAnalysis } from "../api/types";

export const paperSections = [
  ["research_question", "研究问题"],
  ["methods", "方法"],
  ["data_and_experiments", "数据与实验"],
  ["main_findings", "主要结论"],
  ["limitations", "局限性"],
  ["reproducibility", "可复现要点"],
] as const;

export function paperSourceLink(url: string): string | undefined {
  if (/^https?:\/\//i.test(url) || /^\/api\/documents\/[\w-]+\/raw$/.test(url)) return url;
  return undefined;
}

export function paperNote(paper: PaperAnalysis): string {
  const content = paper.analysis;
  const source = paperSourceLink(paper.source_url);
  const lines = [`# 论文分析：${paper.title}`, "", source ? `原文链接：${source}` : "原文链接不可用",
    "", ...paper.warnings.map(warning => `提示：${warning}`)];
  for (const [key, title] of paperSections) {
    const value = content[key];
    lines.push("", `## ${title}`, "", Array.isArray(value) ? value.map(item => `- ${item}`).join("\n") : value);
  }
  lines.push("", "## 术语表", "", content.glossary.length
    ? content.glossary.map(item => `- ${item.term}：${item.explanation}`).join("\n") : "原文未提供可解释的术语。");
  lines.push("", "## 关键公式解释", "", content.key_formulas.length
    ? content.key_formulas.map(item => `$$\n${item.formula}\n$$\n\n${item.explanation}\n\n符号说明：${item.variables}`).join("\n\n")
    : "原文未提供可提取的关键公式。");
  return lines.join("\n");
}
