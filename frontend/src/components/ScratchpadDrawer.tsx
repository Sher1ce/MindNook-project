import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useLocation } from "react-router-dom";
import { Check, Copy, Eye, FilePenLine, NotebookPen, Trash2, X } from "lucide-react";
import { api } from "../api/client";
import type { Subject } from "../api/types";
import { MarkdownAnswer } from "./MarkdownAnswer";
import { useQuickAsk } from "./quickAsk/QuickAskContext";
import { useToast } from "./Toast";

const STORAGE_KEY = "mindnook.scratchpad.v1";
const GLOBAL_SCOPE = "global";

interface ScratchpadEntry {
  content: string;
  label: string;
  updatedAt: number;
}

type ScratchpadStore = Record<string, ScratchpadEntry>;

function readStore(): ScratchpadStore {
  if (typeof window === "undefined") return {};
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return {};
    const parsed = JSON.parse(raw) as unknown;
    if (!parsed || typeof parsed !== "object") return {};
    return parsed as ScratchpadStore;
  } catch {
    return {};
  }
}

function writeStore(store: ScratchpadStore): void {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(store));
  } catch {
    // ignore storage quota errors
  }
}

function inferSubjectIdFromRoute(pathname: string, search: string): string | null {
  const fromQuery = new URLSearchParams(search).get("subject_id");
  if (fromQuery) return fromQuery;
  const parts = pathname.split("/").filter(Boolean);
  if ((parts[0] === "subjects" || parts[0] === "courses" || parts[0] === "learning") && parts[1]) {
    try {
      return decodeURIComponent(parts[1]);
    } catch {
      return parts[1];
    }
  }
  return null;
}

export interface ScratchpadDrawerProps {
  open: boolean;
  onClose: () => void;
}

/**
 * 演草纸 / 速记浮层（Scratchpad）：
 * - 约 380px 右侧滑出抽屉（.mn-drawer-right），支持 Ctrl+Shift+S / Alt+N 开关
 * - 自动按当前学科或「全局演草纸」隔离，实时持久化到 localStorage
 * - 一键切换「编辑 / 预览」（支持 Markdown 与 KaTeX 数学公式）
 */
export function ScratchpadDrawer({ open, onClose }: ScratchpadDrawerProps) {
  const { pathname, search } = useLocation();
  const { context } = useQuickAsk();
  const toast = useToast();

  const [store, setStore] = useState<ScratchpadStore>(readStore);
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [mode, setMode] = useState<"edit" | "preview">("edit");
  const [copied, setCopied] = useState(false);
  const [confirmClear, setConfirmClear] = useState(false);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  const detectedSubjectId = useMemo(
    () => context.subject_id || inferSubjectIdFromRoute(pathname, search),
    [context.subject_id, pathname, search],
  );

  const detectedSubjectName = useMemo(() => {
    if (!detectedSubjectId) return null;
    const match = subjects.find((item) => item.id === detectedSubjectId);
    if (match?.name) return match.name;
    if (context.subject_id === detectedSubjectId && context.label) return context.label;
    return store[`subject:${detectedSubjectId}`]?.label || "当前学科";
  }, [detectedSubjectId, subjects, context.subject_id, context.label, store]);

  const [activeScope, setActiveScope] = useState<string>(() =>
    detectedSubjectId ? `subject:${detectedSubjectId}` : GLOBAL_SCOPE,
  );

  useEffect(() => {
    if (!open) return;
    let active = true;
    void api.listSubjects()
      .then((list) => {
        if (active) setSubjects(list);
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, [open]);

  // 每次打开或切入具体学科时，自动聚焦该学科演草纸（否则留在全局演草纸）
  useEffect(() => {
    if (!open) return;
    setActiveScope(detectedSubjectId ? `subject:${detectedSubjectId}` : GLOBAL_SCOPE);
    setConfirmClear(false);
  }, [open, detectedSubjectId]);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        onClose();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  useEffect(() => {
    if (open && mode === "edit") {
      const id = window.setTimeout(() => textareaRef.current?.focus(), 60);
      return () => window.clearTimeout(id);
    }
  }, [open, mode, activeScope]);

  const tabs = useMemo(() => {
    const list: Array<{ key: string; label: string; hasContent: boolean; isCurrent?: boolean }> = [
      {
        key: GLOBAL_SCOPE,
        label: "全局演草纸",
        hasContent: Boolean(store[GLOBAL_SCOPE]?.content?.trim()),
      },
    ];
    const seen = new Set<string>([GLOBAL_SCOPE]);

    if (detectedSubjectId) {
      const key = `subject:${detectedSubjectId}`;
      seen.add(key);
      list.push({
        key,
        label: detectedSubjectName || "当前学科",
        hasContent: Boolean(store[key]?.content?.trim()),
        isCurrent: true,
      });
    }

    for (const [key, entry] of Object.entries(store)) {
      if (seen.has(key) || !entry?.content?.trim()) continue;
      seen.add(key);
      const subjectId = key.startsWith("subject:") ? key.slice("subject:".length) : "";
      const resolvedLabel = subjects.find((s) => s.id === subjectId)?.name || entry.label || "学科演草";
      list.push({
        key,
        label: resolvedLabel,
        hasContent: true,
      });
    }
    return list;
  }, [store, detectedSubjectId, detectedSubjectName, subjects]);

  const activeTab = tabs.find((tab) => tab.key === activeScope) ?? tabs[0];
  const currentContent = store[activeScope]?.content ?? "";

  const updateContent = useCallback(
    (nextText: string) => {
      const label = activeTab?.label || (activeScope === GLOBAL_SCOPE ? "全局演草纸" : "学科演草");
      setStore((prev) => {
        const next: ScratchpadStore = {
          ...prev,
          [activeScope]: {
            content: nextText,
            label,
            updatedAt: Date.now(),
          },
        };
        writeStore(next);
        return next;
      });
      setConfirmClear(false);
    },
    [activeScope, activeTab?.label],
  );

  const handleCopy = async () => {
    if (!currentContent.trim()) {
      toast("当前演草纸为空", "error");
      return;
    }
    try {
      await navigator.clipboard.writeText(currentContent);
      setCopied(true);
      toast("已复制演草内容", "success");
      window.setTimeout(() => setCopied(false), 1600);
    } catch {
      toast("复制失败，请手动选中复制");
    }
  };

  const handleClear = () => {
    if (!currentContent) return;
    if (!confirmClear) {
      setConfirmClear(true);
      return;
    }
    updateContent("");
    setConfirmClear(false);
    toast("已清空当前演草纸", "success");
  };

  if (!open) return null;

  return (
    <div
      role="dialog"
      aria-modal="false"
      aria-label="演草纸与速记"
      className="fixed inset-x-0 bottom-0 top-[var(--desktop-titlebar-height)] z-50 flex justify-end"
    >
      <div
        aria-hidden="true"
        onClick={onClose}
        className="mn-modal-backdrop flex-1 bg-black/15"
      />

      <aside className="mn-drawer-right flex h-full w-[min(380px,92vw)] flex-col border-l border-line bg-ground shadow-float">
        {/* 顶栏 */}
        <div className="flex items-center justify-between gap-2 border-b border-rule px-4 py-3">
          <div className="flex min-w-0 items-center gap-2">
            <NotebookPen size={15} className="shrink-0 text-accent" aria-hidden="true" />
            <h2 className="truncate font-sans text-[14px] font-semibold text-text">演草纸</h2>
          </div>

          <div className="flex shrink-0 items-center gap-1">
            <div role="tablist" aria-label="编辑或预览演草纸" className="segmented-track mr-1">
              <button
                type="button"
                role="tab"
                aria-selected={mode === "edit"}
                onClick={() => setMode("edit")}
                className="segmented-tab mn-press inline-flex h-6 items-center gap-1 px-2 text-[11px] font-medium"
              >
                <FilePenLine size={11} aria-hidden="true" />
                <span>编辑</span>
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={mode === "preview"}
                onClick={() => setMode("preview")}
                className="segmented-tab mn-press inline-flex h-6 items-center gap-1 px-2 text-[11px] font-medium"
              >
                <Eye size={11} aria-hidden="true" />
                <span>预览</span>
              </button>
            </div>

            <button
              type="button"
              aria-label="复制演草纸内容"
              title="复制"
              onClick={() => void handleCopy()}
              className="mn-press flex h-7 w-7 items-center justify-center rounded-control text-muted hover:bg-surface hover:text-text"
            >
              {copied ? <Check size={13} className="text-jade" aria-hidden="true" /> : <Copy size={13} aria-hidden="true" />}
            </button>

            <button
              type="button"
              aria-label={confirmClear ? "确认清空演草纸" : "清空当前演草纸"}
              title={confirmClear ? "再次点击确认清空" : "清空"}
              disabled={!currentContent}
              onClick={handleClear}
              onBlur={() => setConfirmClear(false)}
              className={`mn-press inline-flex h-7 items-center justify-center rounded-control text-[11px] transition-colors disabled:opacity-35 ${
                confirmClear
                  ? "bg-cinnabar-soft px-2 font-medium text-cinnabar"
                  : "w-7 text-muted hover:bg-surface hover:text-cinnabar"
              }`}
            >
              {confirmClear ? "确认清空" : <Trash2 size={13} aria-hidden="true" />}
            </button>

            <button
              type="button"
              aria-label="关闭演草纸"
              title="关闭 (Esc)"
              onClick={onClose}
              className="mn-press flex h-7 w-7 items-center justify-center rounded-control text-muted hover:bg-surface hover:text-text"
            >
              <X size={14} aria-hidden="true" />
            </button>
          </div>
        </div>

        {/* 学科 / 全局页签条 */}
        <div className="scrollbar-none flex items-center gap-1.5 overflow-x-auto border-b border-rule bg-right-pane px-3.5 py-2">
          {tabs.map((tab) => {
            const active = tab.key === activeScope;
            return (
              <button
                key={tab.key}
                type="button"
                onClick={() => {
                  setActiveScope(tab.key);
                  setConfirmClear(false);
                }}
                className={`mn-press inline-flex h-6 shrink-0 items-center gap-1.5 rounded-full border px-2.5 text-[11px] font-medium transition-colors ${
                  active
                    ? "border-accent/35 bg-accent-soft text-accent"
                    : "border-transparent bg-ground/70 text-muted hover:border-line hover:text-text"
                }`}
              >
                <span className="max-w-[120px] truncate">{tab.label}</span>
                {tab.hasContent && (
                  <span
                    aria-hidden="true"
                    className={`h-1.5 w-1.5 rounded-full ${active ? "bg-accent" : "bg-jade/75"}`}
                  />
                )}
              </button>
            );
          })}
        </div>

        {/* 便笺正文区：亮色纸面微对比 / 暗色沉墨纯底 */}
        <div className="min-h-0 flex-1 overflow-y-auto bg-canvas/80 p-4">
          {mode === "edit" ? (
            <textarea
              ref={textareaRef}
              aria-label={`${activeTab?.label ?? "演草纸"}草稿内容`}
              value={currentContent}
              onChange={(event) => updateContent(event.target.value)}
              placeholder={"随时写下推导草稿、公式或思路片段…\n\n支持 Markdown 与 KaTeX，例如：\n- 行内公式：$e^{i\\pi} + 1 = 0$\n- 块级公式：$$\\int_0^1 x^2\\,dx = \\frac{1}{3}$$"}
              className="h-full min-h-[280px] w-full resize-none border-0 bg-transparent p-0 font-sans text-[14px] leading-7 text-text placeholder:text-muted/65 focus:border-0 focus:outline-none"
              style={{ boxShadow: "none" }}
            />
          ) : currentContent.trim() ? (
            <div className="mn-page-enter">
              <MarkdownAnswer content={currentContent} />
            </div>
          ) : (
            <div className="flex h-full min-h-[220px] flex-col items-center justify-center text-center text-[13px] text-muted">
              <p>当前演草纸还没有内容</p>
              <button
                type="button"
                onClick={() => setMode("edit")}
                className="mn-press mt-2.5 text-[12px] font-medium text-accent hover:underline"
              >
                切回编辑开始速记
              </button>
            </div>
          )}
        </div>

        {/* 底部极简状态条 */}
        <div className="flex items-center justify-between gap-2 border-t border-rule bg-right-pane px-4 py-2 text-[11px] text-muted">
          <span className="truncate">支持 Markdown · $LaTeX$ 公式</span>
          <div className="flex shrink-0 items-center gap-2.5 tabular-nums">
            <span>{currentContent.length} 字</span>
            <span className="hidden sm:inline">Ctrl+Shift+S</span>
          </div>
        </div>
      </aside>
    </div>
  );
}
