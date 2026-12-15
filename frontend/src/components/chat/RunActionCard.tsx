import { useState } from "react";
import { CheckCircle2, ChevronDown, ChevronUp, ExternalLink, FileDiff, RotateCcw, ShieldCheck, X } from "lucide-react";
import { Link } from "react-router-dom";
import { api } from "../../api/client";
import type { AgentConfirmationRequired } from "../../api/types";
import { Badge } from "../Badge";
import { Button } from "../Button";
import { useToast } from "../Toast";

type ActionCardState = "pending" | "approved" | "cancelled" | "undone";

function renderDiffLines(diff: string) {
  const lines = diff.split(/\r?\n/);
  return lines.map((line, index) => {
    const isAdd = line.startsWith("+") && !line.startsWith("+++");
    const isDel = line.startsWith("-") && !line.startsWith("---");
    const isMeta = line.startsWith("@@") || line.startsWith("---") || line.startsWith("+++");
    return (
      <div
        key={index}
        className={
          isAdd
            ? "bg-positive/10 px-2.5 text-positive"
            : isDel
              ? "bg-negative/10 px-2.5 text-negative line-through opacity-85"
              : isMeta
                ? "bg-surface/80 px-2.5 text-[11px] font-medium text-muted"
                : "px-2.5 text-text/85"
        }
      >
        <span className="whitespace-pre-wrap break-all">{line || " "}</span>
      </div>
    );
  });
}

export function RunActionCard({
  confirmation,
  disabled = false,
}: {
  confirmation: AgentConfirmationRequired;
  disabled?: boolean;
}) {
  const toast = useToast();
  const [state, setState] = useState<ActionCardState>("pending");
  const [busy, setBusy] = useState(false);
  const [expanded, setExpanded] = useState(true);
  const [verifiedHash, setVerifiedHash] = useState<string | null>(null);
  const [error, setError] = useState("");

  const path = confirmation.preview?.path || "工作区文件";
  const diff = confirmation.preview?.diff || "";
  const workspaceUrl = `/notes/archive?tab=workspace&file=${encodeURIComponent(path)}`;

  async function handleConfirm(decision: "approve" | "cancel") {
    if (busy || disabled || state !== "pending") return;
    setBusy(true);
    setError("");
    try {
      const res = await api.confirmAgentRun(confirmation.run_id, confirmation.confirmation_id, decision);
      if (decision === "approve") {
        setState("approved");
        setVerifiedHash(res.verification?.content_hash ?? null);
        window.dispatchEvent(new CustomEvent("mindnook:workspace-changed", { detail: { path } }));
        toast(`已更新「${path}」并通过回读验证`, "success");
      } else {
        setState("cancelled");
        toast("已取消本次写入操作");
      }
    } catch (cause) {
      const msg = cause instanceof Error ? cause.message : "操作失败，请重试";
      setError(msg);
      toast(msg, "error");
    } finally {
      setBusy(false);
    }
  }

  async function handleUndo() {
    if (busy || disabled || state !== "approved") return;
    setBusy(true);
    setError("");
    try {
      await api.undoAgentRun(confirmation.run_id, confirmation.step_id);
      setState("undone");
      window.dispatchEvent(new CustomEvent("mindnook:workspace-changed", { detail: { path } }));
      toast(`已撤销对「${path}」的修改`, "success");
    } catch (cause) {
      const msg = cause instanceof Error ? cause.message : "撤销失败，文件可能已被再次修改";
      setError(msg);
      toast(msg, "error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div
      role="region"
      aria-label={`工作区写入确认：${path}`}
      className="my-3 overflow-hidden rounded-panel border border-line bg-ground shadow-card"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line bg-surface/55 px-3.5 py-2.5">
        <div className="flex min-w-0 items-center gap-2">
          <FileDiff size={15} className="shrink-0 text-accent" aria-hidden="true" />
          <span className="truncate font-mono text-xs font-semibold text-text" title={path}>
            {path}
          </span>
          {state === "pending" && <Badge tone="warning">待确认</Badge>}
          {state === "approved" && (
            <Badge tone="positive">
              <span className="inline-flex items-center gap-1">
                <ShieldCheck size={11} aria-hidden="true" />已写入 · 已验证
              </span>
            </Badge>
          )}
          {state === "undone" && <Badge tone="neutral">已撤销</Badge>}
          {state === "cancelled" && <Badge tone="neutral">已取消</Badge>}
        </div>

        <div className="flex shrink-0 items-center gap-2">
          <Link
            to={workspaceUrl}
            className="inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-control px-2 py-1 text-xs font-medium text-muted transition-colors hover:bg-surface hover:text-text"
          >
            打开工作区 <ExternalLink size={11} aria-hidden="true" />
          </Link>
          {diff && (
            <button
              type="button"
              onClick={() => setExpanded((prev) => !prev)}
              aria-expanded={expanded}
              className="inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-control px-1.5 py-1 text-xs text-muted hover:bg-surface hover:text-text"
            >
              {expanded ? <ChevronUp size={13} aria-hidden="true" /> : <ChevronDown size={13} aria-hidden="true" />}
              {expanded ? "收起差异" : "查看差异"}
            </button>
          )}
        </div>
      </div>

      {diff && expanded && (
        <div className="max-h-56 overflow-y-auto border-b border-line bg-canvas/50 py-2 font-mono text-[12px] leading-5">
          {renderDiffLines(diff)}
        </div>
      )}

      {error && (
        <p role="alert" className="border-b border-line bg-negative/5 px-3.5 py-2 text-xs text-negative">
          {error}
        </p>
      )}

      <div className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5 text-xs">
        {state === "pending" ? (
          <>
            <span className="text-muted">确认后将原子写入工作区并回读校验，支持一键撤销。</span>
            <div className="flex flex-wrap items-center gap-2">
              <Button
                variant="secondary"
                className="!min-h-8 !px-3 text-xs"
                disabled={busy || disabled}
                onClick={() => void handleConfirm("cancel")}
              >
                <X size={13} aria-hidden="true" />取消
              </Button>
              <Button
                className="!min-h-8 !px-3 text-xs"
                busy={busy}
                disabled={disabled}
                onClick={() => void handleConfirm("approve")}
              >
                <CheckCircle2 size={13} aria-hidden="true" />确认修改
              </Button>
            </div>
          </>
        ) : state === "approved" ? (
          <>
            <span className="text-muted">
              已通过内容哈希回读校验{verifiedHash ? `（${verifiedHash.slice(0, 8)}）` : ""}。
            </span>
            <Button
              variant="secondary"
              className="!min-h-8 !px-3 text-xs"
              busy={busy}
              disabled={disabled}
              onClick={() => void handleUndo()}
            >
              <RotateCcw size={13} aria-hidden="true" />撤销修改
            </Button>
          </>
        ) : (
          <span className="text-muted">
            {state === "undone" ? "已恢复修改前的工作区文件内容。" : "未改动工作区文件。"}
          </span>
        )}
      </div>
    </div>
  );
}
