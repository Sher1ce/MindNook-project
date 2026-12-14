import { useState } from "react";
import type { CourseLesson } from "../../api/types";

const example = "检索增强生成（RAG）先召回与问题相关的资料，再把资料和问题一起交给生成模型。"
  + "切片是把长文档拆成便于检索的短片段。切片过短时，定义和例子可能分开。切片过长时，相关内容可能被无关文字淹没。"
  + "让相邻切片保留一部分重叠文字，可以保留跨边界的上下文。重叠越多，同一段话越可能重复出现。"
  + "Top-K 控制返回多少个候选片段。这里按命中的不同关键词数量排序。实际系统也可能使用向量相似度或重排序。";

export function isRagLesson(lesson: CourseLesson): boolean {
  return [lesson.title, lesson.chapter, ...lesson.objectives].some(text =>
    text && /\brag\b|检索增强|检索增广生成|retrieval[-\s]+augmented[-\s]+generation/i.test(text));
}

export function RagRetrievalLab() {
  const [length, setLength] = useState(52);
  const [overlap, setOverlap] = useState(12);
  const [topK, setTopK] = useState(3);
  const [query, setQuery] = useState("切片 重叠");
  const characters = Array.from(example);
  const keywords = [...new Set(query.toLowerCase().split(/[\s,，、]+/).filter(Boolean))];
  const chunks: { number: number; text: string; hits: string[] }[] = [];

  for (let start = 0; start < characters.length; start += length - overlap) {
    const text = characters.slice(start, start + length).join("");
    chunks.push({ number: chunks.length + 1, text, hits: keywords.filter(word => text.toLowerCase().includes(word)) });
    if (start + length >= characters.length) break;
  }
  const recalled = chunks.filter(chunk => chunk.hits.length > 0)
    .sort((a, b) => b.hits.length - a.hits.length || a.number - b.number).slice(0, topK);

  return (
    <details className="min-w-0 rounded-row border border-line bg-ground px-4 py-3">
      <summary className="cursor-pointer py-1 text-sm font-medium text-text">RAG 切片与召回实验</summary>
      <div className="mt-3 space-y-4 text-sm">
        <p className="text-muted">本地演示。用固定示例文本和关键词模拟检索，调整参数比较切片和召回结果。</p>
        <details className="text-muted">
          <summary className="cursor-pointer py-1">查看完整示例文本</summary>
          <p className="mt-1 leading-6">{example}</p>
        </details>
        <div className="grid gap-3 sm:grid-cols-3">
          <label className="block min-w-0">
            <span className="block">切片长度 <span className="num text-muted">{length} 字</span></span>
            <input aria-label="切片长度" type="range" min={24} max={120} value={length} className="w-full !border-0 !bg-transparent !px-0 accent-accent"
              onChange={event => {
                const next = Number(event.target.value);
                setLength(next);
                setOverlap(value => Math.min(value, next - 1));
              }} />
          </label>
          <label className="block min-w-0">
            <span className="block">重叠字数 <span className="num text-muted">{overlap} 字</span></span>
            <input aria-label="重叠字数" type="range" min={0} max={Math.min(40, length - 1)} value={overlap} className="w-full !border-0 !bg-transparent !px-0 accent-accent"
              onChange={event => setOverlap(Number(event.target.value))} />
          </label>
          <label className="block min-w-0">
            <span className="block">Top-K <span className="num text-muted">{topK}</span></span>
            <input aria-label="Top-K" type="range" min={1} max={6} value={topK} className="w-full !border-0 !bg-transparent !px-0 accent-accent"
              onChange={event => setTopK(Number(event.target.value))} />
          </label>
        </div>
        <label className="block space-y-1.5">
          <span>检索关键词</span>
          <input className="w-full" value={query} maxLength={100} onChange={event => setQuery(event.target.value)}
            placeholder="可用空格分隔多个关键词" />
        </label>
        <div className="grid gap-4 lg:grid-cols-2">
          <div className="min-w-0 space-y-2">
            <h3 className="font-medium text-text">切片预览 · {chunks.length} 片</h3>
            <ol aria-label="切片预览" tabIndex={0} className="max-h-60 space-y-2 overflow-y-auto rounded-row">
              {chunks.map(chunk => <li key={chunk.number} className="rounded-row border border-line p-2 [overflow-wrap:anywhere]">
                <span className="mr-2 text-[13px] text-muted">第 {chunk.number} 片</span>{chunk.text}
              </li>)}
            </ol>
          </div>
          <div className="min-w-0 space-y-2">
            <h3 className="font-medium text-text" aria-live="polite">关键词召回 · {recalled.length} 片</h3>
            {recalled.length > 0 ? <ol aria-label="关键词召回" tabIndex={0} className="max-h-60 space-y-2 overflow-y-auto rounded-row">
              {recalled.map(chunk => <li key={chunk.number} className="space-y-1 rounded-row border border-line p-2 [overflow-wrap:anywhere]">
                <p className="text-[13px] text-muted">第 {chunk.number} 片 · 命中 {chunk.hits.join("、")}</p>
                <p>{chunk.text}</p>
              </li>)}
            </ol> : <p className="text-muted">{keywords.length ? "没有切片命中这些关键词。" : "输入关键词后查看召回结果。"}</p>}
          </div>
        </div>
      </div>
    </details>
  );
}
