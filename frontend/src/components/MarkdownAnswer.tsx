import { useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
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
export function MarkdownAnswer({ content, citations = [] }: { content: string; citations?: Citation[] }) {
  const [selected, setSelected] = useState<number | null>(null);
  return (
    <>
      <div className="markdown">
        <ReactMarkdown
          remarkPlugins={[remarkGfm, citationPlugin]}
          components={{
            a: ({ href, children }) =>
              href?.startsWith("#citation-") && citations.some((c) => c.index === Number(href.slice(10))) ? (
                <button className="transition-[transform,background-color,border-color,color,opacity] duration-150 ease-out active:scale-[0.98] motion-reduce:transition-none motion-reduce:active:scale-100 disabled:active:scale-100 num align-super text-xs font-bold text-indigo-600" onClick={() => setSelected(Number(href.slice(10)))}>
                  {children}
                </button>
              ) : (
                <a href={href} target="_blank" rel="noreferrer">
                  {children}
                </a>
              ),
          }}
        >
          {content}
        </ReactMarkdown>
      </div>
      <CitationList citations={citations} selected={selected} onSelect={setSelected} />
    </>
  );
}
