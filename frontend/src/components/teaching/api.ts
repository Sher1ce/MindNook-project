import { request } from "../../api/client";

export type Data = Record<string, unknown>;
export const record = (value: unknown): Data => value && typeof value === "object" && !Array.isArray(value) ? value as Data : {};
export const text = (value: unknown): string => typeof value === "string" ? value : typeof value === "number" ? String(value) : "";
export const level = (value: unknown): number => Math.min(3, Math.max(0, Math.floor(Number(value) || 0)));

export const PHASES = [
  { id: "diagnosis", label: "诊断", aliases: ["diagnose", "diagnostic"] },
  { id: "explanation", label: "讲解", aliases: ["explain", "teaching", "teach", "lecture"] },
  { id: "checkpoint", label: "检查", aliases: ["check", "checking"] },
  { id: "practice", label: "练习", aliases: [] },
  { id: "correction", label: "纠错", aliases: ["remediation", "remedy", "error", "error_correction", "error_remedy"] },
  { id: "variant", label: "变式", aliases: ["transfer", "variation"] },
  { id: "summary", label: "归纳", aliases: ["summarize", "induction", "consolidation"] },
  { id: "retest", label: "复测", aliases: ["retention", "delayed_test"] },
] as const;
export const phaseIndex = (value: string) => PHASES.findIndex(p => p.id === value || p.label === value || (p.aliases as readonly string[]).includes(value));
export const phaseLabel = (value: string) => PHASES[phaseIndex(value)]?.label ?? (value || "等待阶段");
export const isFinished = (value: unknown) => ["finished", "completed", "complete", "done", "ended"].includes(text(value));

export interface TeachingQuestion { id: string; stem: string; type: string; options?: unknown }
export interface TeachingTurn { role: string; kind: string; payload: unknown; created_at: string }
export interface Hint { level: number; content: string }
export type Verdict = "independent" | "dependent" | "wrong" | "unknown";
export interface Feedback { verdict: Verdict; firstError: string; message: string }
export interface TeachingContext { subjectId: string; blockId: string; title: string; since: string }

export function question(value: unknown): TeachingQuestion | null {
  const q = record(value);
  const stem = text(q.stem ?? q.text ?? q.prompt);
  if (!stem.trim()) return null;
  const options = q.options && !Array.isArray(q.options) && typeof q.options === "object"
    ? Object.entries(record(q.options)).map(([key, value]) => ({ key, text: text(value) || text(record(value).text ?? record(value).label) })) : q.options;
  return { id: text(q.id ?? q.question_id) || stem, stem, type: text(q.type) || "short_answer", options };
}

export function verdict(value: unknown): Verdict {
  const name = text(value).toLowerCase();
  if (["independent_correct", "independent", "correct", "独立正确"].includes(name)) return "independent";
  if (["hint_dependent", "hinted_correct", "correct_with_hint", "hint_dependent_correct", "assisted_correct", "dependent", "提示依赖"].includes(name)) return "dependent";
  if (["wrong", "incorrect", "error", "错误"].includes(name)) return "wrong";
  return "unknown";
}

export function feedback(value: unknown): Feedback {
  const data = record(value), f = record(data.feedback);
  return { verdict: verdict(data.verdict), firstError: text(f.first_error_step), message: text(f.message ?? f.feedback ?? (f.hint_level === 0 ? f.hint : undefined) ?? (typeof data.feedback === "string" ? data.feedback : "")) };
}

export function hints(value: unknown): Hint[] {
  const data = record(value), f = record(data.feedback);
  const source = Object.keys(f).length ? f : data;
  const raw = source.hints;
  const items: Hint[] = Array.isArray(raw) ? raw.flatMap((item, index) => {
    const entry = record(item), content = text(entry.hint ?? entry.content ?? item);
    return content ? [{ level: level(entry.hint_level ?? entry.level ?? index + 1) || 1, content }] : [];
  }) : [];
  const content = text(source.hint);
  if (content && (source.hint_level == null || level(source.hint_level) > 0)) items.push({ level: level(source.hint_level) || 1, content });
  return items;
}

export function mergeHints(previous: Hint[], incoming: Hint[]): Hint[] {
  const all = new Map(previous.map(h => [h.level, h]));
  incoming.forEach(h => all.set(h.level, h));
  return [...all.values()].sort((a, b) => a.level - b.level);
}

export function turns(value: unknown): TeachingTurn[] {
  return Array.isArray(value) ? value.map(item => {
    const t = record(item);
    return { role: text(t.role), kind: text(t.kind), payload: t.payload, created_at: text(t.created_at) };
  }) : [];
}

/** Only public display fields are read; arbitrary turn payloads may contain grading internals. */
export function turnContent(turn: TeachingTurn): string {
  if (typeof turn.payload === "string") return turn.payload;
  const p = record(turn.payload);
  const q = question(p.question ?? p.next_question ?? p);
  const result = verdict(p.verdict);
  const verdictText = result === "independent" ? "独立正确" : result === "dependent" ? "提示依赖" : result === "wrong" ? "回答错误" : "判定待确认";
  return text(p.answer) || q?.stem || text(p.text ?? p.content ?? p.message ?? p.lecture_md)
    || text(record(p.feedback).hint ?? p.hint) || text(record(p.feedback).first_error_step)
    || (turn.kind === "reveal" ? "已查看解析" : p.verdict ? verdictText : "");
}

const root = (id: string) => `/teaching/sessions/${encodeURIComponent(id)}`;
const post = (body?: unknown): RequestInit => ({ method: "POST", ...(body === undefined ? {} : { headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }) });
export const teachingApi = {
  create: (subjectId: string, blockId: string) => request<Data>("/teaching/sessions", post({ subject_id: subjectId, block_id: blockId })),
  get: (id: string) => request<Data>(root(id)),
  resume: (id: string) => request<Data>(`${root(id)}/resume`, post()),
  answer: (id: string, answer: string) => request<Data>(`${root(id)}/answer`, post({ answer })),
  reveal: (id: string) => request<Data>(`${root(id)}/reveal`, post({})),
  finish: (id: string) => request<Data>(`${root(id)}/finish`, post()),
};

const contextKey = (id: string) => `teaching-context:${id}`;
export function saveContext(id: string, context: TeachingContext) {
  try { sessionStorage.setItem(contextKey(id), JSON.stringify(context)); } catch { /* Storage can be unavailable. */ }
}
export function readContext(id: string): TeachingContext {
  let data: Data = {};
  try { data = record(JSON.parse(sessionStorage.getItem(contextKey(id)) || "{}")); } catch { /* Use server metadata. */ }
  return { subjectId: text(data.subjectId), blockId: text(data.blockId), title: text(data.title), since: text(data.since) };
}
