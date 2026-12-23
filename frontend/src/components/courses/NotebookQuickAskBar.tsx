import { useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { useNavigate } from "react-router-dom";
import { ArrowUp, Loader2, Sparkles } from "lucide-react";
import { api } from "../../api/client";
import { useToast } from "../Toast";

interface NotebookQuickAskBarProps {
  subjectId: string;
  subjectName: string;
  materialCount: number;
}

/**
 * 底部就地输入框：
 * 固定在笔记本内容区下方，发送时自动创建归属本笔记本（`subject_id` + `scope_mode: "auto"`）的新会话，
 * 并携带首条问题直达 `/chat?session=...&prompt=...`，零重复选资料。
 */
export function NotebookQuickAskBar({
  subjectId,
  subjectName,
  materialCount,
}: NotebookQuickAskBarProps) {
  const navigate = useNavigate();
  const toast = useToast();
  const [prompt, setPrompt] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  async function submitPrompt() {
    const trimmed = prompt.trim();
    if (!trimmed || submitting) return;
    setSubmitting(true);
    try {
      const title = trimmed.length > 24 ? `${trimmed.slice(0, 24)}…` : trimmed;
      const created = await api.createSession([], title, {
        subject_id: subjectId,
        scope_mode: "auto",
      });
      window.dispatchEvent(new CustomEvent("ai-learner:sessions-changed", { detail: { source: "notebook" } }));
      setPrompt("");
      navigate(`/chat?session=${encodeURIComponent(created.id)}&prompt=${encodeURIComponent(trimmed)}`);
    } catch (cause) {
      toast(cause);
    } finally {
      setSubmitting(false);
    }
  }

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    void submitPrompt();
  }

  function handleKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      void submitPrompt();
    }
  }

  return (
    <div className="sticky bottom-3 z-10 pt-2">
      <form
        onSubmit={handleSubmit}
        className="rounded-panel border border-composer-border bg-ground px-3.5 py-2.5 transition-colors focus-within:border-accent"
        style={{ boxShadow: "var(--shadow-float)" }}
      >
        <div className="mb-1.5 flex items-center justify-between gap-2 text-[11px] text-muted">
          <span className="inline-flex items-center gap-1.5 truncate">
            <Sparkles size={12} className="shrink-0 text-accent" aria-hidden="true" />
            <span className="truncate">
              在「{subjectName}」笔记本中提问
              {materialCount > 0 ? ` · 自动关联 ${materialCount} 份资料` : " · 自动绑定本笔记本上下文"}
            </span>
          </span>
          <span className="hidden shrink-0 sm:inline">Enter 发送 · Shift+Enter 换行</span>
        </div>

        <div className="flex items-end gap-2">
          <textarea
            ref={textareaRef}
            rows={1}
            value={prompt}
            disabled={submitting}
            onChange={(e) => {
              setPrompt(e.target.value);
              const el = e.target;
              el.style.height = "auto";
              el.style.height = `${Math.min(el.scrollHeight, 120)}px`;
            }}
            onKeyDown={handleKeyDown}
            placeholder={`向「${subjectName}」提问、梳理讲义重点或发起测验…`}
            className="max-h-[120px] min-h-[28px] flex-1 resize-none bg-transparent py-1 text-[14px] leading-snug text-text placeholder:text-muted/70 focus:outline-none"
          />
          <button
            type="submit"
            disabled={!prompt.trim() || submitting}
            aria-label="发送问题并进入对话"
            title="发送问题并进入对话"
            className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-control bg-accent text-accent-ink transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-40"
          >
            {submitting ? (
              <Loader2 size={15} className="animate-spin" aria-hidden="true" />
            ) : (
              <ArrowUp size={15} aria-hidden="true" />
            )}
          </button>
        </div>
      </form>
    </div>
  );
}
