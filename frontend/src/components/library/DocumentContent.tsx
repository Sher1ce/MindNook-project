import { useEffect, useMemo, useRef, useState } from "react";
import { ChevronDown, ChevronRight, FileWarning } from "lucide-react";
import {
  DEFAULT_VISIBLE_BLOCKS, highlightUnknown, initialTab, splitBlocks, UNKNOWN_MARK, visibleBlocks,
} from "../../utils/documentHealth";
import { MarkdownAnswer } from "../MarkdownAnswer";
import { Button } from "../Button";
import { Skeleton } from "../Skeleton";

/** 原文只读展示：保留换行，⟦?⟧ 用警告色标出来（不渲染 Markdown，避免"原文"被二次加工）。 */
function RawBlocks({ blocks }: { blocks: string[] }) {
  return (
    <div className="space-y-3">
      {blocks.map((block, index) => (
        <p key={index} className="whitespace-pre-wrap break-words text-[13px] leading-7 text-text">
          {highlightUnknown(block).map((part, partIndex) => part.unknown ? (
            <mark
              key={partIndex}
              title="未识别字形（原文此处无法辨认）"
              className="rounded bg-surface px-0.5 text-warning underline decoration-wavy underline-offset-2"
            >
              {part.text}
            </mark>
          ) : (
            <span key={partIndex}>{part.text}</span>
          ))}
        </p>
      ))}
    </div>
  );
}

/**
 * L2 结构化内容：净化正文按段落渲染（Markdown + KaTeX），默认折叠后段；可切原文只读。
 * 后端还没有净化正文时，切到「净化后」显示明确占位，而不是空白。
 */
export function DocumentContent({
  text, cleanText, loading, truncated, error, onRetry,
}: {
  text: string;
  cleanText: string | null;
  loading: boolean;
  truncated: boolean;
  error?: string;
  onRetry?: () => void;
}) {
  const [tab, setTab] = useState<"clean" | "raw">(() => initialTab(Boolean(cleanText)));
  const [visible, setVisible] = useState(DEFAULT_VISIBLE_BLOCKS);
  const userPickedTab = useRef(false);
  const hasClean = Boolean(cleanText);
  useEffect(() => {
    if (!userPickedTab.current && hasClean) setTab("clean");
  }, [hasClean]);

  const blocks = useMemo(() => splitBlocks(tab === "clean" ? (cleanText ?? "") : text), [tab, cleanText, text]);
  const { shown, remaining } = visibleBlocks(blocks, visible);
  const unknownCount = useMemo(() => (text.match(/⟦\?⟧/g) ?? []).length, [text]);

  return (
    <section aria-labelledby="content-title" className="rounded-panel border border-line bg-ground p-4">
      <div className="flex min-w-0 flex-wrap items-center gap-2">
        <h2 id="content-title" className="min-w-0 flex-1 text-sm font-medium text-text">内容</h2>
        <div role="tablist" aria-label="内容视图" className="flex min-w-0 items-center gap-1">
          <button
            type="button"
            role="tab"
            aria-selected={tab === "clean"}
            onClick={() => { userPickedTab.current = true; setTab("clean"); setVisible(DEFAULT_VISIBLE_BLOCKS); }}
            className={`inline-flex min-h-9 items-center rounded-control border px-3 text-[13px] ${tab === "clean" ? "border-accent bg-active text-text" : "border-line bg-ground text-muted hover:border-control"}`}
          >
            净化后
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={tab === "raw"}
            onClick={() => { userPickedTab.current = true; setTab("raw"); setVisible(DEFAULT_VISIBLE_BLOCKS); }}
            className={`inline-flex min-h-9 items-center rounded-control border px-3 text-[13px] ${tab === "raw" ? "border-accent bg-active text-text" : "border-line bg-ground text-muted hover:border-control"}`}
          >
            原文
          </button>
        </div>
      </div>

      <p className="mt-2 text-[13px] text-muted">
        {tab === "clean"
          ? "净化后正文：去掉 emoji / 页眉页脚 / 装饰符号，公式与代码原样保留。"
          : `原文只读：按抽取结果原样展示（可能含 Markdown 标记）${unknownCount > 0 ? `；${unknownCount} 处 ${UNKNOWN_MARK} 为未识别字形` : ""}。`}
        {truncated ? "（内容较长，已截断显示）" : ""}
      </p>

      <div className="mt-3">
        {loading ? (
          <div role="status" aria-label="正在加载正文"><Skeleton rows={4} /></div>
        ) : error ? (
          <div role="alert" className="flex flex-wrap items-center justify-between gap-3 rounded-row border border-negative/40 bg-surface px-4 py-3 text-sm text-negative">
            <span className="min-w-0 break-words">{error}</span>
            {onRetry && <Button variant="secondary" onClick={onRetry}>重试加载正文</Button>}
          </div>
        ) : tab === "clean" && !hasClean ? (
          <div className="flex items-start gap-2 rounded-row bg-surface px-4 py-3 text-[13px] leading-6 text-muted">
            <FileWarning size={15} aria-hidden="true" className="mt-0.5 shrink-0 text-warning" />
            <span className="min-w-0 break-words">
              这份资料还没有净化稿（老数据未回填清洗层）。先看「原文」；等后端回填后这里会自动显示净化正文。
            </span>
          </div>
        ) : tab === "clean" ? (
          // 净化正文按段落交给 Markdown 渲染（结构化，不直出原始长文）
          <div className="space-y-3">
            {shown.map((block, index) => (
              <div key={index} className="min-w-0"><MarkdownAnswer content={block} /></div>
            ))}
          </div>
        ) : (
          <RawBlocks blocks={shown} />
        )}
      </div>

      {remaining > 0 && (
        <button
          type="button"
          onClick={() => setVisible((count) => count + 20)}
          className="mt-4 inline-flex min-h-11 items-center gap-1 rounded-control border border-line bg-ground px-4 text-[13px] text-accent hover:border-control"
        >
          <ChevronDown size={14} aria-hidden="true" />展开更多（还有 {remaining} 段）
        </button>
      )}
      {remaining === 0 && blocks.length > DEFAULT_VISIBLE_BLOCKS && (
        <button
          type="button"
          onClick={() => setVisible(DEFAULT_VISIBLE_BLOCKS)}
          className="mt-4 inline-flex min-h-11 items-center gap-1 rounded-control px-2 text-[13px] text-muted hover:bg-surface"
        >
          <ChevronRight size={14} aria-hidden="true" />收起
        </button>
      )}
    </section>
  );
}
