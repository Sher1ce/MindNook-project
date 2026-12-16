import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type DragEvent, type ReactNode, type RefObject } from "react";
import { Link } from "react-router-dom";
import { ArrowUp, ChevronDown, ExternalLink, Globe, ImagePlus, PenTool, Plus, Quote, Sparkles, Square, X } from "lucide-react";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import type { Document, ResearchMode, ResponseStyle, ThoughtDetail } from "../../api/types";
import { imageAccept } from "../../utils/imageFiles";
import { CHAT_MODES, type ChatWebMode, type WebUsage } from "../../utils/research";
import { Spinner } from "../Spinner";
import { useToast } from "../Toast";
import { ScopeDocumentPicker } from "./ScopeDocumentPicker";
import { buildTriggerOptions, ComposerTriggerMenu, detectComposerTrigger, type ComposerTrigger, type TriggerOption } from "./ComposerTriggerMenu";
import { usePastedImages } from "./usePastedImages";
import { uiSpring } from "./motion";

interface AgentComposerProps {
  sessionId: string;
  textareaRef: RefObject<HTMLTextAreaElement>;
  draft: string;
  onDraftChange: (value: string) => void;
  onSend: (payload?: { images?: string[]; quote?: string; onCommitted?: () => void }) => void;
  quotedText?: string;
  onClearQuote?: () => void;
  sending: boolean;
  disabled: boolean;
  onCancel: () => void;
  documents: Document[];
  scope: string[];
  onScopeChange: (ids: string[]) => void;
  answerMode: ResearchMode;
  onAnswerModeChange: (mode: ResearchMode) => void;
  responseStyle: ResponseStyle;
  onResponseStyleChange: (style: ResponseStyle) => void;
  thoughtDetail: ThoughtDetail;
  onThoughtDetailChange: (detail: ThoughtDetail) => void;
  webMode: ChatWebMode;
  onWebModeChange: (mode: ChatWebMode) => void;
  usage: WebUsage;
  exhausted: boolean;
  unlimitedUsage: boolean;
}

const attachmentPill = "editorial-press inline-flex min-h-9 min-w-0 items-center gap-1.5 rounded-control px-2 text-[13px] font-medium disabled:opacity-50";
const responseOptions = [
  { value: "auto", label: "智能" },
  { value: "concise", label: "简洁数学风" },
  { value: "detailed", label: "贴心详解风" },
  { value: "visual", label: "画图演示" },
] as const;
const thoughtOptions = [
  { value: "minimal", label: "极简" }, { value: "standard", label: "标准" }, { value: "full", label: "完整轨迹" },
] as const;
const webOptions = [
  { value: "auto", label: "自动联网" }, { value: "material", label: "仅用资料" }, { value: "web", label: "联网补充" },
] as const;

function DockPopover({ label, icon, active = false, disabled, children }: {
  label: string;
  icon?: ReactNode;
  active?: boolean;
  disabled: boolean;
  children: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const reduceMotion = useReducedMotion();
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const panelId = useId();
  useLayoutEffect(() => {
    const anchor = root.current;
    const popover = panel.current;
    const composer = anchor?.closest(".agent-composer");
    if (!open || !anchor || !popover || !composer) return;

    const align = () => {
      const right = Math.min(composer.getBoundingClientRect().right, document.documentElement.clientWidth);
      const left = anchor.getBoundingClientRect().left;
      const width = popover.getBoundingClientRect().width;
      popover.style.setProperty("--agent-dock-offset", `${Math.min(0, right - left - width)}px`);
    };

    align();
    const resize = new ResizeObserver(align);
    resize.observe(composer);
    resize.observe(anchor);
    return () => resize.disconnect();
  }, [open]);
  useEffect(() => {
    if (!open) return;
    const clickOutside = (event: PointerEvent) => {
      if (event.target instanceof Node && !root.current?.contains(event.target)) setOpen(false);
    };
    document.addEventListener("pointerdown", clickOutside);
    return () => document.removeEventListener("pointerdown", clickOutside);
  }, [open]);
  return (
    <div ref={root} className="relative min-w-0" onKeyDown={(event) => {
      if (!open) return;
      if (event.key === "Tab") {
        requestAnimationFrame(() => {
          if (!root.current?.contains(document.activeElement)) setOpen(false);
        });
      } else if (event.key === "Escape") {
        event.stopPropagation();
        setOpen(false);
        trigger.current?.focus();
      }
    }}>
      <button type="button" ref={trigger} aria-expanded={open} aria-controls={open ? panelId : undefined} disabled={disabled}
        title={label}
        className={`${attachmentPill} max-w-full aria-expanded:bg-active ${active
          ? "agent-context-active bg-active text-accent"
          : "text-muted hover:bg-surface hover:text-text"}`}
        onClick={() => setOpen((value) => !value)}>
        {icon}<span className="truncate">{label}</span><ChevronDown size={12} aria-hidden="true" className="shrink-0" />
      </button>
      <AnimatePresence>
      {open && <motion.div ref={panel} id={panelId} className="agent-dock-popover rounded-panel border border-line bg-ground p-3 text-text shadow-float"
        initial={{ opacity: 0, y: reduceMotion ? 0 : 4 }} animate={{ opacity: 1, y: 0 }}
        exit={{ opacity: 0, y: reduceMotion ? 0 : 4, pointerEvents: "none" }} transition={uiSpring}>
        {children}
      </motion.div>}
      </AnimatePresence>
    </div>
  );
}

function DockChoices<T extends string>({ title, value, choices, onChange, segmented = false }: {
  title: string;
  value: T;
  choices: readonly { value: T; label: string }[];
  onChange: (value: T) => void;
  segmented?: boolean;
}) {
  const name = useId();
  return (
    <fieldset className="min-w-0">
      <legend className="mb-1.5 text-[12px] font-medium text-muted">{title}</legend>
      <div className={segmented ? "flex gap-1 rounded-control bg-surface p-1" : "flex flex-wrap gap-1"}>
        {choices.map((option) => (
          <label key={option.value} className={segmented ? "min-w-0 flex-1 cursor-pointer" : "cursor-pointer"}>
            <input type="radio" name={name} value={option.value} checked={value === option.value}
              onChange={() => onChange(option.value)} className="peer sr-only" />
            <span
              className={segmented
                ? "flex min-h-7 items-center justify-center whitespace-nowrap rounded-control border border-transparent px-2 text-[12px] font-medium text-muted transition-colors hover:text-text peer-checked:border-line peer-checked:bg-ground peer-checked:text-text peer-checked:shadow-sm peer-focus-visible:outline peer-focus-visible:outline-accent"
                : "flex min-h-8 items-center rounded-control px-2 text-[13px] hover:bg-surface peer-checked:bg-active peer-checked:text-accent peer-focus-visible:outline peer-focus-visible:outline-accent"
              }
            >
              {option.label}
            </span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}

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
  answerMode,
  onAnswerModeChange,
  responseStyle,
  onResponseStyleChange,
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
  const [mobileToolsOpen, setMobileToolsOpen] = useState(false);
  const [focused, setFocused] = useState(false);
  const [trigger, setTrigger] = useState<ComposerTrigger | null>(null);
  const [triggerIndex, setTriggerIndex] = useState(0);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const triggerOptions = useMemo(() => buildTriggerOptions(trigger, documents), [trigger, documents]);
  const triggerOpen = Boolean(trigger && triggerOptions.length > 0 && !disabled);

  function syncTrigger(nextValue: string, cursor: number) {
    const found = detectComposerTrigger(nextValue, cursor);
    setTrigger(found);
    setTriggerIndex(0);
  }

  function applyTriggerOption(option: TriggerOption) {
    if (!trigger) return;
    const before = draft.slice(0, trigger.start);
    const after = draft.slice(trigger.end);
    if (option.kind === "command") {
      if (option.command.responseStyle) onResponseStyleChange(option.command.responseStyle);
      const nextDraft = `${before}${option.command.template}${after}`;
      onDraftChange(nextDraft);
      setTrigger(null);
      const caret = before.length + option.command.template.length;
      requestAnimationFrame(() => {
        textareaRef.current?.focus();
        textareaRef.current?.setSelectionRange(caret, caret);
      });
      return;
    }
    const idsToAdd = option.kind === "subject" ? option.docIds : [option.document.id];
    const nextScope = [...new Set([...scope, ...idsToAdd])];
    onScopeChange(nextScope);
    const nextDraft = `${before}${after}`.replace(/^\s+/, "");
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

  const canSend = !disabled && !sending && !hasReading && (draft.trim().length > 0 || hasReadyImages || quotedText.trim().length > 0);
  const modeLabel = answerMode !== "auto" ? CHAT_MODES.find((option) => option.value === answerMode)?.label : undefined;
  const responseLabel = responseStyle !== "auto" ? responseOptions.find((option) => option.value === responseStyle)?.label : undefined;
  const thoughtLabel = thoughtDetail !== "standard" ? thoughtOptions.find((option) => option.value === thoughtDetail)?.label : undefined;
  const webLabel = webMode !== "auto" ? webOptions.find((option) => option.value === webMode)?.label : undefined;
  const contextTokens = [
    ...scope.map((id, index) => ({
      key: `document-${id}`,
      label: documents.find((doc) => doc.id === id)?.title || `资料 ${index + 1}`,
      remove: () => onScopeChange(scope.filter((item) => item !== id)),
    })),
    { key: "mode", label: modeLabel, remove: () => onAnswerModeChange("auto") },
    { key: "response", label: responseLabel, remove: () => onResponseStyleChange("auto") },
    { key: "thought", label: thoughtLabel, remove: () => onThoughtDetailChange("standard") },
    { key: "web", label: webLabel, remove: () => onWebModeChange("auto") },
  ].filter((token) => token.label);

  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`;
  }, [draft, textareaRef]);

  function triggerSend() {
    if (disabled || sending) return;
    if (hasReading) {
      toast("图片正在读取中，请稍候");
      return;
    }
    const imageUrls = buildImageDataUrls();
    const quote = quotedText.trim();
    if (!draft.trim() && imageUrls.length === 0 && !quote) return;
    const sent = images.filter((item) => item.status === "ready").map((item) => item.id);
    onSend({
      onCommitted: () => {
        clearImages(sent);
        if (quote) onClearQuote?.();
      },
      ...(imageUrls.length > 0 ? { images: imageUrls } : {}),
      ...(quote ? { quote } : {}),
    });
  }

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragging(false);
    if (disabled) return;
    const dropped = Array.from(event.dataTransfer.files ?? []).filter((f) => f.type.startsWith("image/"));
    if (dropped.length > 0) addFiles(dropped);
  }

  const hasAttachmentsOrContext = contextTokens.length > 0 || images.length > 0 || Boolean(quotedText.trim());
  const mobileWidthClass = (mobileToolsOpen || hasAttachmentsOrContext || draft.trim().length >= 16)
    ? "w-full"
    : (focused || draft.length > 0)
      ? "w-[94%]"
      : "w-[84%] max-w-[330px]";

  return (
    <div className={`agent-composer editorial-ui relative mx-auto min-w-0 max-w-[70ch] transition-[width,max-width] duration-200 sm:w-full sm:max-w-[70ch] ${mobileWidthClass}`}>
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
        onDragLeave={() => setDragging(false)}
        onDrop={handleDrop}
        data-dragging={dragging}
        className={`agent-composer-shell editorial-surface min-w-0 border border-line bg-ground ${!mobileToolsOpen && !hasAttachmentsOrContext ? "rounded-[24px] sm:rounded-panel" : ""}`}
      >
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

        {contextTokens.length > 0 && (
          <ul aria-label="已选上下文" className="mx-3 mt-2 flex max-h-24 flex-wrap items-center gap-1 overflow-y-auto p-1 sm:mx-4">
            {contextTokens.map(({ key, label, remove }) => (
              <li key={key} className="agent-context-active flex min-w-0 max-w-full items-center gap-1 rounded-full bg-active pl-2 text-[13px] text-accent">
                <span className="truncate" title={label}>{label}</span>
                <button type="button" aria-label={`移除${label}`} disabled={disabled}
                  onClick={() => { remove(); textareaRef.current?.focus({ preventScroll: true }); }}
                  className="grid h-6 w-6 shrink-0 place-items-center rounded-full text-inherit hover:opacity-75 disabled:opacity-50">
                  <X size={11} aria-hidden="true" />
                </button>
              </li>
            ))}
          </ul>
        )}

        <div className={images.length ? "flex flex-wrap gap-2 px-3 pt-2.5" : "flex flex-wrap gap-2 px-3"}>
          <AnimatePresence initial={false}>
            {images.map((item) => (
              <motion.div
                key={item.id}
                layout={reduceMotion ? false : "position"}
                initial={{ opacity: 0, y: reduceMotion ? 0 : 4 }} animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, scale: reduceMotion ? 1 : 0.97, pointerEvents: "none" }} transition={uiSpring}
                className="relative flex min-w-0 max-w-full items-center gap-2 rounded-control bg-surface p-1.5 pr-8"
              >
                <img
                  src={item.previewUrl}
                  alt={item.file.name}
                  className="h-10 w-10 shrink-0 rounded-row object-cover"
                />
                <div className="min-w-0 max-w-[140px]">
                  <div className="truncate text-[13px] font-medium text-text">{item.file.name}</div>
                  <div className="flex items-center gap-1 text-[13px] text-muted">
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
                  className="editorial-press absolute right-1 top-1 flex h-6 w-6 items-center justify-center rounded-control text-muted hover:bg-ground hover:text-text"
                >
                  <X size={12} />
                </button>
              </motion.div>
            ))}
          </AnimatePresence>
        </div>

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

        <div className={mobileToolsOpen ? "block" : "flex flex-wrap items-end gap-1 px-1.5 py-1 sm:block sm:p-0"}>
          {!mobileToolsOpen && (
            <button
              type="button"
              aria-label="展开工具栏"
              aria-expanded={false}
              disabled={disabled}
              onClick={() => setMobileToolsOpen(true)}
              className="editorial-press relative order-1 mb-0.5 grid h-9 w-9 shrink-0 place-items-center rounded-full text-muted hover:bg-surface hover:text-text disabled:opacity-50 sm:hidden"
            >
              <Plus size={18} aria-hidden="true" />
              {hasAttachmentsOrContext && (
                <span className="absolute right-1.5 top-1.5 h-2 w-2 rounded-full bg-accent" aria-hidden="true" />
              )}
            </button>
          )}
          <textarea
            ref={textareaRef}
            aria-label="输入问题"
            rows={1}
            className={`agent-composer-field peer block max-h-[200px] min-h-[28px] resize-none overflow-y-auto text-base leading-relaxed text-text caret-accent placeholder:text-muted sm:w-full sm:px-4 sm:pb-1.5 sm:pt-2.5 sm:text-[15px] ${
              mobileToolsOpen
                ? "w-full px-3 pb-1.5 pt-2.5"
                : "order-2 min-w-0 flex-1 px-1.5 py-1.5"
            }`}
            value={draft}
            placeholder="问一个学习问题，输入 / 快捷指令、@ 选择资料，或粘贴图片…"
            onFocus={() => setFocused(true)}
            onBlur={() => { setFocused(false); setTrigger(null); }}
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
              if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
                if (sending) return;
                event.preventDefault();
                triggerSend();
              }
            }}
          />
          <div className={`peer-focus:[&_.agent-send-hint]:visible flex items-end gap-2 sm:mx-3 sm:px-0.5 sm:pb-1.5 sm:pt-1 ${
            mobileToolsOpen ? "mx-2 px-0.5 pb-1.5 pt-1" : "order-3 shrink-0 pb-0.5 sm:mx-3"
          }`}>
            <div className={mobileToolsOpen
              ? "grid min-w-0 flex-1 grid-cols-2 items-center gap-1.5 sm:flex sm:flex-wrap"
              : "hidden min-w-0 flex-1 items-center gap-1.5 sm:flex sm:flex-wrap"
            }>
              {mobileToolsOpen && (
                <button
                  type="button"
                  aria-label="收起工具栏"
                  aria-expanded={true}
                  onClick={() => setMobileToolsOpen(false)}
                  className="editorial-press col-span-2 inline-flex min-h-8 items-center justify-center gap-1 rounded-control bg-surface px-2 text-[12px] font-medium text-muted hover:text-text sm:hidden"
                >
                  <X size={13} aria-hidden="true" />
                  <span>收起选项</span>
                </button>
              )}
            <DockPopover label={scope.length ? `${scope.length} 份资料` : "参考资料"} active={scope.length > 0} disabled={disabled}>
              <p className="mb-2 text-[13px] text-muted">选择参考资料范围，留空时检索全部资料。</p>
              <ScopeDocumentPicker documents={documents} value={scope} onChange={onScopeChange} disabled={disabled} />
            </DockPopover>

            <button
              type="button"
              disabled={disabled}
              onClick={() => fileInputRef.current?.click()}
              title="添加或粘贴图片（Ctrl+V）"
              className={`${attachmentPill} ${
                images.length > 0
                  ? "agent-context-active bg-active text-accent"
                  : "text-muted hover:bg-surface hover:text-text"
              }`}
            >
              <ImagePlus size={14} aria-hidden="true" className="shrink-0" />
              <span className="tabular-nums truncate">{images.length > 0 ? `${images.length} 张图片` : "图片"}</span>
            </button>

            <button
              type="button"
              disabled={disabled}
              aria-pressed={responseStyle === "visual"}
              onClick={() => onResponseStyleChange(responseStyle === "visual" ? "auto" : "visual")}
              title="勾选后本轮自动生成可交互演示画板"
              className={`${attachmentPill} ${
                responseStyle === "visual"
                  ? "agent-context-active bg-active text-accent"
                  : "text-muted hover:bg-surface hover:text-text"
              }`}
            >
              <PenTool size={14} aria-hidden="true" className="shrink-0" />
              <span className="truncate">画图</span>
            </button>

            <DockPopover label={modeLabel ?? responseLabel ?? thoughtLabel ?? "模式"} active={Boolean(modeLabel || responseLabel || thoughtLabel)}
              icon={<Sparkles size={14} className="shrink-0" />} disabled={disabled}>
              <div className="space-y-2.5">
                <p className="text-[12px] leading-snug text-muted">
                  AI 会根据你的语境自主判断回复形态，思考过程可按需展开
                </p>
                <div className="border-t border-line/70 pt-2.5">
                  <DockChoices segmented title="回答模式" value={answerMode} choices={CHAT_MODES} onChange={onAnswerModeChange} />
                </div>
                <div className="border-t border-line/70 pt-2.5">
                  <DockChoices segmented title="回答风格" value={responseStyle} choices={responseOptions} onChange={onResponseStyleChange} />
                </div>
                <div className="border-t border-line/70 pt-2.5">
                  <DockChoices segmented title="思考过程" value={thoughtDetail} choices={thoughtOptions} onChange={onThoughtDetailChange} />
                </div>
              </div>
            </DockPopover>
            <DockPopover label={webLabel ?? "自动联网"} active={Boolean(webLabel)} icon={<Globe size={14} className="shrink-0" />} disabled={disabled}>
              <DockChoices title="联网策略" value={webMode} choices={webOptions} onChange={onWebModeChange} />
              <p className={"mt-2 text-[13px] tabular-nums " + (exhausted ? "text-warning" : "text-muted")}>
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

          {draft.trim() && (
            <span className="agent-send-hint invisible hidden shrink-0 self-center whitespace-nowrap text-[11px] text-muted">
              Enter 发送 · Shift+Enter 换行
            </span>
          )}
          <motion.button
            type="button"
            aria-label={sending ? "停止生成" : hasReading ? "正在读取图片" : "发送"}
            disabled={!sending && !canSend}
            onClick={sending ? onCancel : triggerSend}
            whileTap={reduceMotion || (!sending && !canSend) ? undefined : { scale: 0.97 }}
            transition={uiSpring}
            className="relative grid h-9 min-h-9 w-9 shrink-0 place-items-center rounded-full bg-accent text-accent-ink after:absolute after:-inset-1 after:rounded-full after:content-[''] hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-40"
          >
            <AnimatePresence initial={false}>
              <motion.span key={sending ? "stop" : "send"} aria-hidden="true" className="col-start-1 row-start-1"
                initial={{ opacity: 0, scale: reduceMotion ? 1 : 0.86 }} animate={{ opacity: 1, scale: 1 }}
                exit={{ opacity: 0, scale: reduceMotion ? 1 : 0.86 }} transition={uiSpring}>
                {sending ? <Square size={15} fill="currentColor" /> : <ArrowUp size={18} />}
              </motion.span>
            </AnimatePresence>
          </motion.button>
        </div>
        </div>
      </div>
    </div>
  );
}
