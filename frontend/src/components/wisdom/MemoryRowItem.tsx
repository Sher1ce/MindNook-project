import { useState } from "react";
import { Link } from "react-router-dom";
import { ArrowUpRight, Check, ChevronDown, ChevronUp, FileSearch, PencilLine, Trash2, X } from "lucide-react";
import type { ConfidenceLevel, LearnerMemory, MemoryStatus, MemoryUpdateInput } from "../../api/types";
import { Button } from "../Button";
import { MarkdownAnswer } from "../MarkdownAnswer";

const EVENT_KIND_LABELS: Record<string, string> = {
  questioning: "提问盲区",
  training: "定时训练",
  practice: "边学边练",
  self_eval: "防蒙对校准",
};

const CONFIDENCE_LABELS: Record<ConfidenceLevel, string> = {
  solid: "稳固掌握",
  eliminated: "排除法作答",
  guessed: "蒙对嫌疑",
};

function formatDate(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleDateString("zh-CN", { month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" });
}

function summarizeEvidenceEntries(detail: Record<string, unknown> | undefined): Array<[string, string]> {
  if (!detail || typeof detail !== "object") return [];
  const entries: Array<[string, string]> = [];
  for (const [k, v] of Object.entries(detail)) {
    if (v === null || v === undefined || v === "") continue;
    const text = typeof v === "string" ? v : JSON.stringify(v);
    if (!text || text === "{}" || text === "[]") continue;
    entries.push([k, text.length > 160 ? `${text.slice(0, 160)}…` : text]);
    if (entries.length >= 6) break;
  }
  return entries;
}

interface MemoryRowItemProps {
  item: LearnerMemory;
  isCore?: boolean;
  selecting: boolean;
  selected: boolean;
  onToggleSelect: (id: string) => void;
  onInlineSave: (id: string, patch: MemoryUpdateInput) => Promise<void>;
  onToggleStatus?: (item: LearnerMemory, next: MemoryStatus) => void;
  onRequestDelete: (item: LearnerMemory) => void;
}

/** 透明化记忆细线行：展示 Agent 记住了什么 + 来源/证据披露 + 一键行内纠偏编辑 + 删除遗忘。 */
export function MemoryRowItem({
  item,
  isCore = false,
  selecting,
  selected,
  onToggleSelect,
  onInlineSave,
  onToggleStatus,
  onRequestDelete,
}: MemoryRowItemProps) {
  const [editing, setEditing] = useState(false);
  const [evidenceOpen, setEvidenceOpen] = useState(false);
  const [saving, setSaving] = useState(false);

  const [title, setTitle] = useState(item.title);
  const [summary, setSummary] = useState(item.summary);
  const [errorTag, setErrorTag] = useState(item.error_tag ?? "");
  const [selfNote, setSelfNote] = useState(item.self_note ?? "");

  const evidenceEntries = summarizeEvidenceEntries(item.detail);
  const hasEvidence = Boolean(
    item.source_ref ||
      item.session_id ||
      item.confidence_level ||
      item.occurrence_count > 1 ||
      item.attempt_count > 0 ||
      evidenceEntries.length > 0,
  );

  function startInlineEdit() {
    setTitle(item.title);
    setSummary(item.summary);
    setErrorTag(item.error_tag ?? "");
    setSelfNote(item.self_note ?? "");
    setEditing(true);
  }

  async function handleSaveCorrection() {
    if (!summary.trim() || saving) return;
    setSaving(true);
    try {
      await onInlineSave(item.id, {
        title: title.trim() || item.title,
        summary: summary.trim(),
        error_tag: errorTag.trim() || null,
        self_note: selfNote.trim() || null,
      });
      setEditing(false);
    } finally {
      setSaving(false);
    }
  }

  const tierLabel = isCore
    ? "中枢核心"
    : item.event_kind
      ? (EVENT_KIND_LABELS[item.event_kind] ?? item.event_kind)
      : item.tier === "subject"
        ? "学科画像"
        : "章节水位";

  return (
    <li className="px-4 py-3 transition-colors hover:bg-right-pane/35">
      <div className="flex flex-wrap items-start justify-between gap-3">
        {selecting && (
          <input
            type="checkbox"
            checked={selected}
            onChange={() => onToggleSelect(item.id)}
            aria-label={`选择 ${item.title || "记忆"}`}
            className="mt-1 h-4 w-4 shrink-0 rounded border-control accent-accent"
          />
        )}

        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-1.5 text-xs">
            <span className="rounded bg-surface px-1.5 py-0.5 text-[11px] font-medium text-text">{tierLabel}</span>
            {item.is_baseline && <span className="text-[11px] text-muted">· 初学基线</span>}
            {item.error_tag && (
              <span className="rounded bg-accent-soft px-1.5 py-0.5 text-[11px] font-medium text-accent-soft-ink">
                #{item.error_tag}
              </span>
            )}
            {item.confidence_level && (
              <span className="text-[11px] text-muted">· {CONFIDENCE_LABELS[item.confidence_level]}</span>
            )}
            {item.status === "resolved" && <span className="text-[11px] font-medium text-positive">· 已攻克</span>}
            {item.status === "superseded" && <span className="text-[11px] text-muted">· 已覆盖</span>}
          </div>

          <p className="mt-1 text-sm font-medium text-text">{item.title || (isCore ? "核心偏好" : "学习记录")}</p>

          <div className="mt-0.5 text-xs leading-5 text-muted [&_.markdown]:text-inherit [&_.markdown]:leading-5 [&_.markdown_p]:my-0">
            <MarkdownAnswer content={item.summary} />
          </div>

          {item.self_note && (
            <p className="mt-1.5 rounded-row border border-rule/80 bg-surface/70 px-2.5 py-1.5 text-xs text-text">
              纠偏自述：{item.self_note}
            </p>
          )}

          {/* 来源与证据透明栏 */}
          <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-muted">
            <span className="num">更新于 {formatDate(item.updated_at)}</span>
            {item.occurrence_count > 1 && <span className="num">印证 {item.occurrence_count} 次</span>}
            {item.attempt_count > 0 && (
              <span className="num">
                作答 {item.attempt_count} 次
                {typeof item.accuracy === "number" ? `（正确率 ${Math.round(item.accuracy * 100)}%）` : ""}
              </span>
            )}
            {item.source_ref && (
              <span className="truncate max-w-[240px]" title={item.source_ref}>
                来源：{item.source_ref}
              </span>
            )}
            {item.session_id && (
              <Link
                to={`/chat?session=${encodeURIComponent(item.session_id)}`}
                className="inline-flex items-center gap-0.5 font-medium text-accent hover:underline"
              >
                原对话
                <ArrowUpRight size={11} aria-hidden="true" />
              </Link>
            )}
            {hasEvidence && evidenceEntries.length > 0 && (
              <button
                type="button"
                onClick={() => setEvidenceOpen((open) => !open)}
                className="inline-flex items-center gap-0.5 font-medium text-muted hover:text-text"
              >
                <FileSearch size={11} aria-hidden="true" />
                证据详情
                {evidenceOpen ? <ChevronUp size={11} aria-hidden="true" /> : <ChevronDown size={11} aria-hidden="true" />}
              </button>
            )}
          </div>

          {evidenceOpen && evidenceEntries.length > 0 && (
            <dl className="mt-2 grid gap-1 rounded-row border border-rule bg-right-pane/70 px-3 py-2 text-[11px] sm:grid-cols-2">
              {evidenceEntries.map(([key, value]) => (
                <div key={key} className="min-w-0">
                  <dt className="font-mono text-[10px] text-muted">{key}</dt>
                  <dd className="break-words text-text">{value}</dd>
                </div>
              ))}
            </dl>
          )}
        </div>

        {/* 右侧操作：一键纠偏 / 攻克 / 遗忘删除 */}
        <div className="flex shrink-0 flex-wrap items-center gap-1">
          <Button
            variant="ghost"
            className="!h-7 !min-h-7 !px-2 text-xs text-accent hover:bg-accent-soft/70"
            onClick={() => (editing ? setEditing(false) : startInlineEdit())}
          >
            <PencilLine size={12} aria-hidden="true" />
            {editing ? "收起" : "纠偏"}
          </Button>
          {!isCore && onToggleStatus && (
            item.status === "active" ? (
              <Button variant="ghost" className="!h-7 !min-h-7 !px-2 text-xs" onClick={() => onToggleStatus(item, "resolved")}>
                标为已攻克
              </Button>
            ) : (
              <Button variant="ghost" className="!h-7 !min-h-7 !px-2 text-xs" onClick={() => onToggleStatus(item, "active")}>
                恢复
              </Button>
            )
          )}
          <Button
            variant="ghost"
            className="!h-7 !min-h-7 !px-2 text-xs text-muted hover:bg-cinnabar-soft hover:text-cinnabar"
            onClick={() => onRequestDelete(item)}
          >
            <Trash2 size={12} aria-hidden="true" />
            遗忘
          </Button>
        </div>
      </div>

      {/* 行内一键纠偏表单 */}
      {editing && (
        <div className="mt-3 rounded-row border border-accent/35 bg-canvas p-3 space-y-2.5">
          <div className="flex items-center justify-between text-xs font-medium text-accent">
            <span>纠偏这条记忆（修改后立即生效于后续对话）</span>
            <button
              type="button"
              aria-label="关闭纠偏编辑"
              onClick={() => setEditing(false)}
              className="text-muted hover:text-text"
            >
              <X size={13} aria-hidden="true" />
            </button>
          </div>
          <div className="grid gap-2.5 sm:grid-cols-2">
            <label className="block text-xs">
              <span className="mb-1 block text-muted">标题</span>
              <input
                type="text"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                className="h-8 w-full text-xs"
              />
            </label>
            <label className="block text-xs">
              <span className="mb-1 block text-muted">错因/标签</span>
              <input
                type="text"
                value={errorTag}
                onChange={(e) => setErrorTag(e.target.value)}
                placeholder="可选，如：边界条件"
                className="h-8 w-full text-xs"
              />
            </label>
          </div>
          <label className="block text-xs">
            <span className="mb-1 block text-muted">纠偏后的记忆摘要</span>
            <textarea
              rows={3}
              value={summary}
              onChange={(e) => setSummary(e.target.value)}
              className="w-full text-xs leading-relaxed"
            />
          </label>
          <label className="block text-xs">
            <span className="mb-1 block text-muted">补充说明 / 纠偏依据（可选）</span>
            <input
              type="text"
              value={selfNote}
              onChange={(e) => setSelfNote(e.target.value)}
              placeholder="例如：这部分已经掌握，不用再反复提示"
              className="h-8 w-full text-xs"
            />
          </label>
          <div className="flex justify-end gap-2 pt-1">
            <Button variant="secondary" className="!h-7 !min-h-7 !px-2.5 text-xs" onClick={() => setEditing(false)}>
              取消
            </Button>
            <Button
              className="!h-7 !min-h-7 !px-2.5 text-xs"
              busy={saving}
              disabled={!summary.trim()}
              onClick={() => void handleSaveCorrection()}
            >
              <Check size={12} aria-hidden="true" />
              保存纠偏
            </Button>
          </div>
        </div>
      )}
    </li>
  );
}
