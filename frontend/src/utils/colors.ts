import type { CSSProperties } from "react";

export const subjectColors = ["blue", "purple", "teal", "ochre", "rose", "slate"] as const;

const paletteStorageKey = "study-agent.subject-palette.v1";
function readSubjectIds(): string[] {
  try {
    const value: unknown = JSON.parse(localStorage.getItem(paletteStorageKey) ?? "[]");
    return Array.isArray(value) ? [...new Set(value.filter((id): id is string => typeof id === "string" && id.length > 0))] : [];
  } catch {
    return [];
  }
}
const subjectIds = readSubjectIds();

// Append to a persistent index so filtering, renaming and deletion keep existing colors.
// The first six subjects use distinct tokens before the palette repeats.
export function registerSubjectColors(subjects: { id: string; created_at: string }[]): void {
  const ordered = [...subjects].sort((left, right) => left.created_at.localeCompare(right.created_at) || left.id.localeCompare(right.id));
  for (const subject of ordered) {
    if (!subjectIds.includes(subject.id)) subjectIds.push(subject.id);
  }
  try {
    localStorage.setItem(paletteStorageKey, JSON.stringify(subjectIds));
  } catch {
    // The in-memory index still keeps colors stable when storage is unavailable.
  }
}

export function subjectColor(subjectId: string | null | undefined): string {
  if (!subjectId) return "var(--muted)";
  if (!subjectIds.includes(subjectId)) registerSubjectColors([{ id: subjectId, created_at: "" }]);
  return `var(--subject-${subjectColors[subjectIds.indexOf(subjectId) % subjectColors.length]})`;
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
