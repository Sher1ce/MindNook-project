import { useState } from "react";
import { SlidersHorizontal } from "lucide-react";
import type { AgentConfirmationPreview, AgentRunReviseInput } from "../../api/types";
import { Button } from "../Button";

interface RunReviseFormProps {
  preview?: AgentConfirmationPreview;
  busy: boolean;
  disabled: boolean;
  onCancel: () => void;
  onSubmit: (payload: Omit<AgentRunReviseInput, "confirmation_id" | "step_id">) => Promise<void>;
}

function initialTitleFromPreview(preview?: AgentConfirmationPreview): string {
  if (preview?.title) return preview.title;
  const raw = preview?.changes?.title;
  return typeof raw === "string" ? raw : "";
}

function initialOutlineFromPreview(preview?: AgentConfirmationPreview): string {
  if (preview?.preview_excerpt) return preview.preview_excerpt;
  const lessons = preview?.changes?.lessons;
  if (Array.isArray(lessons)) {
    return lessons
      .map((item, idx) => {
        if (typeof item === "string") return `${idx + 1}. ${item}`;
        if (item && typeof item === "object" && "title" in item) {
          return `${idx + 1}. ${String((item as { title: unknown }).title ?? "")}`;
        }
        return "";
      })
      .filter(Boolean)
      .join("\n");
  }
  const content = preview?.changes?.content;
  if (typeof content === "string") return content;
  return "";
}

export function RunReviseForm({ preview, busy, disabled, onCancel, onSubmit }: RunReviseFormProps) {
  const [title, setTitle] = useState(() => initialTitleFromPreview(preview));
  const [outline, setOutline] = useState(() => initialOutlineFromPreview(preview));
  const [note, setNote] = useState("");

  const canSubmit = Boolean(title.trim() || outline.trim() || note.trim()) && !busy && !disabled;

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    if (!canSubmit) return;
    await onSubmit({
      ...(title.trim() ? { title: title.trim() } : {}),
      ...(outline.trim() ? { outline: outline.trim() } : {}),
      ...(note.trim() ? { note: note.trim() } : {}),
      changes: {
        ...(title.trim() ? { title: title.trim() } : {}),
        ...(outline.trim() ? { outline: outline.trim() } : {}),
        ...(note.trim() ? { note: note.trim() } : {}),
      },
    });
  }

  return (
    <form
      onSubmit={(e) => void handleSubmit(e)}
      className="space-y-2.5 border-b border-line bg-surface/40 px-3.5 py-3 text-xs"
    >
      <div className="flex items-center gap-1.5 font-medium text-text">
        <SlidersHorizontal size={12} className="text-accent" aria-hidden="true" />
        <span>微调审批参数</span>
      </div>
      <div className="grid gap-2">
        <label className="grid gap-1">
          <span className="text-[11px] text-muted">标题（可选）</span>
          <input
            type="text"
            value={title}
            disabled={busy || disabled}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="修改生成的标题或目标名称"
            className="h-8 rounded-control border border-control bg-ground px-2.5 text-xs"
          />
        </label>
        <label className="grid gap-1">
          <span className="text-[11px] text-muted">大纲 / 内容调整（可选）</span>
          <textarea
            rows={3}
            value={outline}
            disabled={busy || disabled}
            onChange={(e) => setOutline(e.target.value)}
            placeholder="输入需要调整的大纲条目或内容摘要"
            className="rounded-control border border-control bg-ground px-2.5 py-1.5 text-xs leading-relaxed"
          />
        </label>
        <label className="grid gap-1">
          <span className="text-[11px] text-muted">补充说明（可选）</span>
          <input
            type="text"
            value={note}
            disabled={busy || disabled}
            onChange={(e) => setNote(e.target.value)}
            placeholder="例如：精简第 3 节、保留原有编号、侧重例题推导"
            className="h-8 rounded-control border border-control bg-ground px-2.5 text-xs"
          />
        </label>
      </div>
      <div className="flex items-center justify-end gap-2 pt-0.5">
        <Button type="button" variant="ghost" className="!min-h-8 !px-2.5 text-xs" disabled={busy} onClick={onCancel}>
          收起
        </Button>
        <Button type="submit" variant="secondary" className="!min-h-8 !px-3 text-xs" busy={busy} disabled={!canSubmit}>
          提交微调并刷新预览
        </Button>
      </div>
    </form>
  );
}
