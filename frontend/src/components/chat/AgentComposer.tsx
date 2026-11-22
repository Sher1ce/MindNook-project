import { useState, type RefObject } from "react";
import { ArrowUp, Globe, Plus, Sparkles } from "lucide-react";
import type { Document, ResearchMode } from "../../api/types";
import type { ChatWebMode, WebUsage } from "../../utils/research";
import { Spinner } from "../Spinner";
import { stageKey, stageText } from "../ResearchTrace";
import { ScopeDocumentPicker } from "./ScopeDocumentPicker";
import type { StreamView } from "./useAgentChat";

interface AgentComposerProps {
  textareaRef: RefObject<HTMLTextAreaElement>;
  draft: string;
  onDraftChange: (value: string) => void;
  onSend: () => void;
  sending: boolean;
  disabled: boolean;
  stream: StreamView | null;
  documents: Document[];
  scope: string[];
  onScopeChange: (ids: string[]) => void;
  answerMode: ResearchMode;
  onAnswerModeChange: (mode: ResearchMode) => void;
  webMode: ChatWebMode;
  onWebModeChange: (mode: ChatWebMode) => void;
  usage: WebUsage;
  exhausted: boolean;
}

/** Antigravity 风格一体化底部输入卡片：工具切换收进输入框内左下角，发送按钮收在右下角。 */
export function AgentComposer({
  textareaRef,
  draft,
  onDraftChange,
  onSend,
  sending,
  disabled,
  stream,
  documents,
  scope,
  onScopeChange,
  answerMode,
  onAnswerModeChange,
  webMode,
  onWebModeChange,
  usage,
  exhausted,
}: AgentComposerProps) {
  const [scopeOpen, setScopeOpen] = useState(false);

  return (
    <div className="relative mx-auto w-full max-w-3xl">
      {stream && (
        <div
          role="status"
          aria-live="polite"
          className="mb-2 flex items-center gap-2 rounded-row border border-line bg-surface/80 px-3 py-1.5 text-xs text-muted"
        >
          <Spinner />
          <span key={`${stageKey(stream.activeStage)}-${stream.phase}`} className="min-w-0 truncate animate-fade-in">
            {stream.phase === "fallback"
              ? "正在生成回答…"
              : stream.activeStage
                ? stageText(stream.activeStage)
                : "正在思考…"}
          </span>
        </div>
      )}

      {scopeOpen && (
        <div className="animate-popover-up mb-2 rounded-panel border border-line bg-ground p-3 shadow-float">
          <div className="mb-2 flex items-center justify-between">
            <span className="text-xs font-medium text-text">限定参考资料与用途备注（不选则检索全部资料）</span>
            <button
              type="button"
              onClick={() => setScopeOpen(false)}
              className="text-xs text-accent hover:underline"
            >
              完成
            </button>
          </div>
          <ScopeDocumentPicker documents={documents} value={scope} onChange={onScopeChange} disabled={disabled} />
        </div>
      )}

      <div className="rounded-[20px] border border-line/80 bg-surface/65 p-1.5 shadow-sm transition-shadow focus-within:shadow-md">
        <div className="rounded-[14px] border border-line/90 bg-ground transition-colors focus-within:border-accent/50">
          <textarea
            ref={textareaRef}
            aria-label="输入问题"
            rows={2}
            className="agent-composer-field block max-h-44 min-h-[54px] w-full resize-none px-4 pt-3 pb-1 text-[15px] leading-relaxed text-text placeholder:text-muted/65"
            value={draft}
            disabled={disabled}
            placeholder="问任何学习问题，或结合资料提问…（Enter 发送，Shift+Enter 换行）"
            onChange={(event) => onDraftChange(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
                event.preventDefault();
                onSend();
              }
            }}
          />
          <div className="flex flex-wrap items-center justify-between gap-2 px-3 pb-2 pt-1">
            <div className="flex flex-wrap items-center gap-1.5">
              <button
                type="button"
                disabled={disabled}
                onClick={() => setScopeOpen((v) => !v)}
                title="选择参考资料范围"
                className={`inline-flex h-7 items-center gap-1 rounded-control px-2 text-xs font-medium transition-colors ${
                  scope.length > 0 || scopeOpen
                    ? "bg-accent/10 text-accent"
                    : "text-muted hover:bg-surface hover:text-text"
                }`}
              >
                <Plus size={14} />
                <span>{scope.length > 0 ? `${scope.length} 份资料` : "参考资料"}</span>
              </button>

              <label className="inline-flex h-7 items-center gap-1 rounded-control px-2 text-xs text-muted hover:bg-surface hover:text-text">
                <Sparkles size={13} aria-hidden="true" className="shrink-0" />
                <select
                  aria-label="回答模式"
                  disabled={disabled}
                  value={answerMode}
                  onChange={(event) => onAnswerModeChange(event.target.value as ResearchMode)}
                  className="agent-composer-field cursor-pointer py-0 pl-0 pr-4 text-xs font-medium text-inherit"
                >
                  <option value="auto">自动模式</option>
                  <option value="material">资料答疑</option>
                  <option value="tutor">解题辅导</option>
                </select>
              </label>

              <label className="inline-flex h-7 items-center gap-1 rounded-control px-2 text-xs text-muted hover:bg-surface hover:text-text">
                <Globe size={13} aria-hidden="true" className="shrink-0" />
                <select
                  aria-label="联网模式"
                  disabled={disabled}
                  value={webMode}
                  onChange={(event) => onWebModeChange(event.target.value as ChatWebMode)}
                  className="agent-composer-field cursor-pointer py-0 pl-0 pr-4 text-xs font-medium text-inherit"
                >
                  <option value="material">仅用资料</option>
                  <option value="supplement">联网补充</option>
                  <option value="auto">自动联网</option>
                </select>
              </label>

              {webMode !== "material" && (
                <span
                  className={`num px-1.5 text-[11px] ${exhausted ? "text-warning" : "text-muted/80"}`}
                  title="今日联网研究次数"
                >
                  联网 {usage.used}/{usage.limit}
                </span>
              )}
            </div>

            <button
              type="button"
              aria-label={sending ? "正在思考" : "发送"}
              disabled={disabled || sending || !draft.trim()}
              onClick={onSend}
              className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-accent text-accent-ink transition-opacity hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-35"
            >
              <ArrowUp size={16} aria-hidden="true" />
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
