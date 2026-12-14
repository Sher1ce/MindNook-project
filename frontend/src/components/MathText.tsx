import ReactMarkdown from "react-markdown";
import rehypeKatex from "rehype-katex";
import remarkMath from "remark-math";

/**
 * 行内 markdown + KaTeX：用于题干、解析等短文本，
 * 不产生段落外边距，避免撑开紧凑的练习卡片。
 */
export function MathText({ content, className }: { content: string; className?: string }) {
  return (
    <span className={`inline-block max-w-full min-w-0 whitespace-pre-wrap [overflow-wrap:anywhere] ${className ?? ""}`.trim()}>
      <ReactMarkdown
        remarkPlugins={[remarkMath]}
        rehypePlugins={[[rehypeKatex, { throwOnError: false, strict: "ignore", trust: false, maxExpand: 1000, maxSize: 20 }]]}
        components={{
          p: ({ children }) => <>{children}</>,
          code: ({ children, className: codeClassName }) => {
            if (codeClassName?.includes("language-")) {
              return <code className="font-mono text-[0.9em] text-text whitespace-pre">{children}</code>;
            }
            return (
              <code className="rounded bg-surface px-1.5 py-0.5 font-mono text-[0.9em] text-text whitespace-pre-wrap">
                {children}
              </code>
            );
          },
          pre: ({ children }) => (
            <pre className="my-2 overflow-x-auto rounded-row border border-line bg-surface p-3 font-mono text-[13px] leading-6 text-text">
              {children}
            </pre>
          ),
        }}
      >
        {content}
      </ReactMarkdown>
    </span>
  );
}
