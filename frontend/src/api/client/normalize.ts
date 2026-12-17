import type { RetrievalSnapshot, RetrievalSourceItem, RetrievalSourceStatus } from "../types";

export function asRecord(value: unknown): Record<string, unknown> | null {
  return value && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : null;
}

export function textValue(value: unknown): string | null {
  return typeof value === "string" && value.trim() ? value : null;
}

export function numberValue(value: unknown): number | null {
  const number = typeof value === "number" ? value : typeof value === "string" ? Number(value) : Number.NaN;
  return Number.isFinite(number) ? number : null;
}

export function booleanValue(value: unknown): boolean | null {
  return typeof value === "boolean" ? value : null;
}

export function stringList(value: unknown): string[] | undefined {
  if (!Array.isArray(value)) return undefined;
  return value.filter((item): item is string => typeof item === "string" && item.trim().length > 0);
}

const VALID_RETRIEVAL_STATUS = new Set<RetrievalSourceStatus>(["cited", "used", "searched"]);

export function normalizeRetrievalSnapshot(value: unknown): RetrievalSnapshot | undefined {
  const rec = asRecord(value);
  if (!rec) return undefined;
  const rawItems = Array.isArray(rec.items) ? rec.items : [];
  const items: RetrievalSourceItem[] = [];
  for (const entry of rawItems) {
    const row = asRecord(entry);
    if (!row) continue;
    const rawId = row.id ?? row.document_id;
    if (typeof rawId !== "string" && typeof rawId !== "number") continue;
    const id = typeof rawId === "string" ? rawId.trim() : rawId;
    if (id === "") continue;
    const rawStatus = typeof row.status === "string" ? row.status : "used";
    const status: RetrievalSourceStatus = VALID_RETRIEVAL_STATUS.has(rawStatus as RetrievalSourceStatus)
      ? (rawStatus as RetrievalSourceStatus)
      : "used";
    const title = textValue(row.title) ?? textValue(row.document_title) ?? "未命名资料";
    const page = numberValue(row.page);
    items.push({
      id,
      source_type: textValue(row.source_type) ?? undefined,
      title,
      page: page !== null && page > 0 ? Math.floor(page) : null,
      chunk_id: textValue(row.chunk_id) ?? null,
      status,
      locator: textValue(row.locator) ?? null,
      quote: textValue(row.quote) ?? null,
    });
  }
  const rounds = numberValue(rec.rounds);
  return {
    mode: textValue(rec.mode) ?? undefined,
    rounds: rounds !== null && rounds >= 0 ? Math.floor(rounds) : undefined,
    expanded: rec.expanded === true,
    reason: textValue(rec.reason) ?? null,
    items,
  };
}
