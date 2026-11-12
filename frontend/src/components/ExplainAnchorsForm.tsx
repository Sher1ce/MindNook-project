import { useId, useRef, useState } from "react";
import { ChevronDown, ChevronUp, MessageSquareText, Send } from "lucide-react";
import { api } from "../api/client";
import type { ExplainAnchors } from "../api/types";
import { Button } from "./Button";
import { useToast } from "./Toast";

const EMPTY: ExplainAnchors = { method: "", reason: "", boundary: "", example: "" };

const anchorFields: { key: keyof ExplainAnchors; label: string; placeholder: string }[] = [
  { key: "method", label: "方法", placeholder: "我打算怎么讲：先…再…，最后…" },
  { key: "reason", label: "理由", placeholder: "为什么这样做：因为…所以…" },
  { key: "boundary", label: "边界", placeholder: "什么时候不适用、最容易错在哪…" },
  { key: "example", label: "新例", placeholder: "自己举一个讲义里没有的例子…" },
];

/**
 * 「能讲明白」入口：四锚点各一行 textarea，提交后新增讲解证据并刷新档位。
 * 答案不会被展示或回填，学生必须用自己的话讲。
 */
export function ExplainAnchorsForm({ knowledgePointId, onSubmitted }: {
  knowledgePointId: string;
  onSubmitted: () => void | Promise<void>;
}) {
  const toast = useToast();
  const panelId = useId();
  const firstFieldRef = useRef<HTMLTextAreaElement>(null);
  const [open, setOpen] = useState(false);
  const [values, setValues] = useState<ExplainAnchors>(EMPTY);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [attempted, setAttempted] = useState(false);

  function toggle() {
    setOpen(value => {
      const next = !value;
      if (next) window.setTimeout(() => firstFieldRef.current?.focus(), 60);
      return next;
    });
    setError("");
  }

  async function submit() {
    setAttempted(true);
    const missing = anchorFields.some(field => values[field.key].trim().length < 8);
    if (missing) {
      setError("四项都要填写，且每项至少写 8 个字");
      return;
    }
    setSaving(true);
    setError("");
    try {
      await api.explainKnowledgePoint(knowledgePointId, {
        method: values.method.trim(),
        reason: values.reason.trim(),
        boundary: values.boundary.trim(),
        example: values.example.trim(),
      });
    } catch (cause) {
      toast(cause);
      setError(cause instanceof Error ? cause.message : "提交失败，请重试");
      setSaving(false);
      return;
    }
    setSaving(false);
    setOpen(false);
    setAttempted(false);
    setValues(EMPTY);
    toast("四锚点已提交，掌握档位已刷新", "success");
    // 刷新失败不应把已经成功的提交说成失败，交给详情页静默处理。
    void onSubmitted();
  }

  return <section className="min-w-0 rounded-panel border border-line bg-surface p-3" aria-label="能讲明白四锚点">
    <div className="flex min-w-0 flex-wrap items-start justify-between gap-3">
      <div className="min-w-0 flex-1">
        <h3 className="flex items-center gap-2 text-sm font-semibold text-text">
          <MessageSquareText size={16} className="shrink-0 text-muted" aria-hidden="true" />
          能讲明白？用四锚点讲一遍
        </h3>
        <p className="mt-1 text-[13px] leading-5 text-muted">方法、理由、边界、新例——讲清这四件事，档位才真正作数。</p>
      </div>
      <Button
        variant="secondary"
        className="min-h-11 shrink-0"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={toggle}
      >
        {open ? <>收起表单 <ChevronUp size={15} aria-hidden="true" /></> : <>能讲明白 <ChevronDown size={15} aria-hidden="true" /></>}
      </Button>
    </div>
    {open && <div id={panelId} className="mt-3 space-y-3 border-t border-line pt-3">
      {anchorFields.map((field, index) => {
        const invalid = attempted && values[field.key].trim().length < 8;
        return <label key={field.key} className="block min-w-0">
          <span className="mb-1 flex items-center gap-1.5 text-sm font-medium text-text">
            {field.label}
            <span className="text-[13px] font-normal text-muted">（锚点 {index + 1}）</span>
          </span>
          <textarea
            ref={field.key === "method" ? firstFieldRef : undefined}
            rows={1}
            maxLength={2000}
            className={`w-full resize-y text-sm ${invalid ? "!border-negative" : ""}`}
            placeholder={field.placeholder}
            value={values[field.key]}
            aria-label={`${field.label}：${field.placeholder}`}
            aria-invalid={invalid || undefined}
            onChange={event => setValues(current => ({ ...current, [field.key]: event.target.value }))}
          />
        </label>;
      })}
      {error && <p role="alert" className="text-[13px] text-negative">{error}</p>}
      <div className="flex min-w-0 flex-wrap items-center gap-2">
        <Button busy={saving} className="min-h-11" onClick={() => void submit()}><Send size={15} aria-hidden="true" />提交四锚点</Button>
        <p className="text-[13px] leading-5 text-muted">提交会新增一条讲解证据，并自动刷新掌握档位。</p>
      </div>
    </div>}
  </section>;
}
