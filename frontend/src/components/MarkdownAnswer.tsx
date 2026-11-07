import { useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import type { Root } from "mdast";
import type { Citation } from "../api/types";
import { CitationList } from "./CitationList";
interface MarkdownNode {
  type: string;
  value?: string;
  url?: string;
  children?: MarkdownNode[];
}
function citationPlugin() {
  return (tree: Root) => {
    function walk(node: MarkdownNode) {
      if (!node.children || ["link", "code", "inlineCode"].includes(node.type)) return;
      node.children = node.children.flatMap<MarkdownNode>((child) => {
        if (child.type !== "text" || child.value === undefined) {
          walk(child);
          return [child];
        }
        const pieces: MarkdownNode[] = [];
        const regex = /\[(\d+)\]/g;
        let start = 0;
        let match: RegExpExecArray | null;
        while ((match = regex.exec(child.value))) {
          pieces.push(
            { type: "text", value: child.value.slice(start, match.index) },
            { type: "link", url: `#citation-${match[1]}`, children: [{ type: "text", value: match[0] }] },
          );
          start = regex.lastIndex;
        }
        pieces.push({ type: "text", value: child.value.slice(start) });
        return pieces;
      });
    }
    walk(tree);
  };
}

/**
 * remark-math 只把独占多行的 $$…$$ 当作块公式；模型常输出单行 $$x$$。
 * 这里把独占一行的单行公式展开成块公式（跳过代码围栏），保证 display 模式渲染。
 */
function normalizeDisplayMath(content: string): string {
  let fence: string | null = null;
  return content.split(/\r?\n/).map((line) => {
    const fenceMatch = /^\s*(`{3,}|~{3,})/.exec(line);
    if (fenceMatch) {
      if (!fence) fence = fenceMatch[1][0];
      else if (fenceMatch[1][0] === fence) fence = null;
      return line;
    }
    if (fence) return line;
    const block = /^(\s*)\$\$(.+?)\$\$\s*$/.exec(line);
    if (!block) return line;
    return `${block[1]}$$\n${block[1]}${block[2].trim()}\n${block[1]}$$`;
  }).join("\n");
}
export function MarkdownAnswer({
  content,
  citations = [],
  variant = "default",
}: {
  content: string;
  citations?: Citation[];
  variant?: "default" | "tutor";
}) {
  const [selected, setSelected] = useState<number | null>(null);
  return (
    <>
      <div className={`markdown ${variant === "tutor" ? "markdown-tutor" : ""}`}>
        <ReactMarkdown
          remarkPlugins={[remarkGfm, remarkMath, citationPlugin]}
          rehypePlugins={[[rehypeKatex, {
            throwOnError: false, strict: "ignore", trust: false, maxExpand: 1000, maxSize: 20,
          }]]}
          components={{
            a: ({ href, children }) =>
              href?.startsWith("#citation-") && citations.some((c) => c.index === Number(href.slice(10))) ? (
                <button className="transition-[transform,background-color,border-color,color,opacity] duration-150 ease-out active:scale-[0.98] disabled:active:scale-100 num align-super text-[13px] font-bold text-accent" onClick={() => setSelected(Number(href.slice(10)))}>
                  {children}
                </button>
              ) : (
                <a href={href} target="_blank" rel="noreferrer">
                  {children}
                </a>
              ),
          }}
        >
          {normalizeDisplayMath(content)}
        </ReactMarkdown>
      </div>
      <CitationList citations={citations} selected={selected} onSelect={setSelected} />
    </>
  );
}
