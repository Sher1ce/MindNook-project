import { useEffect, useRef, useState } from "react";
import { BookPlus, Check, Eye, NotebookPen, Pencil, Sparkles } from "lucide-react";
import { api } from "../api/client";
import type { ChatMessage, Subject } from "../api/types";
import { Button } from "./Button";
import { MarkdownAnswer } from "./MarkdownAnswer";
import { Modal } from "./Modal";
import { useToast } from "./Toast";

export type ChatSaveTarget = "note" | "knowledge_point";

function suggestedName(content: string): string {
  const paragraph = content.replace(/^\s*#{1,6}\s+.*$/gm, "")
    .split(/\n\s*\n/).find((part) => part.trim())
    ?.replace(/\[([^\]]+)\]\([^)]*\)/g, "$1").replace(/\[(?:W)?\d+\]|[*`>#]/g, "")
    .replace(/\s+/g, " ").trim() ?? "";
  const heading = /^\s*#{1,6}\s+(.+?)\s*#*\s*$/m.exec(content)?.[1];
  const definition = /^(.{2,20}?)(?:是指|是|指的是|指|表示)/.exec(paragraph)?.[1];
  return (heading ?? definition ?? paragraph).replace(/[*`]|\[(?:W)?\d+\]/g, "").trim().slice(0, 20) || "对话知识点";
}

export function ChatSaveActions({ message, defaultSubjectId, disabled }: {
  message: ChatMessage;
  defaultSubjectId?: string;
  disabled?: boolean;
}) {
  const toast = useToast();
  const lock = useRef(false);
  const [saved, setSaved] = useState<ChatSaveTarget[]>(message.saved_targets ?? []);
  const [modalTarget, setModalTarget] = useState<ChatSaveTarget | null>(null);
  const [pending, setPending] = useState(false);
  const [synthesizing, setSynthesizing] = useState(false);
  const [synthesized, setSynthesized] = useState(false);
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [loadingSubjects, setLoadingSubjects] = useState(false);
  const [error, setError] = useState("");
  const [subjectId, setSubjectId] = useState(defaultSubjectId ?? "");
  const [name, setName] = useState(() => suggestedName(message.content));
  const [summary, setSummary] = useState("");
  const [content, setContent] = useState(message.content);
  const [viewMode, setViewMode] = useState<"preview" | "edit">("preview");
  const [saveToWorkspace, setSaveToWorkspace] = useState(true);

  useEffect(() => {
    if (!modalTarget) return;
    let active = true;
    setError("");
    setSynthesizing(true);
    setSynthesized(false);
    setViewMode("preview");
    const fallbackTitle = suggestedName(message.content);
    setName(fallbackTitle);
    setSummary("");
    setContent(message.content);
    setSaveToWorkspace(modalTarget === "note");

    void api.previewChatSave(message.session_id, message.id, {
      target: modalTarget,
      ...(defaultSubjectId ? { subject_id: defaultSubjectId } : {}),
    })
      .then((res) => {
        if (!active) return;
        if (res.title) setName(modalTarget === "knowledge_point" ? res.title.slice(0, 20) : res.title.slice(0, 80));
        if (res.summary) setSummary(res.summary.slice(0, 200));
        if (res.content) setContent(res.content);
        setSynthesized(Boolean(res.synthesized));
      })
      .catch(() => undefined)
      .finally(() => { if (active) setSynthesizing(false); });

    if (modalTarget === "knowledge_point") {
      setLoadingSubjects(true);
      void api.listSubjects()
        .then((rows) => { if (active) setSubjects(rows); })
        .catch(() => { if (active) setError("学科加载失败，请关闭后重试。"); })
        .finally(() => { if (active) setLoadingSubjects(false); });
    }
    return () => { active = false; };
  }, [modalTarget, message.id, message.session_id, message.content, defaultSubjectId]);

  async function confirmSave() {
    if (!modalTarget || lock.current || saved.includes(modalTarget)) return;
    lock.current = true;
    setPending(true);
    setError("");
    const target = modalTarget;
    try {
      const cleanTitle = name.trim();
      await api.saveChatMessage(message.session_id, message.id, {
        target,
        ...(target === "knowledge_point" ? { subject_id: subjectId, name: cleanTitle.slice(0, 20) } : {}),
        ...(cleanTitle ? { title: cleanTitle } : {}),
        ...(summary.trim() ? { summary: summary.trim() } : {}),
        ...(content.trim() ? { content: content.trim() } : {}),
        save_to_workspace: saveToWorkspace,
      });
      setSaved((old) => [...old, target]);
      setModalTarget(null);
      toast(
        target === "note"
          ? (saveToWorkspace ? "已整理存入学习档案、智慧库与学习工作区。" : "已整理存入学习档案与智慧库。")
          : "已提炼存入知识点与 S1 智慧库。",
        "success",
      );
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "保存失败，请重试。");
    } finally {
      lock.current = false;
      setPending(false);
    }
  }

  return <>
    <div className="chat-save-actions mt-3 flex flex-wrap gap-1" data-saved={saved.length > 0 || undefined} aria-label="消息保存操作">
      {(["note", "knowledge_point"] as const).map((target) => {
        const isSaved = saved.includes(target);
        const Icon = isSaved ? Check : target === "note" ? NotebookPen : BookPlus;
        const label = target === "note" ? "整理存笔记" : "提炼知识点";
        return <Button key={target} variant="ghost" className="!gap-1.5 !px-2 !text-[13px]"
          aria-label={isSaved ? `${label}：已保存` : label}
          disabled={disabled || pending || isSaved}
          onClick={() => {
            setSubjectId(defaultSubjectId ?? "");
            setModalTarget(target);
          }}>
          <Icon size={15} aria-hidden="true" />
          {isSaved ? "已保存" : label}
        </Button>;
      })}
    </div>

    {modalTarget && (
      <Modal
        title={modalTarget === "note" ? "AI 上下文整理存笔记" : "AI 上下文提炼知识点"}
        onClose={() => { if (!lock.current) setModalTarget(null); }}
      >
        <form className="space-y-3.5" onSubmit={(event) => { event.preventDefault(); void confirmSave(); }}>
          <div className="flex items-center gap-2 rounded-row bg-surface px-3 py-2 text-xs text-muted">
            <Sparkles size={13} className={`shrink-0 ${synthesizing ? "animate-pulse text-accent" : "text-accent"}`} />
            <span>
              {synthesizing
                ? "正在结合近期上下文剔除闲聊、整理核心内容…"
                : synthesized
                  ? "已由 AI 结合对话上下文整理提炼，可微调后保存（同步记入智慧库）"
                  : "已准备就绪，可微调后保存（同步记入智慧库）"}
            </span>
          </div>

          {modalTarget === "knowledge_point" && (
            <label className="block text-sm">学科
              <select aria-label="学科" className="mt-1.5 w-full" value={subjectId} required disabled={loadingSubjects || pending}
                onChange={(event) => setSubjectId(event.target.value)}>
                <option value="">{loadingSubjects ? "正在加载学科…" : "请选择学科"}</option>
                {subjects.map((subject) => <option key={subject.id} value={subject.id}>{subject.name}</option>)}
              </select>
            </label>
          )}

          <label className="block text-sm">{modalTarget === "note" ? "笔记标题" : "知识点名称"}
            <input
              className="mt-1.5 w-full"
              value={name}
              maxLength={modalTarget === "knowledge_point" ? 20 : 80}
              required
              disabled={pending}
              onChange={(event) => setName(event.target.value)}
            />
          </label>

          <div className="space-y-1.5">
            <div className="flex items-center justify-between">
              <span className="text-sm">整理正文</span>
              <button
                type="button"
                disabled={pending || synthesizing}
                onClick={() => setViewMode((m) => (m === "preview" ? "edit" : "preview"))}
                className="inline-flex items-center gap-1 rounded-control border border-line bg-surface px-2.5 py-1 text-xs text-muted transition-colors hover:border-accent hover:text-text disabled:opacity-50"
              >
                {viewMode === "preview" ? <Pencil size={12} /> : <Eye size={12} />}
                <span>{viewMode === "preview" ? "编辑 Markdown" : "排版预览"}</span>
              </button>
            </div>
            {viewMode === "edit" ? (
              <textarea
                aria-label="整理正文"
                rows={9}
                className="w-full resize-y rounded-control border border-line bg-surface p-2.5 font-mono text-xs leading-6 text-text focus:border-accent focus:outline-none"
                value={content}
                required
                disabled={pending || synthesizing}
                onChange={(event) => setContent(event.target.value)}
              />
            ) : (
              <div className="max-h-72 min-h-[140px] overflow-y-auto rounded-control border border-line bg-surface/60 px-3.5 py-2.5 text-sm [&_.markdown_p]:my-2">
                {synthesizing ? (
                  <p className="text-xs text-muted">正在结合上下文整理排版…</p>
                ) : (
                  <MarkdownAnswer content={content} />
                )}
              </div>
            )}
          </div>

          <label className="flex items-center gap-2 text-xs text-muted">
            <input
              type="checkbox"
              checked={saveToWorkspace}
              disabled={pending}
              onChange={(event) => setSaveToWorkspace(event.target.checked)}
              className="accent-accent"
            />
            <span>同步写入学习工作区（`对话笔记/`，方便后续微调与 A4 打印）</span>
          </label>

          {error && <p role="alert" className="text-sm text-negative">{error}</p>}
          {modalTarget === "knowledge_point" && !loadingSubjects && !error && subjects.length === 0 && (
            <p className="text-sm text-muted">请先在学科档案中创建学科，再保存知识点。</p>
          )}

          <div className="flex justify-end gap-2 pt-1">
            <Button variant="ghost" type="button" disabled={pending} onClick={() => setModalTarget(null)}>取消</Button>
            <Button
              type="submit"
              disabled={pending || synthesizing || !name.trim() || !content.trim() || (modalTarget === "knowledge_point" && (loadingSubjects || !subjectId))}
            >
              {pending ? "保存中…" : "确认保存"}
            </Button>
          </div>
        </form>
      </Modal>
    )}
  </>;
}
