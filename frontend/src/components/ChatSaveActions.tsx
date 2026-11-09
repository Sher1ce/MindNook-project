import { useEffect, useRef, useState } from "react";
import { BookPlus, Check, NotebookPen } from "lucide-react";
import { api } from "../api/client";
import type { ChatMessage, Subject } from "../api/types";
import { Button } from "./Button";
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
  const [pending, setPending] = useState<ChatSaveTarget | null>(null);
  const [open, setOpen] = useState(false);
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [subjectId, setSubjectId] = useState(defaultSubjectId ?? "");
  const [name, setName] = useState(() => suggestedName(message.content));

  useEffect(() => {
    if (!open) return;
    let active = true;
    setLoading(true);
    setError("");
    api.listSubjects().then((rows) => { if (active) setSubjects(rows); })
      .catch(() => { if (active) setError("学科加载失败，请关闭后重试。"); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [open]);

  async function save(target: ChatSaveTarget) {
    if (lock.current || saved.includes(target)) return;
    lock.current = true;
    setPending(target);
    setError("");
    try {
      await api.saveChatMessage(message.session_id, message.id, {
        target, ...(target === "knowledge_point" ? { subject_id: subjectId, name: name.trim() } : {}),
      });
      setSaved((old) => [...old, target]);
      setOpen(false);
      toast("已存入学习档案", "success");
    } catch (cause) {
      if (open) setError(cause instanceof Error ? cause.message : "保存失败，请重试。");
      else toast(cause);
    } finally {
      lock.current = false;
      setPending(null);
    }
  }

  return <>
    <div className="chat-save-actions mt-3 flex flex-wrap gap-1" data-saved={saved.length > 0 || undefined} aria-label="消息保存操作">
      {(["note", "knowledge_point"] as const).map((target) => {
        const isSaved = saved.includes(target);
        const Icon = isSaved ? Check : target === "note" ? NotebookPen : BookPlus;
        const label = target === "note" ? "存为笔记" : "存入知识点";
        return <Button key={target} variant="ghost" className="!gap-1.5 !px-2 !text-[13px]"
          aria-label={isSaved ? `${label}：已保存` : label}
          disabled={disabled || pending !== null || isSaved}
          onClick={() => {
            if (target === "note") void save(target);
            else {
              setSubjectId(defaultSubjectId ?? "");
              setName(suggestedName(message.content));
              setOpen(true);
            }
          }}>
          <Icon size={15} aria-hidden="true" />
          {isSaved ? "已保存" : pending === target ? "保存中…" : label}
        </Button>;
      })}
    </div>
    {open && <Modal compact title="存入知识点" onClose={() => { if (!lock.current) setOpen(false); }}>
      <form className="space-y-4" onSubmit={(event) => { event.preventDefault(); void save("knowledge_point"); }}>
        <label className="block text-sm">学科
          <select aria-label="学科" className="mt-2 w-full" value={subjectId} required disabled={loading || pending !== null}
            onChange={(event) => setSubjectId(event.target.value)}>
            <option value="">{loading ? "正在加载学科…" : "请选择学科"}</option>
            {subjects.map((subject) => <option key={subject.id} value={subject.id}>{subject.name}</option>)}
          </select>
        </label>
        <label className="block text-sm">名称
          <input className="mt-2 w-full" value={name} maxLength={20} required disabled={pending !== null}
            onChange={(event) => setName(event.target.value)} aria-describedby={`name-limit-${message.id}`} />
        </label>
        <p id={`name-limit-${message.id}`} className="text-[13px] text-muted">{name.length}/20 字，保留原回答和引用来源。</p>
        {error && <p role="alert" className="text-sm text-negative">{error}</p>}
        {!loading && !error && subjects.length === 0 && <p className="text-sm text-muted">请先在学科档案中创建学科，再保存知识点。</p>}
        <div className="flex justify-end gap-2">
          <Button variant="ghost" type="button" disabled={pending !== null} onClick={() => setOpen(false)}>取消</Button>
          <Button type="submit" disabled={loading || pending !== null || !subjectId || !name.trim()}>
            {pending ? "保存中…" : "确认保存"}
          </Button>
        </div>
      </form>
    </Modal>}
  </>;
}
