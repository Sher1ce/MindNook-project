import { useContext, useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { AlertTriangle, Check, ChevronDown, Clock, Copy, FileText, Globe, Pencil, RotateCcw, Sparkles, ThumbsDown, ThumbsUp } from "lucide-react";
import { api } from "../api/client";
import type { ChatMessage, ChatToolTrace, Citation, Document, ResearchStage, ThoughtDetail } from "../api/types";
import { Button } from "./Button";
import { IngestSuggestions } from "./IngestSuggestions";
import { MarkdownAnswer } from "./MarkdownAnswer";
import { stageText } from "./ResearchTrace";
import { useToast } from "./Toast";
import { TutorActions, isTutorAnswer } from "./TutorActions";
import { WebSources, webSearchStatus } from "./WebSources";
import { ChatSaveActions } from "./ChatSaveActions";
import { InChatDrillCard } from "./chat/InChatDrillCard";
import { CanvasPreviewContext } from "./viz/CanvasPreviewContext";

export function ChatMessageItem({
  message,
  streaming = false,
  streamStartedAt,
  activeStage = null,
  question,
  actionsDisabled = false,
  onImported,
  onAskVariant,
  onSendPrompt,
  onRecall,
  onOpenCitation,
  thoughtDetail = "standard",
  onEditMessage,
  onRetry,
  defaultSubjectId,
}: {
  message: ChatMessage;
  streaming?: boolean;
  streamStartedAt?: number;
  activeStage?: ResearchStage | null;
  question?: string;
  actionsDisabled?: boolean;
  onImported: (document: Document) => void;
  onAskVariant?: (question: string, answer: string) => void;
  onSendPrompt?: (prompt: string) => void;
  onRecall?: (messageId: string) => void;
  onOpenCitation?: (citation?: Citation) => void;
  thoughtDetail?: ThoughtDetail;
  onRetry?: (turnId: string) => void;
  onEditMessage?: (message: ChatMessage, nextContent: string) => void;
  defaultSubjectId?: string;
}) {
  const [preview, setPreview] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const [editDraft, setEditDraft] = useState(message.content);
  const toast = useToast();
  const canvasPreview = useContext(CanvasPreviewContext);
  const isTempUser = message.id.startsWith("user-") || message.id.startsWith("quick-user-");

  if (message.role === "user") {
    return (
      <div id={`chat-message-${message.id}`} className="editorial-ui flex min-w-0 scroll-mt-4 justify-end">
        <div className={`group/user editorial-enter flex min-w-0 max-w-[92%] flex-col items-end ${editing ? "w-full" : ""}`}>
          <div className={`agent-user-bubble max-w-full min-w-0 rounded-panel px-3.5 py-2.5 sm:px-4 ${editing ? "w-full" : ""}`}>
            {message.images && message.images.length > 0 && (
              <div className="mb-2 flex flex-wrap justify-end gap-2">
                {message.images.map((src, i) => (
                  <img
                    key={i}
                    src={src}
                    alt={`附图 ${i + 1}`}
                    className="h-20 w-20 cursor-zoom-in rounded-control border border-line object-cover"
                    onClick={() => setPreview(src)}
                  />
                ))}
              </div>
            )}
            {editing ? (
              <div className="space-y-2">
                <textarea
                  aria-label="编辑消息内容"
                  rows={3}
                  value={editDraft}
                  autoFocus
                  onChange={(e) => setEditDraft(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && (e.ctrlKey || e.metaKey) && editDraft.trim()) {
                      e.preventDefault();
                      setEditing(false);
                      onEditMessage?.(message, editDraft.trim());
                    } else if (e.key === "Escape") {
                      setEditing(false);
                    }
                  }}
                  className="w-full resize-y rounded-control border border-accent bg-ground px-3 py-2 text-sm text-text focus:outline-none"
                />
                <div className="flex justify-end gap-1.5">
                  <Button variant="ghost" className="editorial-press !min-h-8 !px-2.5" onClick={() => setEditing(false)}>
                    取消
                  </Button>
                  <Button
                    className="editorial-press !min-h-8 !px-3"
                    disabled={!editDraft.trim()}
                    onClick={() => {
                      const next = editDraft.trim();
                      if (!next) return;
                      setEditing(false);
                      onEditMessage?.(message, next);
                    }}
                  >
                    保存并重发
                  </Button>
                </div>
              </div>
            ) : (
              <p className="whitespace-pre-wrap text-sm leading-relaxed [overflow-wrap:anywhere]">{message.content}</p>
            )}
          </div>
          {!editing && (message.content.trim() || (onEditMessage && !isTempUser && !actionsDisabled) || onRecall) && (
            <div
              role="group"
              aria-label="消息操作"
              className="mn-touch-visible flex max-w-full flex-wrap items-center justify-end gap-1 opacity-0 group-hover/user:opacity-100 focus-within:opacity-100 motion-safe:transition-opacity"
            >
              {message.content.trim() && (
                <button type="button" aria-label="复制消息" title="复制消息"
                  onClick={async () => {
                    try {
                      await navigator.clipboard.writeText(message.content);
                      toast("已复制消息", "success");
                    } catch {
                      toast("复制失败");
                    }
                  }}
                  className="editorial-press inline-flex min-h-8 items-center rounded-control px-2 text-muted hover:bg-ground hover:text-text">
                  <Copy size={13} aria-hidden="true" />
                </button>
              )}
              {onEditMessage && !isTempUser && !actionsDisabled && (
                <button
                  type="button"
                  aria-label="编辑并重发"
                  title="编辑并重发"
                  onClick={() => {
                    setEditDraft(message.content);
                    setEditing(true);
                  }}
                  className="editorial-press inline-flex min-h-8 items-center gap-1 rounded-control px-2 text-[13px] text-muted hover:bg-ground hover:text-text"
                >
                  <Pencil size={11} aria-hidden="true" />
                  <span>编辑</span>
                </button>
              )}
              {onRecall && (
                <button
                  type="button"
                  aria-label="撤回消息"
                  title="撤回消息并退回输入框"
                  onClick={() => onRecall(message.id)}
                  className="editorial-press inline-flex min-h-8 items-center gap-1 rounded-control px-2 text-[13px] text-muted hover:bg-ground hover:text-negative"
                >
                  <RotateCcw size={11} aria-hidden="true" />
                  <span>撤回</span>
                </button>
              )}
            </div>
          )}
        </div>
        {preview && <ImageLightbox src={preview} onClose={() => setPreview(null)} />}
      </div>
    );
  }
  const status = webSearchStatus(message);
  const citations = message.citations ?? [];
  const tutor = isTutorAnswer(message.content, message.mode_used);
  const promptSuggestions = (message.agent_actions_json?.items ?? []).filter((item) => item.kind === "prompt");
  return (
    <div className="chat-message editorial-ui w-full min-w-0" id={`chat-message-${message.id}`}>
      <div className="editorial-enter w-full min-w-0 py-3 text-[15px] [overflow-wrap:anywhere]">
        <p className="mb-2 font-sans text-base font-semibold tracking-normal text-text">MindNook</p>
        <ThinkingTrace message={message} streaming={streaming} streamStartedAt={streamStartedAt} activeStage={activeStage} detail={thoughtDetail} />
        {message.content && (
          <div className={"min-w-0 [&_.markdown:not(.markdown-tutor)]:text-[15px] [&_.markdown:not(.markdown-tutor)]:leading-[1.65]"
            + (onOpenCitation ? " agent-markdown-split" : "")
            + (streaming ? " agent-streaming-answer" : "")}
            onClickCapture={onOpenCitation && citations.length ? (event) => {
              const target = event.target instanceof Element && event.target.closest(".markdown button");
              const match = target && /^\[(\d+)\]$/.exec(target.textContent?.trim() ?? "");
              const selected = match && citations.find((citation) => citation.index === Number(match[1]));
              if (selected) {
                event.stopPropagation();
                onOpenCitation(selected);
              }
            } : undefined}
          >
            <CanvasPreviewContext.Provider value={{ ...canvasPreview, sendFixPrompt: actionsDisabled ? undefined : onSendPrompt }}>
              <MarkdownAnswer content={message.content} citations={citations} variant={tutor ? "tutor" : "default"} />
            </CanvasPreviewContext.Provider>
          </div>
        )}
        {onOpenCitation && (citations.length > 0 || Boolean(message.web_citations?.length)) && (
          <div className="mt-3 flex flex-wrap gap-1.5" aria-label="回答来源">
            {citations.map((citation) => (
              <button key={citation.index} type="button" onClick={() => onOpenCitation(citation)}
                className="editorial-press inline-flex max-w-full items-center gap-1.5 rounded-control bg-surface px-2.5 py-1.5 text-[13px] text-muted hover:bg-active hover:text-text">
                <FileText size={13} className="shrink-0 text-accent" aria-hidden="true" />
                <span className="truncate">{citation.locator || citation.document_title}</span>
              </button>
            ))}
            {!!message.web_citations?.length && (
              <button type="button" onClick={() => onOpenCitation()}
                className="editorial-press inline-flex items-center gap-1.5 rounded-control bg-surface px-2.5 py-1.5 text-[13px] text-muted hover:bg-active hover:text-text">
                <Globe size={13} aria-hidden="true" /> 网页来源（{message.web_citations.length}）
              </button>
            )}
          </div>
        )}
        {!streaming && (message.agent_drills_json ?? []).map((drill) => (
          <InChatDrillCard key={drill.drill_id} drill={drill} />
        ))}
        {!streaming && promptSuggestions.length > 0 && onSendPrompt && (
          <div className="mt-3 flex flex-wrap gap-2" aria-label="Agent 主动建议">
            {promptSuggestions.map((item) => (
              <button
                key={`${item.label}:${item.prompt ?? ""}`}
                type="button"
                disabled={actionsDisabled}
                onClick={() => onSendPrompt(item.prompt || item.label)}
                className="editorial-press inline-flex max-w-full items-center gap-1.5 rounded-control border border-line bg-[color:color-mix(in_srgb,var(--surface)_80%,transparent)] px-3 py-1.5 text-left text-[13px] font-medium text-text enabled:hover:border-accent disabled:opacity-50"
              >
                <Sparkles size={13} className="shrink-0 text-accent" aria-hidden="true" />
                <span className="min-w-0">{item.label}</span>
              </button>
            ))}
          </div>
        )}
        {!streaming && tutor && onAskVariant && (
          <TutorActions
            content={message.content}
            question={question}
            disabled={actionsDisabled}
            onAskVariant={onAskVariant}
          />
        )}
        {message.stream_error && (
          <div
            role="alert"
            className="mt-3 flex flex-wrap items-center justify-between gap-2.5 rounded-panel border border-negative/30 bg-negative/5 px-3.5 py-2.5 text-[13px]"
          >
            <div className="flex min-w-0 flex-1 items-start gap-2 text-negative">
              <AlertTriangle size={15} className="mt-0.5 shrink-0" aria-hidden="true" />
              <div className="min-w-0">
                <p className="font-medium leading-snug">回答中断：{message.stream_error}</p>
                {message.content.trim() && (
                  <p className="mt-0.5 text-xs text-muted">已保留上方已生成的内容，可直接重试本轮。</p>
                )}
              </div>
            </div>
            {onRetry && message.client_turn_id && (
              <Button
                variant="secondary"
                className="editorial-press !min-h-8 shrink-0 !border-negative/30 !px-3 text-xs !text-text hover:!border-accent hover:!text-accent"
                disabled={actionsDisabled}
                onClick={() => onRetry(message.client_turn_id!)}
              >
                <RotateCcw size={13} aria-hidden="true" />
                重试本轮
              </Button>
            )}
          </div>
        )}
        {!onOpenCitation && <WebSources citations={message.web_citations} onImported={onImported} />}
        {!onOpenCitation && status && <p role="status" className="mt-3 text-[13px] text-muted">{status}</p>}
        <IngestSuggestions suggestions={message.suggest_ingest} onImported={onImported} />
        {!streaming && message.content.trim() && (
          <>
            {!message.stream_error && <ChatSaveActions message={message} defaultSubjectId={defaultSubjectId} disabled={actionsDisabled} />}
            <ReplyActions key={message.id} message={message} />
          </>
        )}
      </div>
    </div>
  );
}

async function copyReply(content: string) {
  try {
    await navigator.clipboard.writeText(content);
  } catch {
    const previous = document.activeElement;
    const field = document.createElement("textarea");
    field.value = content;
    field.readOnly = true;
    field.className = "fixed left-0 top-0 opacity-0 pointer-events-none";
    document.body.append(field);
    try {
      field.select();
      if (!document.execCommand("copy")) throw new Error("复制失败");
    } finally {
      field.remove();
      if (previous instanceof HTMLElement) previous.focus({ preventScroll: true });
    }
  }
}

const replyFeedback = [
  { value: "up", label: "这条回复有帮助", Icon: ThumbsUp },
  { value: "down", label: "这条回复没有帮助", Icon: ThumbsDown },
] as const;

function ReplyActions({ message }: { message: ChatMessage }) {
  const toast = useToast();
  const [copied, setCopied] = useState(false);
  const [vote, setVote] = useState<"up" | "down" | null>(null);
  const copyTimer = useRef<number>();
  const [now, setNow] = useState(Date.now);
  const created = new Date(message.created_at);
  const minutes = Math.max(0, Math.floor((now - created.getTime()) / 60000));
  const recent = minutes < 60;

  useEffect(() => () => window.clearTimeout(copyTimer.current), []);
  useEffect(() => {
    if (!recent) return;
    const timer = window.setInterval(() => setNow(Date.now()), 60000);
    return () => window.clearInterval(timer);
  }, [recent]);

  const iconButton = "editorial-press inline-flex h-8 w-8 items-center justify-center rounded-control text-muted hover:bg-surface hover:text-text aria-pressed:bg-surface aria-pressed:text-accent";
  const CopyIcon = copied ? Check : Copy;
  const copyLabel = copied ? "已复制回复" : "复制回复";
  return (
    <div className="mt-2 flex flex-wrap items-center gap-0.5" role="group" aria-label="回复操作">
      <button type="button" className={iconButton} aria-label={copyLabel} title={copyLabel} onClick={async () => {
        try {
          await copyReply(message.content);
          window.clearTimeout(copyTimer.current);
          setCopied(true);
          copyTimer.current = window.setTimeout(() => setCopied(false), 1500);
          toast("已复制回复", "success");
        } catch {
          toast("复制失败");
        }
      }}>
        <CopyIcon size={15} className={copied ? "text-accent" : undefined} aria-hidden="true" />
      </button>
      {!message.stream_error && replyFeedback.map(({ value, label, Icon }) => (
        <button key={value} type="button" className={iconButton} aria-label={label} title={label} aria-pressed={vote === value}
          onClick={() => {
            const selected = vote !== value;
            setVote(selected ? value : null);
            if (!selected) return;
            void api.submitFeedback({ category: "chat_reply", content: `${label}（${message.id}）` }).catch(() => {});
            toast("感谢反馈", "success");
          }}>
          <Icon size={15} aria-hidden="true" />
        </button>
      ))}
      {Number.isFinite(minutes) && (
        <time className="ml-2 text-[13px] text-muted" dateTime={message.created_at} title={created.toLocaleString("zh-CN")}>
          {minutes === 0 ? "刚刚" : recent ? `${minutes} 分钟前` : created.toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit", hour12: false })}
        </time>
      )}
    </div>
  );
}

  const OPERATION_LABELS: Record<string, string> = { diff: "求导", equals: "等式核对", solve: "求解", simplify: "化简" };

function summarizeVerificationSeal(traces: ChatToolTrace[]): { label: string; className: string } | null {
  const mathTrace = [...traces].reverse().find((item) => item.tool === "verify_math" || item.verification_status != null);
  if (mathTrace) {
    if (mathTrace.verification_status === "verified") {
      return { label: "✓ 符号已验算", className: "text-accent" };
    }
    return { label: "○ 验算未闭环", className: "text-warning" };
  }
  const sandboxTrace = [...traces].reverse().find((item) => item.tool === "run_code_sandbox");
  if (sandboxTrace) {
    if (sandboxTrace.status === "ok") {
      return { label: "✓ 沙盒已试跑", className: "text-accent" };
    }
    return { label: "○ 试跑未闭环", className: "text-warning" };
  }
  return null;
}

function ThinkingTrace({ message, streaming, streamStartedAt, activeStage, detail }: {
  message: ChatMessage;
  streaming: boolean;
  streamStartedAt?: number;
  activeStage: ResearchStage | null;
  detail: ThoughtDetail;
}) {
  const [expanded, setExpanded] = useState(false);
  const [liveSec, setLiveSec] = useState(0);
  const startRef = useRef<number>(streamStartedAt ?? Date.now());
  const stepsId = useId();
  useLayoutEffect(() => {
    if (!streaming) setExpanded(false);
  }, [streaming]);
  useEffect(() => {
    if (!streaming) {
      setLiveSec(0);
      return;
    }
    startRef.current = streamStartedAt ?? Date.now();
    const updateSec = () => setLiveSec(Math.max(0, Math.floor((Date.now() - startRef.current) / 1000)));
    updateSec();
    const timer = window.setInterval(updateSec, 500);
    return () => window.clearInterval(timer);
  }, [streaming, streamStartedAt]);
  const stages = message.stages ?? [];
  const traces = message.tool_trace ?? [];
  const minimal = detail === "minimal";
  const full = detail === "full";
  const citations = message.citations ?? [];
  const elapsed = message.trace_elapsed_ms;
  const hasElapsed = typeof elapsed === "number" && Number.isFinite(elapsed) && elapsed >= 0;
  if (!streaming && !stages.length && !hasElapsed && !traces.length) return null;
  const stageToolCount = stages.reduce((count, stage) => {
    if (stage.stage !== "agent_tools") return count;
    return count + (stage.tools?.length || stage.detail?.split("、").length || 1);
  }, 0);
  const toolCount = Math.max(stageToolCount, traces.length);
  const seal = !streaming ? summarizeVerificationSeal(traces) : null;
  const receipts = traces.filter((item) => item.receipt != null);
  const liveText = activeStage ? stageText(activeStage) : "正在准备回答…";
  const activeToolHint = activeStage?.tools?.length ? activeStage.tools.join("、") : "";
  const hasDetails = stages.length > 0 || receipts.length > 0 || citations.length > 0;
  const stageSummary = toolCount > 0
    ? `${toolCount} 项工具`
    : stages.length > 0
      ? `${stages.length} 个阶段`
      : "";
  const timeText = streaming
    ? `${liveSec}s`
    : hasElapsed
      ? `${(elapsed / 1000).toFixed(1)}s`
      : "";
  const longWaitNotice = streaming && liveSec >= 25
    ? {
      tone: "border-warning/35 bg-warning/10 text-warning",
      text: `耗时较长（${liveSec}s）· ${liveText}${activeToolHint ? `（${activeToolHint}）` : ""} — 正在深度检索与推理，可继续等待或停止重试`,
    }
    : streaming && liveSec >= 10
      ? {
        tone: "border-line bg-surface/70 text-muted",
        text: `仍在处理中（${liveSec}s）· ${liveText}${activeToolHint ? `（${activeToolHint}）` : ""}`,
      }
      : null;

  const statusBarContent = (
    <>
      <span role={streaming ? "status" : undefined} className="flex min-w-0 flex-1 items-center gap-2">
        {streaming ? (
          <span className="claude-pulse-dots shrink-0" aria-hidden="true">
            <span /><span /><span />
          </span>
        ) : (
          <span
            aria-hidden="true"
            className={`h-1.5 w-1.5 shrink-0 rounded-full ${message.stream_error ? "bg-cinnabar" : "bg-accent"}`}
          />
        )}
        {streaming ? (
          <>
            <span data-shimmer={liveText} className="agent-thinking-live truncate font-semibold text-accent">
              {liveText}
            </span>
            {activeToolHint && (
              <span className="hidden truncate text-muted sm:inline">· {activeToolHint}</span>
            )}
          </>
        ) : message.stream_error ? (
          <>
            <span className="shrink-0 font-semibold text-cinnabar">生成已中断</span>
            {stageSummary && <span className="truncate text-muted">· {stageSummary}</span>}
          </>
        ) : (
          <>
            <span className={`shrink-0 font-semibold ${seal ? seal.className : "text-accent"}`}>
              {seal ? seal.label : "已完成思考"}
            </span>
            {stageSummary && <span className="truncate text-muted">· {stageSummary}</span>}
          </>
        )}
      </span>
      <span className="flex shrink-0 items-center gap-1.5">
        {timeText && (
          <span className="font-mono text-[11px] tabular-nums text-muted">{timeText}</span>
        )}
        {!minimal && hasDetails && (
          <ChevronDown size={13} aria-hidden="true" className="agent-trace-chevron shrink-0 text-muted" />
        )}
      </span>
    </>
  );

  if (minimal || !hasDetails) {
    return (
      <div className="mb-3 w-full space-y-1.5">
        <div className="flex w-full items-center justify-between gap-3 rounded-[8px] border border-[var(--trace-border)] bg-[var(--trace-bg)] px-3 py-1.5 text-[12px]">
          {statusBarContent}
        </div>
        {longWaitNotice && (
          <p role="status" className={`flex w-full items-center gap-1.5 rounded-control border px-3 py-1.5 text-xs ${longWaitNotice.tone}`}>
            <Clock size={12} className="shrink-0" aria-hidden="true" />
            <span className="min-w-0 break-words">{longWaitNotice.text}</span>
          </p>
        )}
      </div>
    );
  }

  return (
    <div className="agent-trace mb-3 w-full space-y-1.5">
      <div className="overflow-hidden rounded-[8px] border border-[var(--trace-border)] bg-[var(--trace-bg)]">
        <button
          type="button"
          aria-controls={stepsId}
          aria-expanded={expanded}
          onClick={() => setExpanded((open) => !open)}
          className="flex w-full items-center justify-between gap-3 px-3 py-1.5 text-left text-[12px] transition-colors hover:bg-surface/80"
        >
          {statusBarContent}
        </button>
        <div id={stepsId} className="agent-trace-steps border-t border-rule/80 bg-ground/60 px-3 py-2" data-expanded={expanded} aria-hidden={!expanded}>
          {stages.length > 0 && (
            <ol className="space-y-1.5 text-[12px] text-muted">
              {stages.map((stage, index) => {
                const nextAt = stages[index + 1]?.at ?? elapsed;
                const duration = nextAt !== undefined && stage.at !== undefined ? nextAt - stage.at : null;
                const warning = stage.reason_code === "TIMEOUT" ? "工具超时" : stage.status === "unavailable" ? "工具不可用" : null;
                return (
                  <li key={index} className="claude-trace-step flex items-start justify-between gap-3">
                    <div className="min-w-0 flex-1 break-words">
                      <span className="mr-1.5 inline-block h-1 w-1 rounded-full bg-accent/60 align-middle" aria-hidden="true" />
                      <span>{stageText(stage)}</span>
                      {warning && <span role="img" aria-label={warning} title={warning} className="ml-1.5 inline-block h-1.5 w-1.5 rounded-full bg-current align-middle text-warning" />}
                      {stage.page !== undefined && stage.stage !== "fetch" && <span> · 第 {stage.page} 页</span>}
                      {full && stage.tools?.length ? <p className="mt-0.5 pl-2.5 font-mono text-[11px] text-text">{stage.tools.join(" · ")}</p> : null}
                    </div>
                    {full && duration !== null && duration >= 0 && (
                      <span className="shrink-0 font-mono text-[11px] tabular-nums text-muted">{(duration / 1000).toFixed(1)}s</span>
                    )}
                  </li>
                );
              })}
            </ol>
          )}
          {receipts.length > 0 && (
            <ul className="mt-2 space-y-1.5 border-t border-rule/70 pt-2 text-[11px] text-muted">
              {receipts.map((item, idx) => {
                const r = item.receipt!;
                const opLabel = OPERATION_LABELS[r.operation] ?? r.operation;
                return (
                  <li key={idx} className="space-y-0.5 font-mono">
                    <div className="truncate text-text">输入：{r.input}{r.variable ? `（变量 ${r.variable}）` : ""}</div>
                    <div>操作：{r.engine} · {opLabel}</div>
                    <div className="truncate text-accent">精确结果：{String(r.exact_result)}</div>
                  </li>
                );
              })}
            </ul>
          )}
          {citations.length > 0 && (
            <ul className="mt-2 space-y-1.5 border-t border-rule/70 pt-2 text-[12px] text-muted">
              {citations.map((citation) => (
                <li key={citation.index}>
                  <span className="text-text">{citation.document_title}{citation.locator ? " · " + citation.locator : ""}</span>
                  {full && citation.quote && <p className="mt-0.5 whitespace-pre-wrap text-[11px]">{citation.quote}</p>}
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
      {longWaitNotice && (
        <p role="status" className={`flex w-full items-center gap-1.5 rounded-control border px-3 py-1.5 text-xs ${longWaitNotice.tone}`}>
          <Clock size={12} className="shrink-0" aria-hidden="true" />
          <span className="min-w-0 break-words">{longWaitNotice.text}</span>
        </p>
      )}
    </div>
  );
}

function ImageLightbox({ src, onClose }: { src: string; onClose: () => void }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div role="dialog" aria-modal="true" aria-label="图片预览" className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4" onClick={onClose}>
      <button type="button" aria-label="关闭预览" className="editorial-press absolute right-4 top-4 rounded-control border border-line bg-ground px-3 py-2 text-sm text-text" onClick={(e) => { e.stopPropagation(); onClose(); }}>关闭</button>
      <img src={src} alt="大图预览" className="max-h-full max-w-full rounded-control object-contain" onClick={(e) => e.stopPropagation()} />
    </div>
  );
}
