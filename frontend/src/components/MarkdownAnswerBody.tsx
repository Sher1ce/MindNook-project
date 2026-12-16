import { memo, useEffect, useId, useState, type ReactNode } from "react";
import { Check, Code2, Copy } from "lucide-react";
import { formatLanguageLabel, highlightCode } from "../utils/syntaxHighlight";
import ReactMarkdown from "react-markdown";
import type { Components } from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import type { Root } from "mdast";
import type { Citation } from "../api/types";
import { CitationList } from "./CitationList";
import { Modal } from "./Modal";
import { VisualizationHost, resolveVisualizationMode } from "./viz/VisualizationHost";
import { AppRouteCard, INTERNAL_ROUTE_SOURCE, normalizeAppRoute } from "./chat/AppRouteCard";
import { CourseLaunchCard, courseLaunchPath } from "./chat/CourseLaunchCard";
import { InlineQuizCard } from "./chat/InlineQuizCard";
import { ReportVisualFence } from "./chat/ReportVisualBlock";

// Import the engine and the two supported diagrams only when a Mermaid fence is mounted.
function loadMermaid() {
  return Promise.all([
    import("mermaid/slim"),
    import("@mermaid-js/diagram-flowchart"),
    import("@mermaid-js/diagram-sequence"),
  ]).then(([{ createMermaid }, { flowchart }, { sequence }]) =>
    createMermaid({ diagrams: [flowchart, sequence] }));
}

function MermaidDiagram({ source }: { source: string }) {
  const id = useId().replace(/:/g, "");
  const [image, setImage] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const [expanded, setExpanded] = useState(false);

  useEffect(() => {
    let active = true;
    let revision = 0;
    async function render() {
      const current = ++revision;
      setImage(null);
      setFailed(false);
      try {
        const root = document.documentElement;
        const style = getComputedStyle(root);
        const color = (name: string) => style.getPropertyValue(name).trim();
        const ground = color("--ground");
        const rgb = ground.match(/[a-f\d]{2}/gi)?.map((part) => parseInt(part, 16));
        const dark = rgb?.length === 3 && rgb[0] * 0.299 + rgb[1] * 0.587 + rgb[2] * 0.114 < 128;
        const mermaid = await loadMermaid();
        const { svg } = await mermaid.render(`diagram-${id}`, source, {
          config: {
            startOnLoad: false,
            securityLevel: "strict",
            theme: "base",
            fontFamily: '"Microsoft YaHei", "PingFang SC", sans-serif',
            themeVariables: {
              darkMode: dark,
              background: ground,
              primaryColor: color("--active"),
              primaryTextColor: color("--text"),
              primaryBorderColor: color("--accent"),
              secondaryColor: color("--surface"),
              tertiaryColor: ground,
              lineColor: color("--muted"),
              textColor: color("--text"),
              actorBkg: color("--active"),
              actorBorder: color("--accent"),
              actorTextColor: color("--text"),
              signalColor: color("--muted"),
              signalTextColor: color("--text"),
              noteBkgColor: color("--surface"),
              noteTextColor: color("--text"),
            },
          },
        });
        // An image keeps generated SVG isolated from the application's DOM and styles.
        if (active && current === revision) setImage(`data:image/svg+xml;charset=utf-8,${encodeURIComponent(svg)}`);
      } catch {
        if (active && current === revision) setFailed(true);
      }
    }
    void render();
    const observer = new MutationObserver(() => { void render(); });
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme", "class", "style"] });
    return () => { active = false; observer.disconnect(); };
  }, [id, source]);

  if (failed) return (
    <div>
      <p role="status" className="text-sm text-muted">图渲染失败</p>
      <pre><code className="language-mermaid">{source}</code></pre>
    </div>
  );
  return (
    <>
      <details open className="my-4 min-w-0 rounded-row border border-line bg-ground p-3">
        <summary className="min-h-11 cursor-pointer text-sm text-muted">图示</summary>
        {image ? (
          <button type="button" className="block w-full overflow-auto rounded-row p-2 text-left focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent"
            aria-label="放大查看图示" onClick={() => setExpanded(true)}>
            <img src={image} alt="讲解图示" className="mx-auto h-auto max-w-full" onError={() => setFailed(true)} />
            <span className="mt-2 block text-center text-sm text-muted">点击放大</span>
          </button>
        ) : <p role="status" className="text-sm text-muted">图示加载中…</p>}
      </details>
      {expanded && image && <Modal title="讲解图示" onClose={() => setExpanded(false)}>
        <img src={image} alt="放大的讲解图示" className="h-auto w-[1200px] max-w-none" style={{ minWidth: "100%" }} />
      </Modal>}
    </>
  );
}

function extractText(node: ReactNode): string {
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map(extractText).join("");
  if (node && typeof node === "object" && "props" in node) {
    return extractText((node as { props?: { children?: ReactNode } }).props?.children);
  }
  return "";
}

function CodeBlock({ language, raw, preProps }: {
  language: string;
  raw: string;
  preProps: Record<string, unknown>;
}) {
  const [copied, setCopied] = useState(false);
  const label = formatLanguageLabel(language);
  const highlighted = highlightCode(raw, language);

  async function handleCopy() {
    try {
      await navigator.clipboard.writeText(raw);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      setCopied(false);
    }
  }

  return (
    <div className="markdown-code-block group/code my-3 overflow-hidden rounded-panel border border-line/70 bg-ground text-text">
      <div className="flex items-center justify-between border-b border-line/50 bg-surface/60 px-3.5 py-1.5 text-xs text-muted">
        <span className="inline-flex items-center gap-1.5 font-medium"><Code2 size={13} className="opacity-75" aria-hidden="true" /><span>{label}</span></span>
        <button
          type="button"
          onClick={() => void handleCopy()}
          aria-label="复制代码"
          className="mn-touch-visible inline-flex items-center gap-1 rounded-control px-2 py-0.5 text-[13px] text-muted opacity-0 hover:bg-ground hover:text-text focus-visible:opacity-100 group-hover/code:opacity-100 motion-safe:transition-opacity"
        >
          {copied ? <Check size={12} className="text-accent" /> : <Copy size={12} />}
          <span>{copied ? "已复制" : "复制"}</span>
        </button>
      </div>
      <pre {...preProps} className="!my-0 !rounded-none !border-0 !bg-transparent !text-text px-4 py-3 font-mono text-[13px] leading-6 overflow-x-auto">
        <code className="!bg-transparent !p-0 !text-inherit">{highlighted}</code>
      </pre>
    </div>
  );
}

// Override the pre wrapper so a diagram never becomes a div nested inside a pre.
export const mermaidComponents: Components = {
  pre: ({ node, children, ...props }) => {
    const code = node?.children[0];
    const classes = code?.type === "element" ? code.properties.className : undefined;
    const classList = Array.isArray(classes) ? classes.map(String) : [];
    if (code?.type === "element" && code.tagName === "code" && classList.includes("language-mermaid")) {
      const source = code.children.map((child) => child.type === "text" ? child.value : "").join("");
      return <MermaidDiagram source={source} />;
    }
    const langClass = classList.find((item) => item.startsWith("language-"));
    const language = langClass ? langClass.slice("language-".length) : "";
    const raw = code?.type === "element"
      ? code.children.map((child) => (child.type === "text" ? child.value : "")).join("")
      : extractText(children);
    if (language === "report-bars" || language === "report-pyramid") {
      return <ReportVisualFence language={language} source={raw} />;
    }
    if (language === "quiz-block" || language === "quiz") {
      return <InlineQuizCard source={raw} />;
    }
    const vizMode = resolveVisualizationMode(language, classList, raw);
    if (vizMode) {
      return <VisualizationHost mode={vizMode} source={raw} />;
    }
    return <CodeBlock language={language} raw={raw} preProps={props} />;
  },
};
interface MarkdownNode {
  type: string;
  value?: string;
  url?: string;
  children?: MarkdownNode[];
}
function inlineLinksPlugin() {
  const regex = new RegExp(
    `\\[(\\d+)\\]|(?<![a-z0-9_/:.-])(${INTERNAL_ROUTE_SOURCE})(?![a-z0-9_/?#=-])`,
    "gi",
  );
  return (tree: Root) => {
    function walk(node: MarkdownNode) {
      if (!node.children || ["link", "code", "inlineCode"].includes(node.type)) return;
      node.children = node.children.flatMap<MarkdownNode>((child) => {
        const inlineRoute = child.type === "inlineCode" ? normalizeAppRoute(child.value) : undefined;
        if (inlineRoute) return [{ type: "link", url: inlineRoute, children: [{ type: "text", value: inlineRoute }] }];
        if (child.type !== "text" || child.value === undefined) {
          walk(child);
          return [child];
        }
        const pieces: MarkdownNode[] = [];
        regex.lastIndex = 0;
        let start = 0;
        let match: RegExpExecArray | null;
        while ((match = regex.exec(child.value))) {
          pieces.push(
            { type: "text", value: child.value.slice(start, match.index) },
            { type: "link", url: match[2] ?? `#citation-${match[1]}`, children: [{ type: "text", value: match[0] }] },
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
 * 跳过代码围栏、行内反引号与既有 $ / $$ 公式区域，将 LaTeX `\(...\)` 与 `\[...\]`
 * 安全规范化为 `$...$` / `$$...$$`，避免反斜杠分隔符在聊天或笔记中裸露。
 */
function convertLatexBrackets(content: string): string {
  let out = "";
  let i = 0;
  const n = content.length;
  let lineStart = true;

  while (i < n) {
    if (lineStart) {
      const rest = content.slice(i);
      const fenceMatch = /^[ \t]*(`{3,}|~{3,})/.exec(rest);
      if (fenceMatch) {
        const ch = fenceMatch[1][0];
        const minLen = fenceMatch[1].length;
        const firstNl = content.indexOf("\n", i);
        if (firstNl === -1) {
          out += content.slice(i);
          break;
        }
        out += content.slice(i, firstNl + 1);
        i = firstNl + 1;
        const closeRe = new RegExp(`^[ \\t]*${ch}{${minLen},}[ \\t]*$`);
        while (i < n) {
          const nextNl = content.indexOf("\n", i);
          const end = nextNl === -1 ? n : nextNl + 1;
          const line = content.slice(i, end);
          out += line;
          i = end;
          if (closeRe.test(line.replace(/\r?\n$/, ""))) break;
        }
        lineStart = true;
        continue;
      }
    }

    const ch = content[i];
    if (ch === "`") {
      let ticks = 1;
      while (i + ticks < n && content[i + ticks] === "`") ticks++;
      const closeTick = content.indexOf("`".repeat(ticks), i + ticks);
      if (closeTick !== -1) {
        const segment = content.slice(i, closeTick + ticks);
        out += segment;
        lineStart = segment.endsWith("\n");
        i = closeTick + ticks;
        continue;
      }
    }

    if (ch === "$" && (i === 0 || content[i - 1] !== "\\")) {
      if (content[i + 1] === "$") {
        let j = i + 2;
        while (j < n) {
          if (content[j] === "$" && content[j + 1] === "$" && content[j - 1] !== "\\") {
            j += 2;
            break;
          }
          j++;
        }
        const segment = content.slice(i, j);
        out += segment;
        lineStart = segment.endsWith("\n");
        i = j;
        continue;
      }
      let j = i + 1;
      while (j < n && content[j] !== "\n") {
        if (content[j] === "$" && content[j - 1] !== "\\") {
          j++;
          break;
        }
        j++;
      }
      const segment = content.slice(i, j);
      out += segment;
      lineStart = segment.endsWith("\n");
      i = j;
      continue;
    }

    if (ch === "\\" && (i === 0 || content[i - 1] !== "\\") && (content[i + 1] === "(" || content[i + 1] === "[")) {
      const open = content[i + 1];
      const close = open === "(" ? "\\)" : "\\]";
      let j = i + 2;
      let found = -1;
      while (j < n) {
        if (open === "(" && content[j] === "\n") break;
        if (content.startsWith(close, j) && content[j - 1] !== "\\") {
          found = j;
          break;
        }
        j++;
      }
      if (found !== -1) {
        const inner = content.slice(i + 2, found).trim();
        if (inner) {
          if (open === "[") {
            const prefix = out.length === 0 || out.endsWith("\n") ? "" : "\n";
            const suffix = content[found + 2] === "\n" || found + 2 >= n ? "" : "\n";
            const block = `${prefix}$$\n${inner}\n$$${suffix}`;
            out += block;
            lineStart = block.endsWith("\n");
          } else {
            out += `$${inner}$`;
            lineStart = false;
          }
          i = found + 2;
          continue;
        }
      }
    }

    out += ch;
    lineStart = ch === "\n";
    i++;
  }
  return out;
}

/**
 * 模型有时直接在正文里输出裸 `<svg ...>...</svg>`（未加代码围栏），ReactMarkdown 会将其转义成纯文本。
 * 这里跳过已有代码围栏与行内反引号，将完整的裸 `<svg>` 提升为 ```interactive-html 块交由沙盒卡片渲染。
 */
export function promoteInlineSvgBlocks(content: string): string {
  if (!/<svg\b/i.test(content)) return content;
  let out = "";
  let i = 0;
  const n = content.length;
  let lineStart = true;
  let fenceChar = "";
  let fenceLen = 0;

  while (i < n) {
    if (lineStart) {
      let k = i;
      while (k < n && (content[k] === " " || content[k] === "\t")) k++;
      const ch = content[k];
      if ((ch === "`" || ch === "~") && content.slice(k, k + 3) === ch.repeat(3)) {
        let len = 3;
        while (k + len < n && content[k + len] === ch) len++;
        if (!fenceChar) {
          fenceChar = ch;
          fenceLen = len;
        } else if (ch === fenceChar && len >= fenceLen) {
          fenceChar = "";
          fenceLen = 0;
        }
        const nl = content.indexOf("\n", i);
        const end = nl === -1 ? n : nl + 1;
        out += content.slice(i, end);
        lineStart = nl !== -1;
        i = end;
        continue;
      }
    }

    if (fenceChar) {
      const nl = content.indexOf("\n", i);
      const end = nl === -1 ? n : nl + 1;
      out += content.slice(i, end);
      lineStart = nl !== -1;
      i = end;
      continue;
    }

    if (content[i] === "`") {
      let ticks = 1;
      while (i + ticks < n && content[i + ticks] === "`") ticks++;
      const close = content.indexOf("`".repeat(ticks), i + ticks);
      if (close !== -1) {
        const segment = content.slice(i, close + ticks);
        out += segment;
        lineStart = segment.endsWith("\n");
        i = close + ticks;
        continue;
      }
    }

    if (content[i] === "<" && /^<svg(?=[\s>/])/i.test(content.slice(i, i + 5))) {
      const rest = content.slice(i);
      const closeMatch = /<\/svg\s*>/i.exec(rest);
      const openTagEnd = rest.indexOf(">");
      let endOffset = -1;
      if (openTagEnd !== -1 && rest[openTagEnd - 1] === "/") {
        endOffset = openTagEnd + 1;
      } else if (closeMatch) {
        endOffset = closeMatch.index + closeMatch[0].length;
      }
      if (endOffset !== -1) {
        const svgBlock = rest.slice(0, endOffset).trim();
        const prefix = out.length === 0 || out.endsWith("\n\n") ? "" : out.endsWith("\n") ? "\n" : "\n\n";
        const after = content.slice(i + endOffset);
        const suffix = !after || after.startsWith("\n\n") ? "" : after.startsWith("\n") ? "\n" : "\n\n";
        out += `${prefix}\`\`\`interactive-html\n${svgBlock}\n\`\`\`${suffix}`;
        lineStart = suffix.length > 0 || out.endsWith("\n");
        i += endOffset;
        continue;
      }
    }

    const ch = content[i];
    out += ch;
    lineStart = ch === "\n";
    i++;
  }
  return out;
}

/**
 * remark-math 只把独占一行的 $$ 作为块公式分隔符；模型常输出单行 `$$x$$` 或首尾带内容的 `$$\begin{aligned}...\end{aligned}$$`。
 * 这里统一把块公式的 `$$` 拆到独立行（跳过代码围栏），保证 KaTeX display 模式稳定渲染。
 */
export function normalizeDisplayMath(content: string): string {
  const prepared = convertLatexBrackets(promoteInlineSvgBlocks(content));
  let fence: string | null = null;
  let inDisplayMath = false;
  return prepared.split(/\r?\n/).map((line) => {
    const fenceMatch = /^\s*(`{3,}|~{3,})/.exec(line);
    if (fenceMatch) {
      if (!fence) fence = fenceMatch[1][0];
      else if (fenceMatch[1][0] === fence) fence = null;
      return line;
    }
    if (fence) return line;
    const single = /^(\s*)\$\$(.+?)\$\$\s*$/.exec(line);
    if (single) return `${single[1]}$$\n${single[1]}${single[2].trim()}\n${single[1]}$$`;
    if (/^\s*\$\$\s*$/.test(line)) {
      inDisplayMath = !inDisplayMath;
      return line;
    }
    if (!inDisplayMath) {
      const open = /^(\s*)\$\$(.+)$/.exec(line);
      if (open) {
        inDisplayMath = true;
        return `${open[1]}$$\n${open[1]}${open[2].trimStart()}`;
      }
    } else {
      const close = /^(.*\S)\s*\$\$\s*$/.exec(line);
      if (close) {
        inDisplayMath = false;
        return `${close[1]}\n$$`;
      }
    }
    return line;
  }).join("\n");
}
/** 重实现（react-markdown + KaTeX + Mermaid）只在真正有内容要渲染时才加载，见 MarkdownAnswer.tsx。 */
const EMPTY_CITATIONS: Citation[] = [];

export default memo(function MarkdownAnswerBody({
  content,
  citations = EMPTY_CITATIONS,
  variant = "default",
}: {
  content: string;
  citations?: Citation[];
  variant?: "default" | "tutor" | "lesson";
}) {
  const [selected, setSelected] = useState<number | null>(null);
  const variantClass = variant === "tutor" ? "markdown-tutor" : variant === "lesson" ? "markdown-lesson" : "";
  return (
    <>
      <div className={`markdown ${variantClass}`.trim()}>
        <ReactMarkdown
          remarkPlugins={[remarkGfm, remarkMath, inlineLinksPlugin]}
          rehypePlugins={[[rehypeKatex, {
            throwOnError: false, strict: "ignore", trust: false, maxExpand: 1000, maxSize: 20,
          }]]}
          components={{
            ...mermaidComponents,
            a: ({ href, children }) => {
              const course = courseLaunchPath(href);
              if (course) return <CourseLaunchCard to={course} />;
              const appRoute = normalizeAppRoute(href);
              if (appRoute) return <AppRouteCard to={appRoute} label={extractText(children)} />;
              return href?.startsWith("#citation-") && citations.some((c) => c.index === Number(href.slice(10))) ? (
                <button
                  type="button"
                  className="num mx-0.5 inline-flex items-center justify-center rounded-[4px] bg-[var(--sidebar-active)] px-1 py-0.5 align-baseline text-[11px] font-bold leading-none text-[var(--sidebar-active-text)] transition-[transform,opacity] duration-150 ease-out hover:opacity-85 active:scale-[0.96]"
                  onClick={() => setSelected(Number(href.slice(10)))}
                >
                  {children}
                </button>
              ) : (
                <a href={href} target="_blank" rel="noreferrer">
                  {children}
                </a>
              );
            },
          }}
        >
          {normalizeDisplayMath(content)}
        </ReactMarkdown>
      </div>
      <CitationList citations={citations} selected={selected} onSelect={setSelected} />
    </>
  );
});
