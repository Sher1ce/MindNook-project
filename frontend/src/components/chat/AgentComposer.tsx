import { useRef, useState, type DragEvent, type RefObject } from "react";
import { ArrowUp, Globe, ImagePlus, Plus, Quote, Sparkles, X } from "lucide-react";
import type { Document, ResearchMode } from "../../api/types";
import { imageAccept } from "../../utils/imageFiles";
import type { ChatWebMode, WebUsage } from "../../utils/research";
import { Spinner } from "../Spinner";
import { stageKey, stageText } from "../ResearchTrace";
import { useToast } from "../Toast";
import { ScopeDocumentPicker } from "./ScopeDocumentPicker";
import type { StreamView } from "./useAgentChat";
import { usePastedImages } from "./usePastedImages";

interface AgentComposerProps {
  textareaRef: RefObject<HTMLTextAreaElement>;
  draft: string;
  onDraftChange: (value: string) => void;
  onSend: (payload?: { images?: string[]; quote?: string }) => void;
  quotedText?: string;
  onClearQuote?: () => void;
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
  quotedText = "",
  onClearQuote,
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
  const toast = useToast();
  const [scopeOpen, setScopeOpen] = useState(false);
  const [dragging, setDragging] = useState(false);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const {
    images,
    addFiles,
    handlePaste,
    removeImage,
    clearImages,
    hasReading,
    hasReadyImages,
    buildImageDataUrls,
  } = usePastedImages();

  const canSend = !disabled && !sending && !hasReading && (draft.trim().length > 0 || hasReadyImages || quotedText.trim().length > 0);

  function triggerSend() {
    if (disabled || sending) return;
    if (hasReading) {
      toast("图片正在读取中，请稍候");
      return;
    }
    const imageUrls = buildImageDataUrls();
    const quote = quotedText.trim();
    if (!draft.trim() && imageUrls.length === 0 && !quote) return;
    onSend({
      ...(imageUrls.length > 0 ? { images: imageUrls } : {}),
      ...(quote ? { quote } : {}),
    });
    clearImages();
    onClearQuote?.();
  }

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragging(false);
    if (disabled) return;
    const dropped = Array.from(event.dataTransfer.files ?? []).filter((f) => f.type.startsWith("image/"));
    if (dropped.length > 0) addFiles(dropped);
  }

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

      <div
        onDragOver={(event) => {
          if (disabled) return;
          if (Array.from(event.dataTransfer.types).includes("Files")) {
            event.preventDefault();
            setDragging(true);
          }
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={handleDrop}
        className={`rounded-[20px] border p-1.5 shadow-sm transition-shadow focus-within:shadow-md ${
          dragging ? "border-accent bg-accent/5" : "border-line/80 bg-surface/65"
        }`}
      >
        <div className="rounded-[14px] border border-line/90 bg-ground transition-colors focus-within:border-accent/50">
          <input
            ref={fileInputRef}
            type="file"
            accept={imageAccept}
            multiple
            className="hidden"
            onChange={(event) => {
              const picked = Array.from(event.target.files ?? []);
              event.target.value = "";
              if (picked.length > 0) addFiles(picked);
            }}
          />

          {images.length > 0 && (
            <div className="flex flex-wrap gap-2 px-3 pt-2.5">
              {images.map((item) => (
                <div
                  key={item.id}
                  className="group relative flex items-center gap-2 rounded-control border border-line bg-surface/60 p-1.5 pr-7"
                >
                  <img
                    src={item.previewUrl}
                    alt={item.file.name}
                    className="h-10 w-10 shrink-0 rounded object-cover"
                  />
                  <div className="min-w-0 max-w-[140px]">
                    <div className="truncate text-[11px] font-medium text-text">{item.file.name}</div>
                    <div className="flex items-center gap-1 text-[11px] text-muted">
                      {item.status === "reading" && (
                        <>
                          <Spinner />
                          <span>正在读取…</span>
                        </>
                      )}
                      {item.status === "ready" && <span className="text-accent">已附原图</span>}
                      {item.status === "error" && (
                        <span className="truncate text-warning" title={item.error}>
                          {item.error || "读取失败"}
                        </span>
                      )}
                    </div>
                  </div>
                  <button
                    type="button"
                    aria-label="移除图片"
                    onClick={() => removeImage(item.id)}
                    className="absolute right-1 top-1 flex h-5 w-5 items-center justify-center rounded-full text-muted transition-colors hover:bg-ground hover:text-text"
                  >
                    <X size={12} />
                  </button>
                </div>
              ))}
            </div>
          )}

          {quotedText.trim() && (
            <div className="mx-3 mt-2.5 flex items-start justify-between gap-2 rounded-control border-l-2 border-accent bg-surface/80 px-3 py-2 text-xs text-muted">
              <div className="flex min-w-0 items-start gap-1.5">
                <Quote size={13} className="mt-0.5 shrink-0 text-accent" />
                <p className="line-clamp-2 break-words text-text/85">{quotedText.trim()}</p>
              </div>
              {onClearQuote && (
                <button
                  type="button"
                  aria-label="取消引用"
                  onClick={onClearQuote}
                  className="flex h-5 w-5 shrink-0 items-center justify-center rounded-full text-muted hover:bg-ground hover:text-text"
                >
                  <X size={12} />
                </button>
              )}
            </div>
          )}

          <textarea
            ref={textareaRef}
            aria-label="输入问题"
            rows={2}
            className="agent-composer-field block max-h-44 min-h-[54px] w-full resize-none px-4 pt-3 pb-1 text-[15px] leading-relaxed text-text placeholder:text-muted/65"
            value={draft}
            disabled={disabled}
            placeholder="问任何学习问题，支持 Ctrl+V 粘贴图片…（Enter 发送，Shift+Enter 换行）"
            onChange={(event) => onDraftChange(event.target.value)}
            onPaste={handlePaste}
            onKeyDown={(event) => {
              if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
                event.preventDefault();
                triggerSend();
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

              <button
                type="button"
                disabled={disabled}
                onClick={() => fileInputRef.current?.click()}
                title="添加或粘贴图片（Ctrl+V）"
                className={`inline-flex h-7 items-center gap-1 rounded-control px-2 text-xs font-medium transition-colors ${
                  images.length > 0
                    ? "bg-accent/10 text-accent"
                    : "text-muted hover:bg-surface hover:text-text"
                }`}
              >
                <ImagePlus size={14} />
                <span>{images.length > 0 ? `${images.length} 张图片` : "图片"}</span>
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
                  <option value="web">联网补充</option>
                  <option value="auto">自动联网</option>
                </select>
              </label>

              {webMode !== "material" && (
                <span
                  className={`num px-1.5 text-[11px] ${exhausted ? "text-warning" : "text-muted/80"}`}
                  title={`今日联网研究次数：${usage.used}/${usage.limit}（建议每天最多 ${usage.limit} 次）`}
                >
                  联网 {usage.used}/{usage.limit}（建议每天最多{usage.limit}次）
                </span>
              )}
            </div>

            <button
              type="button"
              aria-label={sending ? "正在思考" : hasReading ? "正在读取图片" : "发送"}
              disabled={!canSend}
              onClick={triggerSend}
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
