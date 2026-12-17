import { useEffect, useMemo, useRef, useState, type DragEvent, type RefObject } from "react";
import { Link } from "react-router-dom";
import { ArrowUp, ExternalLink, Globe, ImagePlus, Quote, Square, X } from "lucide-react";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import type { ChatSkill, Document, ThoughtDetail } from "../../api/types";
import { imageAccept } from "../../utils/imageFiles";
import {
  COMPOSER_PREFILL_EVENT,
  consumePendingComposerPrefill,
  dataUrlToFile,
  type ComposerPrefillPayload,
} from "../../utils/nativeShare";
import type { ChatWebMode, WebUsage } from "../../utils/research";
import { Spinner } from "../Spinner";
import { useToast } from "../Toast";
import { attachmentPill, DockChoices, DockPopover } from "./ComposerDockControls";
import { ComposerModelPicker } from "./ComposerModelPicker";
import { ScopeDocumentPicker } from "./ScopeDocumentPicker";
import {
  buildTriggerOptions,
  ComposerTriggerMenu,
  detectComposerTrigger,
  getSlashCommand,
  SlashSkillIcon,
  type ComposerTrigger,
  type TriggerOption,
} from "./ComposerTriggerMenu";
import { usePastedImages } from "./usePastedImages";
import { uiSpring } from "./motion";

interface AgentComposerProps {
  sessionId: string;
  textareaRef: RefObject<HTMLTextAreaElement>;
  draft: string;
  onDraftChange: (value: string) => void;
  onSend: (payload?: {
    content?: string;
    images?: string[];
    quote?: string;
    skill?: ChatSkill;
    skillArgs?: Record<string, unknown>;
    onCommitted?: () => void;
  }) => void;
  quotedText?: string;
  onClearQuote?: () => void;
  sending: boolean;
  disabled: boolean;
  onCancel: () => void;
  documents: Document[];
  scope: string[];
  onScopeChange: (ids: string[]) => void;
  thoughtDetail: ThoughtDetail;
  onThoughtDetailChange: (detail: ThoughtDetail) => void;
  webMode: ChatWebMode;
  onWebModeChange: (mode: ChatWebMode) => void;
  usage: WebUsage;
  exhausted: boolean;
  unlimitedUsage: boolean;
}

const thoughtOptions = [
  { value: "minimal", label: "极简" },
  { value: "standard", label: "标准" },
  { value: "full", label: "完整轨迹" },
] as const;

const webOptions = [
  { value: "auto", label: "自动联网" },
  { value: "material", label: "仅用资料" },
  { value: "web", label: "联网补充" },
] as const;

export function AgentComposer({
  sessionId,
  textareaRef,
  draft,
  onDraftChange,
  onSend,
  quotedText = "",
  onClearQuote,
  sending,
  disabled,
  onCancel,
  documents,
  scope,
  onScopeChange,
  thoughtDetail,
  onThoughtDetailChange,
  webMode,
  onWebModeChange,
  usage,
  exhausted,
  unlimitedUsage,
}: AgentComposerProps) {
  const toast = useToast();
  const reduceMotion = useReducedMotion();
  const [dragging, setDragging] = useState(false);
  const [activeSkill, setActiveSkill] = useState<ChatSkill | null>(null);
  const [trigger, setTrigger] = useState<ComposerTrigger | null>(null);
  const [triggerIndex, setTriggerIndex] = useState(0);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const triggerOptions = useMemo(() => buildTriggerOptions(trigger, documents), [trigger, documents]);
  const triggerOpen = Boolean(trigger && triggerOptions.length > 0 && !disabled);
  const activeSkillMeta = activeSkill ? getSlashCommand(activeSkill) : null;

  useEffect(() => {
    setActiveSkill(null);
    setTrigger(null);
  }, [sessionId]);

  function syncTrigger(nextValue: string, cursor: number) {
    const found = detectComposerTrigger(nextValue, cursor);
    setTrigger(found);
    setTriggerIndex(0);
  }

  function applyTriggerOption(option: TriggerOption) {
    if (!trigger) return;
    const before = draft.slice(0, trigger.start);
    const after = draft.slice(trigger.end);
    const nextDraft = `${before}${after}`.replace(/^\s+/, "");
    if (option.kind === "command") {
      setActiveSkill(option.command.skill);
      onDraftChange(nextDraft);
      setTrigger(null);
      requestAnimationFrame(() => textareaRef.current?.focus());
      return;
    }
    const idsToAdd = option.kind === "subject" ? option.docIds : [option.document.id];
    const nextScope = [...new Set([...scope, ...idsToAdd])];
    onScopeChange(nextScope);
    onDraftChange(nextDraft);
    setTrigger(null);
    requestAnimationFrame(() => textareaRef.current?.focus());
  }

  const {
    images,
    addFiles,
    handlePaste,
    removeImage,
    clearImages,
    hasReading,
    hasReadyImages,
    buildImageDataUrls,
  } = usePastedImages(undefined, sessionId);

  const canSend =
    !disabled
    && !sending
    && !hasReading
    && (draft.trim().length > 0 || hasReadyImages || quotedText.trim().length > 0 || Boolean(activeSkill));

  const webLabel = webMode !== "auto" ? webOptions.find((option) => option.value === webMode)?.label : undefined;

  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`;
  }, [draft, textareaRef]);

  useEffect(() => {
    const applyPrefill = (payload: ComposerPrefillPayload | null) => {
      if (!payload) return;
      if (payload.text?.trim()) onDraftChange(payload.text.trim());
      if (payload.imageDataUrl) {
        const file = dataUrlToFile(payload.imageDataUrl, payload.fileName || "shared-image.jpg");
        if (file) addFiles([file]);
      }
      requestAnimationFrame(() => textareaRef.current?.focus());
    };
    applyPrefill(consumePendingComposerPrefill());
    const onPrefill = (event: Event) => {
      applyPrefill((event as CustomEvent<ComposerPrefillPayload>).detail ?? null);
    };
    window.addEventListener(COMPOSER_PREFILL_EVENT, onPrefill);
    return () => window.removeEventListener(COMPOSER_PREFILL_EVENT, onPrefill);
  }, [addFiles, onDraftChange, textareaRef]);

  function triggerSend() {
    if (disabled || sending) return;
    if (hasReading) {
      toast("图片正在读取中，请稍候");
      return;
    }
    const imageUrls = buildImageDataUrls();
    const quote = quotedText.trim();
    const trimmedDraft = draft.trim();
    if (!trimmedDraft && imageUrls.length === 0 && !quote && !activeSkill) return;
    const sent = images.filter((item) => item.status === "ready").map((item) => item.id);
    const skillToSend = activeSkill ?? undefined;
    const skillArgs = skillToSend
      ? {
          ...(trimmedDraft ? { query: trimmedDraft } : {}),
          ...(scope.length > 0 ? { document_ids: scope } : {}),
        }
      : undefined;
    const fallbackContent = !trimmedDraft && skillToSend ? getSlashCommand(skillToSend).defaultPrompt : undefined;

    onSend({
      ...(fallbackContent ? { content: fallbackContent } : {}),
      ...(imageUrls.length > 0 ? { images: imageUrls } : {}),
      ...(quote ? { quote } : {}),
      ...(skillToSend ? { skill: skillToSend, skillArgs } : {}),
      onCommitted: () => {
        clearImages(sent);
        if (quote) onClearQuote?.();
        setActiveSkill(null);
      },
    });
  }

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragging(false);
    if (disabled) return;
    const dropped = Array.from(event.dataTransfer.files ?? []).filter((f) => f.type.startsWith("image/"));
    if (dropped.length > 0) addFiles(dropped);
  }

  return (
    <div className="agent-composer editorial-ui relative mx-auto w-full min-w-0 max-w-[70ch]">
      {triggerOpen && trigger && (
        <ComposerTriggerMenu
          trigger={trigger}
          options={triggerOptions}
          activeIndex={Math.min(triggerIndex, triggerOptions.length - 1)}
          scope={scope}
          onHover={setTriggerIndex}
          onSelect={applyTriggerOption}
        />
      )}
      <div
        onDragOver={(event) => {
          if (disabled) return;
          if (Array.from(event.dataTransfer.types).includes("Files")) {
            event.preventDefault();
            setDragging(true);
          }
        }}
        onDragLeave={(event) => {
          if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setDragging(false);
        }}
        onDrop={handleDrop}
        data-dragging={dragging}
        className="agent-composer-shell editorial-surface relative min-w-0 rounded-[12px] border border-[var(--composer-border)] bg-ground"
      >
        {dragging && (
          <div
            role="status"
            className="pointer-events-none absolute inset-0 z-20 flex items-center justify-center rounded-[12px] border-2 border-dashed border-accent bg-ground/92 px-4 text-xs font-medium text-accent backdrop-blur-[1px]"
          >
            松开即可附加图片到当前提问
          </div>
        )}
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

        {(activeSkillMeta || scope.length > 0) && (
          <div className="mx-3 mt-2 flex flex-wrap items-center gap-1.5 sm:mx-3.5">
            {activeSkillMeta && (
              <span
                role="status"
                aria-label={`当前技能：${activeSkillMeta.trigger}`}
                className="inline-flex h-6 max-w-full items-center gap-1.5 rounded-full border border-accent/25 bg-accent-soft pl-2 pr-1 text-[12px] font-medium text-accent"
              >
                <SlashSkillIcon skill={activeSkillMeta.skill} size={12} />
                <span className="truncate">
                  {activeSkillMeta.trigger} · {activeSkillMeta.label}
                </span>
                <button
                  type="button"
                  aria-label={`取消技能 ${activeSkillMeta.trigger}`}
                  disabled={disabled}
                  onClick={() => {
                    setActiveSkill(null);
                    textareaRef.current?.focus({ preventScroll: true });
                  }}
                  className="grid h-4 w-4 shrink-0 place-items-center rounded-full text-accent transition-opacity hover:opacity-75 disabled:opacity-50"
                >
                  <X size={11} aria-hidden="true" />
                </button>
              </span>
            )}
            {scope.map((docId, index) => {
              const title = documents.find((doc) => doc.id === docId)?.title || `资料 ${index + 1}`;
              return (
                <span
                  key={docId}
                  className="inline-flex h-6 max-w-[200px] items-center gap-1 rounded-full border border-line bg-surface pl-2 pr-1 text-[12px] text-text"
                >
                  <span className="truncate" title={title}>@{title}</span>
                  <button
                    type="button"
                    aria-label={`移除资料 ${title}`}
                    disabled={disabled}
                    onClick={() => {
                      onScopeChange(scope.filter((item) => item !== docId));
                      textareaRef.current?.focus({ preventScroll: true });
                    }}
                    className="grid h-4 w-4 shrink-0 place-items-center rounded-full text-muted hover:text-text disabled:opacity-50"
                  >
                    <X size={11} aria-hidden="true" />
                  </button>
                </span>
              );
            })}
          </div>
        )}

        {images.length > 0 && (
          <div className="flex flex-wrap gap-2 px-3 pt-2.5">
            <AnimatePresence initial={false}>
              {images.map((item) => (
                <motion.div
                  key={item.id}
                  layout={reduceMotion ? false : "position"}
                  initial={{ opacity: 0, y: reduceMotion ? 0 : 4 }}
                  animate={{ opacity: 1, y: 0 }}
                  exit={{ opacity: 0, scale: reduceMotion ? 1 : 0.97, pointerEvents: "none" }}
                  transition={uiSpring}
                  className="relative flex min-w-0 max-w-full items-center gap-2 rounded-control bg-surface p-1.5 pr-8"
                >
                  <img
                    src={item.previewUrl}
                    alt={item.file.name}
                    className="h-10 w-10 shrink-0 rounded-row object-cover"
                  />
                  <div className="min-w-0 max-w-[140px]">
                    <div className="truncate text-[13px] font-medium text-text">{item.file.name}</div>
                    <div className="flex items-center gap-1 text-[12px] text-muted">
                      {item.status === "reading" && (
                        <>
                          <Spinner />
                          <span>正在读取…</span>
                        </>
                      )}
                      {item.status === "ready" && <span className="text-accent">已附原图</span>}
                      {item.status === "error" && (
                        <span className="truncate text-amber" title={item.error}>
                          {item.error || "读取失败"}
                        </span>
                      )}
                    </div>
                  </div>
                  <button
                    type="button"
                    aria-label="移除图片"
                    onClick={() => removeImage(item.id)}
                    className="editorial-press absolute right-1 top-1 flex h-6 w-6 items-center justify-center rounded-control text-muted hover:bg-ground hover:text-text"
                  >
                    <X size={12} />
                  </button>
                </motion.div>
              ))}
            </AnimatePresence>
          </div>
        )}

        {quotedText.trim() && (
          <div className="mx-3 mt-2.5 flex min-w-0 items-start justify-between gap-2 rounded-control bg-surface px-3 py-2 text-[13px] text-muted">
            <div className="flex min-w-0 items-start gap-1.5">
              <Quote size={13} className="mt-0.5 shrink-0 text-accent" />
              <p className="line-clamp-2 text-text [overflow-wrap:anywhere]">{quotedText.trim()}</p>
            </div>
            {onClearQuote && (
              <button
                type="button"
                aria-label="取消引用"
                onClick={onClearQuote}
                className="editorial-press flex h-6 w-6 shrink-0 items-center justify-center rounded-control text-muted hover:bg-ground hover:text-text"
              >
                <X size={12} />
              </button>
            )}
          </div>
        )}

        <textarea
          ref={textareaRef}
          aria-label="输入问题"
          rows={1}
          className="agent-composer-field peer block max-h-[200px] min-h-[38px] w-full resize-none overflow-y-auto px-3.5 pb-1.5 pt-2.5 text-[14px] leading-relaxed text-text caret-accent placeholder:text-muted sm:px-4 sm:text-[15px]"
          value={draft}
          placeholder={
            activeSkillMeta
              ? `${activeSkillMeta.trigger}：输入主题或直接回车发送…`
              : "问一个学习问题，输入 / 技能指令、@ 绑定资料，或粘贴图片…"
          }
          onBlur={() => setTrigger(null)}
          onChange={(event) => {
            const nextValue = event.target.value;
            onDraftChange(nextValue);
            syncTrigger(nextValue, event.target.selectionStart ?? nextValue.length);
          }}
          onPaste={handlePaste}
          onKeyDown={(event) => {
            if (triggerOpen && !event.nativeEvent.isComposing) {
              if (event.key === "ArrowDown") {
                event.preventDefault();
                setTriggerIndex((i) => (i + 1) % triggerOptions.length);
                return;
              }
              if (event.key === "ArrowUp") {
                event.preventDefault();
                setTriggerIndex((i) => (i - 1 + triggerOptions.length) % triggerOptions.length);
                return;
              }
              if (event.key === "Escape") {
                event.preventDefault();
                setTrigger(null);
                return;
              }
              if (event.key === "Enter" || event.key === "Tab") {
                event.preventDefault();
                const chosen = triggerOptions[Math.min(triggerIndex, triggerOptions.length - 1)];
                if (chosen) applyTriggerOption(chosen);
                return;
              }
            }
            if (event.key === "Backspace" && !draft && activeSkill) {
              setActiveSkill(null);
              return;
            }
            if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
              if (sending) return;
              event.preventDefault();
              triggerSend();
            }
          }}
        />

        <div className="mx-3 flex flex-nowrap items-center justify-between gap-1.5 border-t border-rule/70 px-0.5 py-1.5">
          <div className="flex min-w-0 flex-1 flex-nowrap items-center gap-1">
            <button
              type="button"
              disabled={disabled}
              onClick={() => {
                const next = draft.startsWith("/") ? draft : `/${draft}`;
                onDraftChange(next);
                syncTrigger(next, 1);
                requestAnimationFrame(() => {
                  textareaRef.current?.focus();
                  textareaRef.current?.setSelectionRange(1, 1);
                });
              }}
              title="技能指令（/画图 /出题 /总结 /建课 /错题抽查）"
              className={`${attachmentPill} shrink-0 whitespace-nowrap ${
                activeSkill
                  ? "bg-accent-soft text-accent"
                  : "text-muted hover:bg-surface hover:text-text"
              }`}
            >
              <span className="font-mono font-semibold text-accent">/</span>
              <span>指令</span>
            </button>

            <DockPopover
              label={scope.length ? `@ ${scope.length} 份` : "@ 资料"}
              active={scope.length > 0}
              disabled={disabled}
            >
              <p className="mb-2 text-[12px] text-muted">随时增删或清空参考资料范围，不重开当前会话。</p>
              <ScopeDocumentPicker documents={documents} value={scope} onChange={onScopeChange} disabled={disabled} />
            </DockPopover>

            <button
              type="button"
              disabled={disabled}
              onClick={() => fileInputRef.current?.click()}
              title="添加图片或拍题（支持 Ctrl+V 粘贴）"
              aria-label="图片/拍题"
              className={`${attachmentPill} shrink-0 whitespace-nowrap ${
                images.length > 0
                  ? "bg-accent-soft text-accent"
                  : "text-muted hover:bg-surface hover:text-text"
              }`}
            >
              <ImagePlus size={13} aria-hidden="true" className="shrink-0" />
              <span>图片/拍题</span>
              {images.length > 0 && <span className="tabular-nums">({images.length})</span>}
            </button>

            <DockPopover
              label={webLabel ?? "联网"}
              active={Boolean(webLabel)}
              icon={<Globe size={13} className="shrink-0" />}
              disabled={disabled}
            >
              <DockChoices title="联网策略" value={webMode} choices={webOptions} onChange={onWebModeChange} />
              <p className={"mt-2 text-[12px] tabular-nums " + (exhausted ? "text-amber" : "text-muted")}>
                {unlimitedUsage ? "个人密钥 · 不限次" : `今日联网 ${usage.used} / ${usage.limit}`}
              </p>
              <div className="mt-2 flex flex-wrap items-center justify-between gap-2 border-t border-line pt-2 text-[12px]">
                <Link to="/settings?tab=llm" className="font-medium text-accent hover:underline">
                  去设置配置 Tavily →
                </Link>
                <a
                  href="https://app.tavily.com/home"
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 text-muted hover:text-text hover:underline"
                >
                  免费领 Key <ExternalLink size={11} aria-hidden="true" />
                </a>
              </div>
            </DockPopover>
          </div>

          <div className="flex shrink-0 flex-nowrap items-center gap-1.5">
            <ComposerModelPicker
              disabled={disabled}
              thoughtDetail={thoughtDetail}
              thoughtOptions={thoughtOptions}
              onThoughtDetailChange={onThoughtDetailChange}
            />
            <motion.button
              type="button"
              aria-label={sending ? "停止生成" : hasReading ? "正在读取图片" : "发送"}
              disabled={!sending && !canSend}
              onClick={sending ? onCancel : triggerSend}
              whileTap={reduceMotion || (!sending && !canSend) ? undefined : { scale: 0.96 }}
              transition={uiSpring}
              className="relative grid h-8 min-h-8 w-8 shrink-0 place-items-center rounded-[8px] bg-accent text-accent-ink after:absolute after:-inset-1 after:rounded-[10px] after:content-[''] hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-40"
            >
              <AnimatePresence initial={false}>
                <motion.span
                  key={sending ? "stop" : "send"}
                  aria-hidden="true"
                  className="col-start-1 row-start-1"
                  initial={{ opacity: 0, scale: reduceMotion ? 1 : 0.86 }}
                  animate={{ opacity: 1, scale: 1 }}
                  exit={{ opacity: 0, scale: reduceMotion ? 1 : 0.86 }}
                  transition={uiSpring}
                >
                  {sending ? <Square size={14} fill="currentColor" /> : <ArrowUp size={16} />}
                </motion.span>
              </AnimatePresence>
            </motion.button>
          </div>
        </div>
      </div>
    </div>
  );
}
