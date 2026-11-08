import type { UserWord, WordEntry, WordExample } from "../api/types";

/** 后端并行开发期间字段可能缺失；统一裁剪并限制为最多 2 条例句。 */
export function normalizeWordExamples(value: unknown): WordExample[] {
  if (!Array.isArray(value)) return [];
  return value.flatMap((item): WordExample[] => {
    if (!item || typeof item !== "object" || Array.isArray(item)) return [];
    const record = item as Record<string, unknown>;
    const en = typeof record.en === "string" ? record.en.trim() : "";
    const zh = typeof record.zh === "string" ? record.zh.trim() : "";
    if (!en || !zh) return [];
    const source = record.source === "dictionary" || record.source === "llm" ? record.source : undefined;
    return [source ? { en, zh, source } : { en, zh }];
  }).slice(0, 2);
}

const text = (value: unknown) => (typeof value === "string" ? value : "");

export function normalizeWordEntry(entry: WordEntry): WordEntry {
  return {
    ...entry,
    phonetic: text(entry.phonetic),
    phonetic_uk: text(entry.phonetic_uk),
    phonetic_us: text(entry.phonetic_us),
    examples: normalizeWordExamples(entry.examples),
  };
}

export function normalizeUserWord(entry: UserWord): UserWord {
  return {
    ...entry,
    phonetic: text(entry.phonetic),
    phonetic_uk: text(entry.phonetic_uk),
    phonetic_us: text(entry.phonetic_us),
    examples: normalizeWordExamples(entry.examples),
  };
}
