import { CheckCircle2, Sparkles } from "lucide-react";
import { Button } from "../Button";
import { MarkdownAnswer } from "../MarkdownAnswer";
import { record, text } from "./api";

export function SessionSummary({ summary, canSummarize, onSummarize }: { summary: unknown; canSummarize: boolean; onSummarize: () => void }) {
  const data = record(summary);
  const content = text(typeof summary === "string" ? summary : data.summary_md ?? data.summary ?? data.note_md ?? data.message ?? data.text);
  const stats = [
    ["独立正确", data.independent_correct ?? data.independent_count ?? data.independent],
    ["提示后完成", data.hint_dependent ?? data.hinted_count],
    ["查看解析", data.reveal_count],
    ["作答次数", data.total_answers ?? data.answer_count ?? data.attempts],
  ].filter(([, value]) => typeof value === "number" || typeof value === "string");
  return <section aria-labelledby="session-summary-title" className="rounded-panel border border-line bg-ground p-4 sm:p-6">
    <CheckCircle2 size={28} aria-hidden="true" className="text-positive" />
    <h2 id="session-summary-title" className="mt-3 text-2xl">本次学习小结</h2>
    {content ? <div className="mt-4"><MarkdownAnswer content={content} /></div> : <p className="mt-3 text-sm leading-6 text-muted">本次会话已结束。可以回顾左侧时间线，再让归纳师整理学过的内容和仍需巩固的地方。</p>}
    {stats.length > 0 && <dl className="mt-5 grid grid-cols-2 gap-4">{stats.map(([label, value]) => <div key={String(label)}><dt className="text-sm text-muted">{String(label)}</dt><dd className="num mt-1 text-xl">{String(value)}</dd></div>)}</dl>}
    {[{ label: "已掌握", value: data.mastered }, { label: "待巩固", value: data.needs_review ?? data.review_items }].map(group => Array.isArray(group.value) && <div key={group.label} className="mt-4">
      <h3 className="text-sm font-medium">{group.label}</h3><ul className="mt-2 list-disc space-y-1 pl-5 text-sm">{group.value.map((item, i) => <li key={i}>{text(item) || text(record(item).title ?? record(item).name)}</li>)}</ul>
    </div>)}
    <Button className="mt-6 min-h-11" disabled={!canSummarize} onClick={onSummarize}><Sparkles size={16} aria-hidden="true" />让归纳师整理</Button>
    {!canSummarize && <p className="mt-2 text-sm text-muted">会话缺少学科信息，请返回学科档案进入归纳师。</p>}
  </section>;
}
