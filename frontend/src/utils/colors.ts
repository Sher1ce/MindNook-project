import type { CSSProperties } from "react";

export const subjectColors = ["blue", "purple", "teal", "ochre", "rose", "slate"] as const;

// Hash the persistent subject ID so sorting, filtering and reloads keep its color.
// Modulo reuses the same six tokens for any number of subjects.
export function subjectColor(subjectId: string | null | undefined): string {
  if (!subjectId) return "var(--muted)";
  let hash = 0;
  for (const character of subjectId) hash = (Math.imul(hash, 31) + character.codePointAt(0)!) >>> 0;
  return `var(--subject-${subjectColors[hash % subjectColors.length]})`;
}

export function subjectStyle(subjectId: string | null | undefined): CSSProperties {
  return { "--subject-color": subjectColor(subjectId) } as CSSProperties;
}

export function masteryTone(value: number): "negative" | "warning" | "positive" {
  if (value < 40) return "negative";
  if (value < 70) return "warning";
  return "positive";
}

// Cram priority is a 0–100 score. Higher scores need attention sooner.
export function priorityTone(value: number): "negative" | "warning" | "positive" {
  if (value >= 70) return "negative";
  if (value >= 40) return "warning";
  return "positive";
}
