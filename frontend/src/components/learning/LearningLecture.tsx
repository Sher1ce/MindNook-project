import { createContext, useContext, useMemo } from "react";
import ReactMarkdown from "react-markdown";
import type { Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import type { Root, RootContent } from "mdast";
import type { LearningCheckpoint } from "../../api/types";
import { MarkdownAnswer } from "../MarkdownAnswer";
import { LearningCheckpointCard } from "./LearningCheckpointCard";
import type { CheckpointState } from "./LearningCheckpointCard";

interface CheckpointContextValue {
  blockId: string;
  checkpoints: LearningCheckpoint[];
  states?: Record<number, CheckpointState>;
  onChange: (index: number, patch: Partial<CheckpointState>) => void;
}

const CheckpointContext = createContext<CheckpointContextValue | null>(null);
const EMPTY_STATE: CheckpointState = {};

// 保持渲染组件身份稳定；输入时仅更新 context，避免 Markdown 重建卡片而丢失焦点。
const lectureComponents: Components = {
  div: function CheckpointSlot({ node, children, ...props }) {
    const context = useContext(CheckpointContext);
    const index = node?.properties["data-checkpoint-index"];
    const checkpoint = typeof index === "number" ? context?.checkpoints[index] : undefined;
    return context && checkpoint && typeof index === "number"
      ? <LearningCheckpointCard blockId={context.blockId} checkpoint={checkpoint}
          state={context.states?.[index] ?? EMPTY_STATE}
          onChange={(patch) => context.onChange(index, patch)} />
      : <div {...props}>{children}</div>;
  },
  a: ({ children, ...props }) => <a {...props} target="_blank" rel="noreferrer">{children}</a>,
};

/** 可选字段不完整时跳过坏卡片；不将 expect（参考答案）展示为提示。 */
export function normalizeCheckpoints(raw: unknown): LearningCheckpoint[] {
  if (!Array.isArray(raw)) return [];
  const seen = new Set<string>();
  return raw.flatMap((item) => {
    if (!item || typeof item !== "object" || typeof item.id !== "string"
      || !item.id.trim() || seen.has(item.id) || typeof item.prompt !== "string" || !item.prompt.trim()) return [];
    seen.add(item.id);
    return [{
      id: item.id,
      prompt: item.prompt,
      after_paragraph: typeof item.after_paragraph === "number" ? item.after_paragraph : undefined,
      hint: typeof item.hint === "string" ? item.hint : undefined,
      options: item.options,
    }];
  });
}

// 与原讲义一样兼容模型常见的单行块公式；不改动代码围栏内的内容。
function normalizeDisplayMath(content: string): string {
  let fence: string | null = null;
  return content.split(/\r?\n/).map((line) => {
    const match = /^\s*(`{3,}|~{3,})/.exec(line);
    if (match) {
      if (!fence) fence = match[1][0];
      else if (match[1][0] === fence) fence = null;
      return line;
    }
    if (fence) return line;
    const math = /^(\s*)\$\$(.+?)\$\$\s*$/.exec(line);
    return math ? `${math[1]}$$\n${math[1]}${math[2].trim()}\n${math[1]}$$` : line;
  }).join("\n");
}

export function LearningLecture({ content, checkpoints, blockId, hideLeadingHeading = false, checkpointStates, onCheckpointChange }: {
  content: string;
  checkpoints: LearningCheckpoint[];
  blockId: string;
  hideLeadingHeading?: boolean;
  checkpointStates?: Record<number, CheckpointState>;
  onCheckpointChange: (index: number, patch: Partial<CheckpointState>) => void;
}) {
  const { source, paragraphEnds } = useMemo(() => {
    const raw = content.replace(/\r\n?/g, "\n");
    // 先按原文计段，再将偏移映射到公式规范化后的文本，避免 $$ 的换行改变段号。
    const ends = Array.from(raw.matchAll(/\S[\s\S]*?(?=\n\s*\n|$)/g),
      (match) => normalizeDisplayMath(raw.slice(0, match.index! + match[0].trimEnd().length)).length);
    return { source: normalizeDisplayMath(raw), paragraphEnds: ends };
  }, [content]);
  const insertCheckpoints = useMemo(() => () => (tree: Root) => {
    const children: RootContent[] = [];
    const inserted = new Set<number>();
    const targets = checkpoints.map((checkpoint) => {
      const paragraph = checkpoint.after_paragraph;
      if (paragraph !== undefined && (!Number.isInteger(paragraph) || paragraph < 1 || paragraph > paragraphEnds.length)) {
        console.warn("[LearningLecture] checkpoint 段号越界，已放到最后一段", {
          blockId, checkpointId: checkpoint.id, after_paragraph: paragraph, paragraphs: paragraphEnds.length,
        });
      }
      return paragraph !== undefined && Number.isInteger(paragraph) && paragraph >= 1
        ? paragraphEnds[paragraph - 1] : undefined;
    });
    function insert(index: number) {
      inserted.add(index);
      children.push({
        type: "paragraph",
        children: [],
        data: { hName: "div", hProperties: { "data-checkpoint-index": index } },
      });
    }
    // 后端按空行计数（含标题）。若位置落在代码/列表内部，延至完整节点后插入。
    // 用原文定位，再隐藏重复标题，避免删标题后所有 checkpoint 向后偏一段。
    for (const [nodeIndex, node] of tree.children.entries()) {
      if (!(hideLeadingHeading && nodeIndex === 0 && node.type === "heading")) children.push(node);
      checkpoints.forEach((_, index) => {
        const target = targets[index];
        if (!inserted.has(index) && target !== undefined && (node.position?.end.offset ?? 0) >= target) insert(index);
      });
    }
    // 缺少位置或越界时仍可作答，统一放在讲义末尾。
    checkpoints.forEach((_, index) => { if (!inserted.has(index)) insert(index); });
    tree.children = children;
  }, [blockId, checkpoints, paragraphEnds, hideLeadingHeading]);

  const context = useMemo(() => ({ blockId, checkpoints, states: checkpointStates, onChange: onCheckpointChange }),
    [blockId, checkpoints, checkpointStates, onCheckpointChange]);

  const lecture = useMemo(() => (
    <div className="markdown">
      <ReactMarkdown
        remarkPlugins={[remarkGfm, remarkMath, insertCheckpoints]}
        rehypePlugins={[[rehypeKatex, { throwOnError: false, strict: "ignore", trust: false, maxExpand: 1000, maxSize: 20 }]]}
        components={lectureComponents}
      >
        {source}
      </ReactMarkdown>
    </div>
  ), [insertCheckpoints, source]);

  if (!checkpoints.length) return <MarkdownAnswer content={content} />;
  return <CheckpointContext.Provider value={context}>{lecture}</CheckpointContext.Provider>;
}
