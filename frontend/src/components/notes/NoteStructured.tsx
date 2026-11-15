import { Link } from "react-router-dom";
import { CornerDownRight, FileText } from "lucide-react";
import type { Note } from "../../api/types";
import { citationTarget, pitfallMissCount } from "../../utils/notesView";

function Section({ id, title, children }: { id: string; title: string; children: React.ReactNode }) {
  return (
    <section aria-labelledby={`note-${id}`} className="min-w-0 rounded-panel border border-line bg-ground p-4">
      <h2 id={`note-${id}`} className="mb-2 text-sm font-medium text-text">{title}</h2>
      <div className="min-w-0 space-y-2 text-[13px] leading-7 text-text">{children}</div>
    </section>
  );
}

/**
 * 笔记详情：严格按 DESIGN-SYSTEM §5 的 8 段结构化渲染（摘要/要点/为什么重要/怎么用/易错点/例题/自测/引用），
 * 不直接渲染大段 Markdown。答案由服务端保留，公开响应只有题干。
 */
export function NoteStructured({ note }: { note: Note }) {
  const content = note.content_json;
  const citations = note.citations_json?.length ? note.citations_json : content.citations ?? [];

  return (
    <div className="min-w-0 space-y-3">
      <Section id="summary" title="一句话结论">
        <p className="break-words">{content.summary}</p>
      </Section>

      <Section id="points" title="要点">
        <ol className="min-w-0 list-decimal space-y-1 pl-5">
          {content.points.map((point, index) => <li key={index} className="break-words">{point}</li>)}
        </ol>
      </Section>

      <Section id="why" title="为什么重要">
        <p className="break-words">{content.why_it_matters}</p>
      </Section>

      <Section id="how" title="怎么用">
        <p className="whitespace-pre-wrap break-words">{content.how_to_use}</p>
      </Section>

      <Section id="pitfalls" title="易错点">
        <ul className="min-w-0 space-y-1.5">
          {content.pitfalls.map((pitfall, index) => {
            const misses = pitfallMissCount(pitfall);
            return (
              <li key={index} className="flex min-w-0 flex-wrap items-start gap-2">
                <CornerDownRight size={14} aria-hidden="true" className="mt-1.5 shrink-0 text-muted" />
                <span className="min-w-0 flex-1 break-words">{pitfall}</span>
                {misses !== null && (
                  <span className="num shrink-0 rounded-control bg-surface px-1.5 text-[13px] leading-6 text-warning">
                    你在这错过 {misses} 次
                  </span>
                )}
              </li>
            );
          })}
        </ul>
      </Section>

      <Section id="example" title="典型例题">
        <p className="break-words">{content.example.question}</p>
        <p className="text-[13px] text-muted">答案由系统保留，作答后判定，避免直接看到答案。</p>
      </Section>

      <Section id="self-check" title="自测（3 题）">
        <ol className="min-w-0 list-decimal space-y-1 pl-5">
          {content.self_check.map((item, index) => <li key={index} className="break-words">{item.q}</li>)}
        </ol>
        <p className="text-[13px] text-muted">先自己讲一遍，再回到练习里核对。</p>
      </Section>

      <Section id="citations" title="引用来源">
        {citations.length === 0 ? (
          <p className="text-muted">这份笔记没有引用记录。</p>
        ) : (
          <ul className="min-w-0 space-y-1">
            {citations.map((citation, index) => {
              const target = citationTarget(citation, note);
              return (
                <li key={`${citation.source}-${index}`} className="min-w-0">
                  <Link
                    to={target.href}
                    className="flex min-h-9 min-w-0 items-center gap-2 rounded-row px-1 text-[13px] text-accent hover:bg-surface hover:underline"
                  >
                    <FileText size={14} aria-hidden="true" className="shrink-0" />
                    <span className="shrink-0">{target.label}</span>
                    <span className="num min-w-0 truncate text-muted">{citation.locator}</span>
                  </Link>
                </li>
              );
            })}
          </ul>
        )}
      </Section>
    </div>
  );
}
