import { useState, type FormEvent } from "react";
import { BookOpen, Check, FolderKanban } from "lucide-react";
import { api } from "../../api/client";
import type { NotebookMode, Subject } from "../../api/types";
import { Button } from "../Button";
import { Modal } from "../Modal";
import { useToast } from "../Toast";
import { writeStoredNotebookMode } from "./subjectWorkspaceFallback";

interface NewNotebookModalProps {
  onClose: () => void;
  onCreated: (subject: Subject) => void;
}

const MODE_OPTIONS: Array<{
  mode: NotebookMode;
  title: string;
  tag: string;
  description: string;
  Icon: typeof BookOpen;
  toneClass: string;
}> = [
  {
    mode: "project",
    title: "资料问答 / 课题梳理",
    tag: "资料梳理",
    description: "按主题分组对话，以所上传资料为依据，适合论文研读与期末整理",
    Icon: FolderKanban,
    toneClass: "bg-jade-soft text-jade",
  },
  {
    mode: "study",
    title: "系统学习 / 备考课程",
    tag: "系统学习",
    description: "建目标、生成学习路径、做题追踪掌握度与 24h 复测",
    Icon: BookOpen,
    toneClass: "bg-accent-soft text-accent",
  },
];

export function NewNotebookModal({ onClose, onCreated }: NewNotebookModalProps) {
  const toast = useToast();
  const [name, setName] = useState("");
  const [mode, setMode] = useState<NotebookMode>("study");
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    const trimmed = name.trim();
    if (!trimmed || submitting) return;
    setSubmitting(true);
    try {
      const created = await api.createSubject({
        name: trimmed,
        notebook_mode: mode,
      });
      writeStoredNotebookMode(created.id, created.notebook_mode ?? mode);
      window.dispatchEvent(new CustomEvent("mindnook:subjects-changed"));
      toast(`已创建笔记本「${created.name}」`, "success");
      onCreated(created);
    } catch (cause) {
      toast(cause);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Modal title="新建学科笔记本" onClose={onClose}>
      <form onSubmit={(e) => void handleSubmit(e)} className="space-y-5">
        <div>
          <label htmlFor="new-notebook-name" className="block text-[13px] font-medium text-text">
            笔记本名称
          </label>
          <input
            id="new-notebook-name"
            type="text"
            autoFocus
            maxLength={60}
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="例如：C++、信号与系统、毕业论文研读"
            className="mt-1.5 h-10 w-full rounded-control border border-control bg-ground px-3 text-[14px] text-text placeholder:text-muted/70 focus:border-accent focus:outline-none focus-visible:ring-2 focus-visible:ring-accent/25"
          />
        </div>

        <div>
          <div className="mb-2 text-[13px] font-medium text-text">选择笔记本模式</div>
          <div role="radiogroup" aria-label="笔记本模式" className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            {MODE_OPTIONS.map((option) => {
              const selected = mode === option.mode;
              const Icon = option.Icon;
              return (
                <button
                  key={option.mode}
                  type="button"
                  role="radio"
                  aria-checked={selected}
                  onClick={() => setMode(option.mode)}
                  className={`group relative flex flex-col items-start rounded-panel border p-4 text-left transition-colors ${
                    selected
                      ? "border-accent bg-accent-soft/45"
                      : "border-line bg-right-pane hover:border-control hover:bg-surface/60"
                  }`}
                >
                  <div className="flex w-full items-center justify-between gap-2">
                    <span className={`inline-flex h-8 w-8 items-center justify-center rounded-control ${option.toneClass}`}>
                      <Icon size={16} aria-hidden="true" />
                    </span>
                    <span
                      className={`inline-flex h-5 w-5 items-center justify-center rounded-full border transition-colors ${
                        selected
                          ? "border-accent bg-accent text-accent-ink"
                          : "border-control bg-ground text-transparent"
                      }`}
                    >
                      <Check size={12} aria-hidden="true" />
                    </span>
                  </div>
                  <div className="mt-3 text-[14px] font-semibold text-text">{option.title}</div>
                  <p className="mt-1 text-[12px] leading-relaxed text-muted">{option.description}</p>
                </button>
              );
            })}
          </div>
          <p className="mt-2 text-[12px] text-muted">
            创建后可随时在笔记本顶部一键切换模式，已上传资料与历史对话会自动保留。
          </p>
        </div>

        <div className="flex items-center justify-end gap-2 border-t border-rule pt-4">
          <Button type="button" variant="ghost" onClick={onClose} disabled={submitting}>
            取消
          </Button>
          <Button type="submit" variant="primary" disabled={!name.trim() || submitting}>
            {submitting ? "创建中…" : "创建并进入"}
          </Button>
        </div>
      </form>
    </Modal>
  );
}
