import type { Document, KnowledgePoint } from "../api/types";

/**
 * 资料详情页的体检与内容切分（纯函数，便于断言）。
 * 清洗统计来自后端 clean_stats（决策 §19/Q4）；老库没有该字段时返回 null，页面按「未启用」占位。
 */

/** 后端 text_clean 落库的 clean_stats 结构（字段可能缺席）。 */
export interface CleanStats {
  removed_emoji?: number;
  removed_decor?: number;
  removed_headers?: number;
  unknown_glyphs?: number;
  chars_before?: number;
  chars_after?: number;
  unknown_positions?: { page?: number; line?: number; column?: number; glyph?: string }[];
}

/** 未识别字形超过这个数就算「OCR 不确定多」（决策 §20）。 */
export const OCR_UNCERTAIN_LIMIT = 20;
/** 内容区默认展开的段落数，其余折叠。 */
export const DEFAULT_VISIBLE_BLOCKS = 8;

export const UNKNOWN_MARK = "⟦?⟧";

export type HealthLevel = "ok" | "warn" | "bad";

export interface HealthItem {
  key: string;
  label: string;
  level: HealthLevel;
  detail: string;
}

export interface CleanSummary {
  emoji: number;
  decor: number;
  headers: number;
  glyphs: number;
  charsBefore: number;
  charsAfter: number;
  /** 被去掉的字符总数（前后字数差 + 装饰符号数在语义上不重复，这里只给字数差）。 */
  removedChars: number;
  positions: { page: number | null; line: number | null; column: number | null; glyph: string }[];
}

const int = (value: unknown): number => (typeof value === "number" && Number.isFinite(value) ? Math.max(0, Math.round(value)) : 0);

/** 把后端 stats 收敛成页面要用的形状；没有 stats 时返回 null。 */
export function cleanSummary(stats?: CleanStats | null): CleanSummary | null {
  if (!stats || typeof stats !== "object") return null;
  const before = int(stats.chars_before);
  const after = int(stats.chars_after);
  return {
    emoji: int(stats.removed_emoji),
    decor: int(stats.removed_decor),
    headers: int(stats.removed_headers),
    glyphs: int(stats.unknown_glyphs),
    charsBefore: before,
    charsAfter: after,
    removedChars: Math.max(0, before - after),
    positions: (stats.unknown_positions ?? []).map((position) => ({
      page: typeof position.page === "number" ? position.page : null,
      line: typeof position.line === "number" ? position.line : null,
      column: typeof position.column === "number" ? position.column : null,
      glyph: typeof position.glyph === "string" ? position.glyph : UNKNOWN_MARK,
    })),
  };
}

/** 知识点里引用到这份资料的条数（用于「未关联知识点」判断）。 */
export function linkedKnowledgePoints(points: KnowledgePoint[], documentId: string): KnowledgePoint[] {
  return points.filter((point) => (point.document_ids ?? []).includes(documentId));
}

/**
 * 体检结论：只列「需要动手」的异常；全部正常时返回空数组，由页面给正向空态。
 * duplicate / no-kp 由页面用现有列表接口推导后传入，避免这里偷偷发请求。
 */
export function healthItems(
  doc: Document,
  options: { clean: CleanSummary | null; linkedPoints: number; duplicate: boolean },
): HealthItem[] {
  const items: HealthItem[] = [];
  if (doc.status === "failed") {
    items.push({ key: "failed", label: "解析失败", level: "bad", detail: doc.error?.trim() || "解析未完成，需要重新解析。" });
  }
  if (doc.status === "processing") {
    items.push({ key: "processing", label: "正在处理", level: "warn", detail: "解析进行中，完成后才能检索与生成。" });
  }
  if (options.clean && options.clean.glyphs > OCR_UNCERTAIN_LIMIT) {
    items.push({
      key: "ocr", label: "OCR 不确定较多", level: "warn",
      detail: `${options.clean.glyphs} 处未识别字形（阈值 ${OCR_UNCERTAIN_LIMIT}），建议对照原文整理后重新导入。`,
    });
  }
  if (doc.stale) {
    items.push({ key: "stale", label: "索引已过期", level: "warn", detail: "内容更新后索引未重建，检索会命中旧片段。" });
  }
  if (doc.chunk_count === 0) {
    items.push({ key: "empty", label: "没有可用片段", level: "bad", detail: "未生成任何检索片段，问答与复习都用不到这份资料。" });
  }
  if (options.duplicate) {
    items.push({ key: "duplicate", label: "疑似重复", level: "warn", detail: "同科目标题主干相同（按标题近似判断），可能与另一份资料重复。" });
  }
  if (options.linkedPoints === 0) {
    items.push({ key: "no-kp", label: "未关联知识点", level: "warn", detail: "没有知识点引用它，学习计划与复习不会用到；可手动关联。" });
  }
  if (doc.needs_confirmation || doc.classification?.needs_confirmation) {
    items.push({ key: "classify", label: "归类待确认", level: "warn", detail: "AI 归类置信度低，学科/讲次需要你确认。" });
  }
  return items;
}

/** 段落切分：按空行切 Markdown/纯文本块，丢掉空白块。 */
export function splitBlocks(text: string): string[] {
  return (text ?? "")
    .split(/\r?\n\s*\r?\n/)
    .map((block) => block.trim())
    .filter(Boolean);
}

/** 原文高亮：把 ⟦?⟧ 切成可渲染片段。 */
export function highlightUnknown(text: string): { text: string; unknown: boolean }[] {
  const source = text ?? "";
  if (!source.includes(UNKNOWN_MARK)) return source ? [{ text: source, unknown: false }] : [];
  const parts: { text: string; unknown: boolean }[] = [];
  let rest = source;
  while (rest) {
    const index = rest.indexOf(UNKNOWN_MARK);
    if (index < 0) { parts.push({ text: rest, unknown: false }); break; }
    if (index > 0) parts.push({ text: rest.slice(0, index), unknown: false });
    parts.push({ text: UNKNOWN_MARK, unknown: true });
    rest = rest.slice(index + UNKNOWN_MARK.length);
  }
  return parts;
}

/** 默认标签页：有净化正文看净化，没有就看原文（不让用户先撞一个空占位）。 */
export function initialTab(hasClean: boolean): "clean" | "raw" {
  return hasClean ? "clean" : "raw";
}

/** 首屏展示的段落范围与「还有多少」。 */
export function visibleBlocks(blocks: string[], visible: number): { shown: string[]; remaining: number } {
  const count = Math.max(1, visible);
  return { shown: blocks.slice(0, count), remaining: Math.max(0, blocks.length - count) };
}
