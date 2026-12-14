import type { WritingReport as Report } from "../api/types";
import { MarkdownAnswer } from "./MarkdownAnswer";

export const writingTypeNames = { essay: "作文", translation: "段落翻译", sentence: "单句翻译" };
export const writingBandLabel = (band: string) => band.replace(/^一般/, "及格");
export function writingBandColor(band: string) {
  if (band.startsWith("优秀")) return "badge-positive";
  if (band.startsWith("良好")) return "badge-positive";
  if (band.startsWith("及格") || band.startsWith("一般")) return "badge-warning";
  if (band.startsWith("较差") || band.startsWith("差") || band.startsWith("零分")) return "badge-negative";
  return "bg-surface text-muted";
}
export function WritingReport({ report }: { report: Report }) {
  const task = report.task;
  return <article className="space-y-6 rounded-panel border border-line bg-ground p-5 sm:p-6" aria-label="批改报告">
    <header>
      <div className="flex flex-wrap items-center gap-4"><p><strong className="num text-[32px] font-normal text-text">{report.score}</strong><span className="num ml-2 text-muted">/ {report.max_score}</span></p><span className={`rounded-full px-3 py-1 text-sm font-medium ${writingBandColor(report.band)}`}>{writingBandLabel(report.band)}</span></div>
      <p className="mt-3 text-sm text-muted">{report.band_desc}</p>
      <p className="num mt-2 text-[13px] text-muted">{task && `${writingTypeNames[task.type]} · ${task.level === "cet6" ? "CET-6" : "CET-4"} · `}{report.word_count} 词</p>
      {task ? <details className="mt-3 text-sm"><summary className="cursor-pointer text-accent">查看题目</summary><p className="mt-2 whitespace-pre-wrap break-words">{task.prompt}</p></details> : <p role="status" className="mt-3 text-sm text-muted">题面缺失：此记录没有关联题目，仍可查看批改结果。</p>}
    </header>
    <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">{report.dimensions.map((dimension, index) => <div key={`${dimension.name}-${index}`} className="rounded-lg bg-canvas p-4">
      <div className="flex justify-between gap-2 text-sm font-medium"><span>{dimension.name}</span><span className="num">{dimension.score} / {dimension.max}</span></div>
      <div role="progressbar" aria-label={dimension.name} aria-valuemin={0} aria-valuemax={dimension.max} aria-valuenow={dimension.score} className="my-3 h-1 overflow-hidden rounded-full bg-surface"><div className="h-full rounded-full bg-accent" style={{ width: `${dimension.max > 0 ? Math.min(100, Math.max(0, dimension.score / dimension.max * 100)) : 0}%` }} /></div>
      <p className="text-sm text-muted">{dimension.comment}</p>
    </div>)}</div>
    <section><h4 className="mb-2 font-semibold">总评</h4><p className="whitespace-pre-wrap text-sm leading-7">{report.overall}</p></section>
    <section><h4 className="mb-3 font-semibold">逐句修改</h4>{report.sentence_fixes.length ? <div className="stagger-list">
      <div className="hidden grid-cols-2 gap-6 border-b border-line py-3 text-[13px] text-muted sm:grid"><span>原文 / 问题</span><span>修改建议</span></div>
      {report.sentence_fixes.map((fix, index) => <div key={index} className="grid gap-3 border-b border-line py-4 text-sm sm:grid-cols-2 sm:gap-6">
        <div className="min-w-0"><p className="whitespace-pre-wrap break-words text-muted">{fix.original}</p><p className="mt-2 break-words text-[13px] text-muted">{fix.issue}</p></div>
        <p className="min-w-0 whitespace-pre-wrap break-words text-text">{fix.suggestion}</p>
      </div>)}
    </div> : <p className="text-sm text-muted">未发现明显句子问题</p>}</section>
    <section><h4 className="mb-3 font-semibold">词句升级</h4>{report.upgrades.length ? <ul className="space-y-3">{report.upgrades.map((upgrade, index) => <li key={index} className="rounded-lg bg-canvas p-3 text-sm"><p className="break-words">{upgrade.original} <span aria-label="升级为">→</span> <strong className="font-semibold text-text">{upgrade.better}</strong></p><p className="mt-1 text-muted">{upgrade.note}</p></li>)}</ul> : <p className="text-sm text-muted">暂无词句升级建议</p>}</section>
    <details key={report.id} open={task?.type === "essay"}><summary className="cursor-pointer font-semibold text-accent">{task ? task.type === "essay" ? "参考范文" : "参考译文" : "参考内容"}</summary><div className="mt-3"><MarkdownAnswer content={report.reference || "暂无参考内容"} /></div></details>
  </article>;
}
