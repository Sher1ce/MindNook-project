import clsx from "clsx";
import { MarkdownAnswer } from "../MarkdownAnswer";

export type CardTextTier = "short" | "medium" | "long";

export interface CardTextMeta {
  tier: CardTextTier;
  plainSummary: string;
}

/**
 * Classify card text length and block complexity so short prompts get crisp emphasis
 * while long explanations, formulas, and code blocks stay compact and scannable.
 */
export function classifyCardText(raw: string): CardTextMeta {
  const normalized = raw.trim();
  const hasBlockSyntax =
    /```|~~~|\$\$|\\\[|^#{1,6}\s|^[-*+]\s|^\d+\.\s|^\|.+\|/m.test(normalized) ||
    normalized.includes("\n\n");
  const plain = normalized
    .replace(/```[\s\S]*?```/g, " [代码] ")
    .replace(/\$\$[\s\S]*?\$\$/g, " [公式] ")
    .replace(/\\\[[\s\S]*?\\\]/g, " [公式] ")
    .replace(/[`*_>#]/g, "")
    .replace(/\s+/g, " ")
    .trim();

  const summarySource = plain || normalized;
  const plainSummary = summarySource.length > 56 ? `${summarySource.slice(0, 56)}…` : summarySource;

  if (hasBlockSyntax || plain.length > 110 || normalized.split(/\r?\n/).length > 3) {
    return { tier: "long", plainSummary };
  }
  if (plain.length > 42 || /\$[^$]+\$|\\\(|\\`/.test(normalized)) {
    return { tier: "medium", plainSummary };
  }
  return { tier: "short", plainSummary };
}

export function CardRichContent({
  content,
  side,
  tier,
}: {
  content: string;
  side: "front" | "back";
  tier: CardTextTier;
}) {
  const typographyClass =
    side === "front"
      ? tier === "short"
        ? "text-[16px] sm:text-[17px] font-semibold leading-[1.55] tracking-[-0.01em] text-text"
        : tier === "medium"
          ? "text-[15px] font-medium leading-[1.65] text-text"
          : "text-[14px] font-normal leading-[1.7] text-text"
      : tier === "short"
        ? "text-[15px] font-medium leading-[1.7] text-text"
        : "text-[14px] font-normal leading-[1.75] text-text";

  return (
    <div className={clsx("study-card-markdown", typographyClass)}>
      <MarkdownAnswer content={content} />
    </div>
  );
}
