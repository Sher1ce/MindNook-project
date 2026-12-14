import { useState } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import rehypeKatex from "rehype-katex";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import type { Citation } from "../../api/types";
import { CitationList } from "../CitationList";

const components: Components = {
  img: ({ alt }) => alt ? <span>{alt}</span> : null,
};

export function CourseStudyMarkdown({ content, variant, citations }: {
  content: string;
  variant: "lesson" | "tutor";
  citations?: Citation[];
}) {
  const [selected, setSelected] = useState<number | null>(null);
  return (
    <>
      <div className={`markdown markdown-${variant} min-w-0 [overflow-wrap:anywhere]`}>
        <ReactMarkdown skipHtml components={components} remarkPlugins={[remarkGfm, remarkMath]}
          rehypePlugins={[[rehypeKatex, { throwOnError: false, strict: "ignore", trust: false, maxExpand: 1000, maxSize: 20 }]]}>
          {content}
        </ReactMarkdown>
      </div>
      {citations && <CitationList citations={citations} selected={selected} onSelect={setSelected} />}
    </>
  );
}
