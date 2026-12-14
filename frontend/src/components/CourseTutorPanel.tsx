import { useEffect, useRef, useState } from "react";
import { ChevronDown, LockKeyhole, X } from "lucide-react";
import { ApiError, courseTutor, streamCourseTutor, StreamUnsupportedError } from "../api/client";
import type { Citation } from "../api/types";
import { courseErrorMessage } from "../utils/courses";
import { Button } from "./Button";
import { Card } from "./Card";
import type { TutorPreset } from "./course/CourseLectureBlocks";
import { CourseStudyMarkdown } from "./course/CourseStudyMarkdown";
import { EXAM_ASK_LOCK_TEXT, useExamMode } from "./exam/ExamMode";
import { MarkdownAnswer } from "./MarkdownAnswer";
import { stageText } from "./ResearchTrace";
import { Spinner } from "./Spinner";

type TutorStatus = "streaming" | "done" | "stopped" | "error";

interface TutorMessage {
  id: string;
  question: string;
  answer: string;
  citations: Citation[];
  status: TutorStatus;
  fallback?: boolean;
  stage?: string;
  error?: string;
  block?: TutorPreset["block"];
}

const suggestions = ["用一句话总结本节重点", "给一个具体例子", "这个结论是怎么推导的？"];

/** 上课页右侧的 AI 追问：以本节课为范围，SSE 流式，失败回退非流式。 */
export function CourseTutorPanel({
  courseId,
  lessonId,
  lessonTitle,
  presetDraft,
  onCloseMobile,
  onAnswered,
}: {
  courseId: string;
  lessonId: string;
  lessonTitle: string;
  presetDraft?: TutorPreset | null;
  onCloseMobile?: () => void;
  onAnswered?: () => void;
}) {
  const examLocked = Boolean(useExamMode().locked);
  const [messages, setMessages] = useState<TutorMessage[]>([]);
  const [draft, setDraft] = useState("");
  const [block, setBlock] = useState<TutorPreset["block"]>(undefined);
  const [sending, setSending] = useState(false);
  const [open, setOpen] = useState(true);
  const scopeKey = `${courseId}:${lessonId}`;
  const scopeRef = useRef(scopeKey);
  const abortRef = useRef<AbortController | null>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const followRef = useRef(true);
  const appliedPresetRef = useRef<number | null>(null);
  const [showLatest, setShowLatest] = useState(false);

  useEffect(() => {
    const changed = scopeRef.current !== scopeKey;
    scopeRef.current = scopeKey;
    if (changed) {
      abortRef.current?.abort();
      abortRef.current = null;
      appliedPresetRef.current = null;
      setSending(false);
      setMessages([]);
      setDraft("");
      setBlock(undefined);
      setShowLatest(false);
    }
  }, [scopeKey]);

  useEffect(() => () => abortRef.current?.abort(), []);

  useEffect(() => {
    if (!examLocked || !abortRef.current) return;
    const controller = abortRef.current;
    abortRef.current = null;
    controller.abort();
    setSending(false);
    setMessages((old) => old.map((message) => (
      message.status === "streaming" ? { ...message, status: "stopped", fallback: false } : message
    )));
  }, [examLocked]);

  useEffect(() => {
    if (!presetDraft || appliedPresetRef.current === presetDraft.nonce || examLocked) return;
    appliedPresetRef.current = presetDraft.nonce;
    setOpen(true);
    setDraft(presetDraft.text);
    setBlock(presetDraft.block);
    requestAnimationFrame(() => textareaRef.current?.focus({ preventScroll: false }));
  }, [presetDraft, examLocked]);

  useEffect(() => {
    const node = listRef.current;
    if (!node || !followRef.current) return;
    const frame = requestAnimationFrame(() => {
      if (followRef.current) node.scrollTop = node.scrollHeight;
    });
    return () => cancelAnimationFrame(frame);
  }, [messages]);

  function patchMessage(id: string, updater: (message: TutorMessage) => TutorMessage) {
    setMessages((old) => old.map((message) => (message.id === id ? updater(message) : message)));
  }

  function stop() {
    const controller = abortRef.current;
    if (!controller) return;
    abortRef.current = null;
    controller.abort();
    setSending(false);
    setMessages((old) => old.map((message) => (
      message.status === "streaming" ? { ...message, status: "stopped", fallback: false } : message
    )));
  }

  async function ask(raw?: string, scope: TutorPreset["block"] | null = block) {
    const question = (raw ?? draft).trim();
    if (!question || abortRef.current || examLocked) return;
    if (raw === undefined) setDraft("");
    const id = `tutor-${Date.now()}`;
    const body = { lesson_id: lessonId, question, ...(scope ? { block_id: scope.id } : {}) };
    followRef.current = true;
    setShowLatest(false);
    const controller = new AbortController();
    const requestScope = scopeKey;
    const isStale = () => controller.signal.aborted || scopeRef.current !== requestScope;
    abortRef.current = controller;
    setSending(true);
    setMessages((old) => [...old, { id, question, answer: "", citations: [], status: "streaming", block: scope ?? undefined }]);

    try {
      const result = await streamCourseTutor(courseId, body, {
        onStage(stage) {
          if (isStale()) return;
          patchMessage(id, (message) => ({ ...message, stage: stageText(stage) }));
        },
        onDelta(text) {
          if (isStale()) return;
          patchMessage(id, (message) => ({ ...message, answer: message.answer + text }));
        },
        onCitations(data) {
          if (isStale()) return;
          if (data.citations) patchMessage(id, (message) => ({ ...message, citations: data.citations ?? message.citations }));
        },
      }, controller.signal);
      if (isStale()) return;
      if (!result.done && result.content.trim()) {
        patchMessage(id, (message) => ({
          ...message,
          answer: result.content,
          citations: result.citations.length ? result.citations : message.citations,
          status: "done",
          error: "回答可能不完整，可以重新提问。",
        }));
        return;
      }
      patchMessage(id, (message) => ({
        ...message,
        answer: result.content,
        citations: result.citations.length ? result.citations : message.citations,
        status: "done",
      }));
      if (result.done && result.content.trim()) onAnswered?.();
    } catch (cause) {
      if (isStale()) return;
      if (cause instanceof StreamUnsupportedError) {
        patchMessage(id, (message) => ({ ...message, fallback: true }));
        try {
          const reply = await courseTutor(courseId, body, controller.signal);
          if (isStale()) return;
          patchMessage(id, (message) => ({
            ...message,
            answer: reply.answer,
            citations: reply.citations,
            status: "done",
            fallback: false,
          }));
          onAnswered?.();
        } catch (fallbackCause) {
          if (isStale()) return;
          patchMessage(id, (message) => ({
            ...message,
            status: message.answer.trim() ? "stopped" : "error",
            fallback: false,
            error: courseErrorMessage(
              fallbackCause,
              fallbackCause instanceof ApiError && fallbackCause.status === 404
                ? "课程助教暂不可用（接口未就绪），请稍后重试。"
                : "AI 暂时无法回答，请稍后重试。",
            ),
          }));
        }
      } else {
        const detail = courseErrorMessage(cause, "AI 暂时无法回答，请稍后重试。");
        patchMessage(id, (message) => ({
          ...message,
          status: message.answer.trim() ? "stopped" : "error",
          error: detail,
        }));
      }
    } finally {
      if (abortRef.current === controller) {
        abortRef.current = null;
        setSending(false);
      }
    }
  }

  return (
    <Card className="xl:sticky xl:top-6">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 className="text-base font-medium text-text">向 AI 提问</h2>
          <p className="mt-1 break-words text-[13px] leading-5 text-muted">
            围绕「<span className="text-text">{lessonTitle}</span>」提问，回答只参考本节课内容。
          </p>
        </div>
        {onCloseMobile ? (
          <button
            type="button"
            aria-label="关闭本节提问"
            onClick={onCloseMobile}
            className="flex h-10 w-10 shrink-0 items-center justify-center rounded-control text-muted hover:bg-surface hover:text-text xl:hidden"
          >
            <X size={18} aria-hidden="true" />
          </button>
        ) : (
          <button
            type="button"
            aria-expanded={open}
            aria-controls="course-tutor-body"
            aria-label={open ? "收起提问面板" : "展开提问面板"}
            onClick={() => setOpen(!open)}
            className="flex h-9 w-9 shrink-0 items-center justify-center rounded-control text-muted xl:hidden"
          >
            <ChevronDown size={18} aria-hidden="true" className={`transition-transform duration-150 ease-out motion-reduce:transition-none ${open ? "rotate-180" : ""}`} />
          </button>
        )}
      </div>

      {examLocked && (
        <p role="status" data-exam-ask-lock className="mt-3 flex items-center gap-2 rounded-row border border-line bg-surface px-3 py-2 text-[13px] text-muted">
          <LockKeyhole size={14} aria-hidden="true" className="shrink-0" />
          <span>{EXAM_ASK_LOCK_TEXT}</span>
        </p>
      )}

      <div id="course-tutor-body" className={examLocked ? "hidden" : open ? "mt-4" : "mt-4 hidden xl:block"}>
        {messages.length ? (
          <div ref={listRef} onScroll={(event) => {
            const node = event.currentTarget;
            const nearBottom = node.scrollHeight - node.scrollTop - node.clientHeight < 48;
            followRef.current = nearBottom;
            setShowLatest(!nearBottom);
          }} className="max-h-[52vh] space-y-4 overflow-y-auto overscroll-contain pr-1">
            {messages.map((message) => (
              <div key={message.id} className="space-y-2">
                <p className="ml-auto w-fit max-w-[92%] break-words rounded-panel bg-surface px-3 py-2 text-sm text-text">
                  {message.block && <span className="block text-[13px] text-muted">{message.block.title}</span>}
                  {message.question}
                </p>
                <div className="min-w-0">
                  {message.answer
                    ? message.block
                      ? <CourseStudyMarkdown content={message.answer} citations={message.citations} variant="tutor" />
                      : <MarkdownAnswer content={message.answer} citations={message.citations} variant="tutor" />
                    : message.status === "streaming"
                      ? (
                        <p className="flex items-center gap-2 text-[13px] text-muted" role="status">
                          <Spinner />
                          {message.stage ?? (message.fallback ? "流式不可用，正在生成回答…" : "正在阅读本节课内容…")}
                        </p>
                      )
                      : null}
                  {message.status === "stopped" && !message.error && (
                    <p className="mt-2 text-[13px] text-muted">已停止生成，回答可能不完整。</p>
                  )}
                  {message.status === "done" && message.error && (
                    <p className="mt-2 text-[13px] text-muted">{message.error}</p>
                  )}
                  {(message.status === "error" || message.status === "stopped") && message.error && (
                    <div role="alert" className="mt-2 flex flex-wrap items-center gap-2 text-[13px] text-negative">
                      <span className="break-words">{message.error}</span>
                      <button type="button" disabled={examLocked} onClick={() => void ask(message.question, message.block ?? null)} className="text-accent underline-offset-2 hover:underline disabled:opacity-50">
                        重试
                      </button>
                    </div>
                  )}
                </div>
              </div>
            ))}
          </div>
        ) : !block && (
          <div className="space-y-3">
            <p className="text-[13px] text-muted">可以这样问：</p>
            <div className="flex flex-wrap gap-2">
              {suggestions.map((question) => (
                <button
                  key={question}
                  type="button"
                  disabled={sending || examLocked}
                  onClick={() => void ask(question)}
                  className="rounded-control border border-control px-3 py-1.5 text-[13px] text-text transition-colors duration-150 hover:bg-surface disabled:opacity-50 motion-reduce:transition-none"
                >
                  {question}
                </button>
              ))}
            </div>
          </div>
        )}

        {showLatest && <Button variant="secondary" className="mt-2" onClick={() => {
          followRef.current = true; setShowLatest(false);
          const node = listRef.current;
          if (node) node.scrollTop = node.scrollHeight;
        }}>回到最新</Button>}

        <form
          className="mt-4"
          onSubmit={(event) => {
            event.preventDefault();
            void ask();
          }}
        >
          {block && <div className="mb-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-[13px] text-muted">
            <span className="min-w-0 [overflow-wrap:anywhere]">提问范围 · {block.title}</span>
            <button type="button" onClick={() => setBlock(undefined)} className="text-accent hover:underline">改问整节</button>
          </div>}
          <label htmlFor="course-tutor-question" className="sr-only">向 AI 提问</label>
          <textarea
            ref={textareaRef}
            id="course-tutor-question"
            rows={3}
            maxLength={500}
            value={draft}
            disabled={sending || examLocked}
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter" && (event.ctrlKey || event.metaKey) && !event.nativeEvent.isComposing) {
                event.preventDefault();
                void ask();
              }
            }}
            placeholder={examLocked ? EXAM_ASK_LOCK_TEXT : block ? "你想进一步了解这块讲义的什么内容？" : "例如：这一节的核心结论怎么推导？"}
            className="w-full"
          />
          <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
            <span className="text-[13px] text-muted">Enter 换行 · Ctrl/Cmd+Enter 提问</span>
            {sending
              ? <Button variant="secondary" onClick={stop}>停止</Button>
              : <Button type="submit" disabled={!draft.trim() || examLocked}>提问</Button>}
          </div>
        </form>
      </div>
    </Card>
  );
}
