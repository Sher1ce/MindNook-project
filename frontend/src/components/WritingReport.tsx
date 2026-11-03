import type { WritingReport as Report } from "../api/types";
import { MarkdownAnswer } from "./MarkdownAnswer";

export const writingTypeNames = { essay: "作文", translation: "段落翻译", sentence: "单句翻译" };
export const writingBandLabel = (band: string) => band.replace(/^一般/, "及格");
export function writingBandColor(band: string) {
  if (band.startsWith("优秀")) return "bg-emerald-100 text-emerald-800";
  if (band.startsWith("良好")) return "bg-blue-100 text-blue-800";
  if (band.startsWith("及格") || band.startsWith("一般")) return "bg-amber-100 text-amber-800";
  if (band.startsWith("较差")) return "bg-orange-100 text-orange-800";
  return "bg-red-100 text-red-800";
}
export function WritingReport({ report }: { report: Report }) {
  return <article className="space-y-6 bg-white p-5 sm:p-6" aria-label="批改报告">
    <header>
      <div className="flex flex-wrap items-center gap-4"><p><strong className="num text-4xl font-semibold text-slate-900">{report.score}</strong><span className="num ml-2 text-slate-500">/ {report.max_score}</span></p><span className={`rounded-full px-3 py-1 text-sm font-medium ${writingBandColor(report.band)}`}>{writingBandLabel(report.band)}</span></div>
      <p className="mt-3 text-sm text-slate-500">{report.band_desc}</p>
      <p className="num mt-2 text-xs text-slate-500">{writingTypeNames[report.task.type]} · {report.task.level === "cet6" ? "CET-6" : "CET-4"} · {report.word_count} 词</p>
      <details className="mt-3 text-sm"><summary className="cursor-pointer text-indigo-600">查看题目</summary><p className="mt-2 whitespace-pre-wrap break-words">{report.task.prompt}</p></details>
    </header>
    <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">{report.dimensions.map((dimension, index) => <div key={`${dimension.name}-${index}`} className="rounded-lg bg-slate-50 p-4">
      <div className="flex justify-between gap-2 text-sm font-medium"><span>{dimension.name}</span><span className="num">{dimension.score} / {dimension.max}</span></div>
      <div role="progressbar" aria-label={dimension.name} aria-valuemin={0} aria-valuemax={dimension.max} aria-valuenow={dimension.score} className="my-3 h-2 overflow-hidden rounded-full bg-slate-200"><div className="h-full rounded-full bg-slate-500" style={{ width: `${dimension.max > 0 ? Math.min(100, Math.max(0, dimension.score / dimension.max * 100)) : 0}%` }} /></div>
      <p className="text-sm text-slate-500">{dimension.comment}</p>
    </div>)}</div>
    <section><h4 className="mb-2 font-semibold">总评</h4><p className="whitespace-pre-wrap text-sm leading-7">{report.overall}</p></section>
    <section><h4 className="mb-3 font-semibold">逐句修改</h4>{report.sentence_fixes.length ? <div className="overflow-x-auto"><table className="w-full min-w-[480px] table-fixed border-collapse text-left text-sm"><thead><tr>{["原文", "问题", "建议"].map(label => <th key={label} className="border border-slate-200/70 bg-slate-50 p-3">{label}</th>)}</tr></thead><tbody>{report.sentence_fixes.map((fix, index) => <tr key={index}><td className="whitespace-pre-wrap break-words border border-slate-200/70 p-3">{fix.original}</td><td className="break-words border border-slate-200/70 p-3 text-slate-500">{fix.issue}</td><td className="whitespace-pre-wrap break-words border border-slate-200/70 p-3 text-emerald-800">{fix.suggestion}</td></tr>)}</tbody></table></div> : <p className="text-sm text-slate-500">未发现明显句子问题</p>}</section>
    <section><h4 className="mb-3 font-semibold">词句升级</h4>{report.upgrades.length ? <ul className="space-y-3">{report.upgrades.map((upgrade, index) => <li key={index} className="rounded-lg bg-slate-50 p-3 text-sm"><p className="break-words">{upgrade.original} <span aria-label="升级为">→</span> <strong className="font-semibold text-slate-900">{upgrade.better}</strong></p><p className="mt-1 text-slate-500">{upgrade.note}</p></li>)}</ul> : <p className="text-sm text-slate-500">暂无词句升级建议</p>}</section>
    <details key={report.id} open={report.task.type === "essay"}><summary className="cursor-pointer font-semibold text-indigo-700">{report.task.type === "essay" ? "参考范文" : "参考译文"}</summary><div className="mt-3"><MarkdownAnswer content={report.reference || "暂无参考内容"} /></div></details>
  </article>;
}
