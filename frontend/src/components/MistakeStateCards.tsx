import { useId, useRef, useState } from "react";
import { AlertTriangle, ArrowRight, CheckCircle2, Clock } from "lucide-react";
import { api, ApiError } from "../api/client";
import type { ErrorTag, MistakeState, MistakeStatus, MistakeTransition } from "../api/types";
import { newIdempotencyKey } from "../utils/learning";
import { formatMistakeTime, type redoEntry, type redoTiming } from "../utils/mistakeStates";
import { Button } from "./Button";
import { MarkdownAnswer } from "./MarkdownAnswer";
import { MistakeStatusBadge } from "./MistakeStatusBadge";

const ERROR_TAG_OPTIONS: { value: ErrorTag; label: string }[] = [
  { value: "concept", label: "概念不清" },
  { value: "formula", label: "公式记错" },
  { value: "calculation", label: "计算失误" },
  { value: "reading", label: "审题遗漏" },
  { value: "method", label: "方法卡壳" },
  { value: "other", label: "其他" },
];
export const ERROR_TAG_LABELS = Object.fromEntries(ERROR_TAG_OPTIONS.map((o) => [o.value, o.label])) as Record<string, string>;

export function MistakeCardDetails({
  detailId, current, status, timing, entry, revealed, onRedo, onReveal, onSaved, onConflict,
}: {
  detailId: string;
  current: MistakeState;
  status: MistakeStatus;
  timing: ReturnType<typeof redoTiming>;
  entry: ReturnType<typeof redoEntry>;
  revealed: boolean;
  onRedo: () => void;
  onReveal: () => void;
  onSaved: (mistake: MistakeState) => void;
  onConflict: () => void;
}) {
  return (
    <div id={detailId} className="mt-4 space-y-4 border-t border-line pt-4">
      {status === "pending" ? (
        <CorrectionForm item={current} onSaved={onSaved} onConflict={onConflict} />
      ) : (
        <div className="grid gap-3 sm:grid-cols-2">
          <TextBlock title="错因">{current.cause || "未填写"}</TextBlock>
          <TextBlock title="订正">{current.fix || "未填写"}</TextBlock>
        </div>
      )}

      {status === "corrected" && (
        <section aria-label="复做核验" className="rounded-row border border-line p-3 sm:p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h4 className="text-sm font-medium text-text">复做核验</h4>
            <span className={`inline-flex items-center gap-1 text-[13px] ${timing.due ? "text-positive" : "text-muted"}`}>
              <Clock size={14} aria-hidden="true" />
              {timing.atLabel ? `可重做时间 ${timing.atLabel}${timing.due ? "（已到）" : "（未到）"}` : "等待可重做时间"}
            </span>
          </div>
          <p className="mt-2 break-words text-[13px] leading-5 text-muted">{timing.hint}</p>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <Button variant={timing.due ? "primary" : "secondary"} disabled={!timing.due} onClick={onRedo}>
              {timing.due ? entry.label : "等待可重做"}
            </Button>
            <span className="text-[13px] text-muted">{entry.hint}</span>
          </div>
        </section>
      )}

      {current.redone_at && status === "redo_passed" && (
        <p className="flex flex-wrap items-center gap-1.5 text-[13px] text-positive">
          <CheckCircle2 size={15} aria-hidden="true" />复做通过：{formatMistakeTime(current.redone_at)}
        </p>
      )}

      {current.corrected_at && status !== "pending" && (
        <p className="text-[13px] text-muted">订正于 {formatMistakeTime(current.corrected_at)}</p>
      )}

      {current.calibration_reason && (
        <p role="status" className="flex flex-wrap items-start gap-1.5 rounded-row border border-line bg-surface p-3 text-[13px] text-warning">
          <AlertTriangle size={15} className="mt-0.5 shrink-0" aria-hidden="true" />
          <span className="min-w-0 break-words">待校准：{current.calibration_reason}</span>
        </p>
      )}

      <TransitionTimeline transitions={current.transitions ?? []} />

      <AnswerPanel mistake={current} revealed={revealed} onToggle={onReveal} />

      <p className="text-[13px] leading-5 text-muted">状态不能手动改：由服务端按订正与独立复做证据推进。</p>
    </div>
  );
}

function TextBlock({ title, children }: { title: string; children: string }) {
  return (
    <section className="min-w-0 rounded-row bg-surface p-3">
      <h4 className="text-[13px] font-medium text-muted">{title}</h4>
      <p className="mt-1 whitespace-pre-wrap break-words text-sm leading-6 text-text">{children}</p>
    </section>
  );
}

function CorrectionForm({ item, onSaved, onConflict }: {
  item: MistakeState;
  onSaved: (mistake: MistakeState) => void;
  onConflict: () => void;
}) {
  const headingId = useId();
  const [cause, setCause] = useState("");
  const [errorTag, setErrorTag] = useState<ErrorTag | null>(null);
  const [fix, setFix] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const idempotencyKey = useRef(newIdempotencyKey());

  async function submit() {
    const trimmedCause = cause.trim();
    const trimmedFix = fix.trim();
    if (!trimmedCause || !trimmedFix) {
      setError("错因与订正方法都必须填写。");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const result = await api.correctMistake(item.id, {
        cause: trimmedCause,
        fix: trimmedFix,
        error_tag: errorTag,
        version: item.version ?? 1,
        idempotency_key: idempotencyKey.current,
      });
      onSaved(result.mistake);
    } catch (causeError) {
      if (causeError instanceof ApiError && causeError.status === 409) {
        idempotencyKey.current = newIdempotencyKey();
        setError(`${causeError.message} 已刷新列表，请确认最新状态后重试。`);
        onConflict();
      } else if (causeError instanceof ApiError && causeError.status === 404) {
        setError("订正接口尚未就绪（404），请稍后重试。");
      } else {
        setError(causeError instanceof Error ? causeError.message : "提交失败，请稍后重试。");
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <section aria-labelledby={headingId} className="rounded-row border border-line p-3 sm:p-4">
      <h4 id={headingId} className="text-sm font-medium text-text">标记已订正</h4>
      <p className="mt-1 break-words text-[13px] leading-5 text-warning">
        订正不等于已复做对：这里只记录错因与修正方法，次日满 24 小时独立重做通过后才会升级。
      </p>
      <div className="mt-3">
        <p className="mb-1.5 text-[13px] text-muted">错因标签（可选，不选将按描述自动归类）</p>
        <div role="radiogroup" aria-label="错因标签" className="flex flex-wrap gap-2">
          {ERROR_TAG_OPTIONS.map((opt) => {
            const active = errorTag === opt.value;
            return (
              <button
                key={opt.value}
                type="button"
                role="radio"
                aria-checked={active}
                disabled={busy}
                onClick={() => setErrorTag((old) => (old === opt.value ? null : opt.value))}
                style={active ? { backgroundColor: "color-mix(in srgb, var(--accent) 8%, transparent)" } : undefined}
                className={`min-h-11 rounded-control border px-3 text-[13px] transition-colors ${active ? "border-accent font-medium text-accent" : "border-line text-text hover:border-control"}`}
              >
                {opt.label}
              </button>
            );
          })}
        </div>
      </div>
      <div className="mt-3 grid gap-3 sm:grid-cols-2">
        <label className="grid min-w-0 gap-1.5 text-sm">
          <span className="flex flex-wrap items-center justify-between gap-2">
            <span>错因（必填）</span>
            <span className="num text-[13px] text-muted">{cause.length}/2000</span>
          </span>
          <textarea
            rows={3}
            maxLength={2000}
            value={cause}
            disabled={busy}
            placeholder="具体错在哪一步？例如：含参讨论漏掉集合为空的情形。"
            onChange={(event) => setCause(event.target.value)}
          />
        </label>
        <label className="grid min-w-0 gap-1.5 text-sm">
          <span className="flex flex-wrap items-center justify-between gap-2">
            <span>订正方法（必填）</span>
            <span className="num text-[13px] text-muted">{fix.length}/2000</span>
          </span>
          <textarea
            rows={3}
            maxLength={2000}
            value={fix}
            disabled={busy}
            placeholder="下次怎么走？例如：先分 a=0 与 a≠0 两种情况，再逐个检验。"
            onChange={(event) => setFix(event.target.value)}
          />
        </label>
      </div>
      {error && <p role="alert" className="mt-2 break-words text-sm text-negative">{error}</p>}
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <Button busy={busy} disabled={!cause.trim() || !fix.trim()} onClick={() => void submit()}>标记已订正</Button>
        <span className="text-[13px] text-muted">两项都必填，各不超过 2000 字。</span>
      </div>
    </section>
  );
}

function TransitionTimeline({ transitions }: { transitions: MistakeTransition[] }) {
  const rows = transitions.filter((transition) => transition && (transition.from || transition.to || transition.at || transition.created_at));
  if (!rows.length) return null;
  return (
    <section aria-label="状态流转">
      <h4 className="text-sm font-medium text-text">状态流转</h4>
      <ol className="mt-2 space-y-2">
        {rows.map((transition, index) => {
          const at = formatMistakeTime(transition.at ?? transition.created_at);
          return (
            <li key={transition.id ?? `transition-${index}`} className="flex flex-wrap items-center gap-2 rounded-row bg-surface px-3 py-2 text-[13px]">
              {transition.from ? <MistakeStatusBadge status={transition.from} size="sm" /> : <span className="text-muted">初始</span>}
              <ArrowRight size={14} className="text-muted" aria-hidden="true" />
              {transition.to ? <MistakeStatusBadge status={transition.to} size="sm" /> : <span className="text-muted">状态更新</span>}
              {at && <span className="num ml-auto text-muted">{at}</span>}
              {transition.note && <p className="w-full break-words text-muted">{transition.note}</p>}
              {transition.rejection_reason && <p className="w-full break-words text-warning">未通过：{transition.rejection_reason}</p>}
            </li>
          );
        })}
      </ol>
    </section>
  );
}

function AnswerPanel({ mistake, revealed, onToggle }: {
  mistake: MistakeState;
  revealed: boolean;
  onToggle: () => void;
}) {
  const snapshot = mistake.origin_snapshot;
  const answer = snapshot?.answer?.trim();
  const reference = snapshot?.reference_answer?.trim();
  const explanation = snapshot?.explanation?.trim();
  const hasContent = Boolean(answer || reference || explanation);
  return (
    <section aria-label="答案解析" className="rounded-row border border-line p-3 sm:p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h4 className="text-sm font-medium text-text">答案解析</h4>
        {revealed ? (
          <Button variant="ghost" onClick={onToggle}>收起解析</Button>
        ) : (
          <Button variant="secondary" disabled={!hasContent} title={hasContent ? undefined : "暂无答案或解析快照"} onClick={onToggle}>
            查看解析
          </Button>
        )}
      </div>
      {!revealed ? (
        <p className="mt-2 break-words text-[13px] leading-5 text-muted">
          答案默认隐藏，避免影响独立复做；需要时再显式查看。
        </p>
      ) : (
        <div>
          <p role="status" className="mt-2 break-words text-[13px] leading-5 text-warning">
            已查看解析：本轮复做不能算作独立掌握证据。
          </p>
          {answer && <AnswerBlock title="我的答案" content={answer} />}
          {reference && <AnswerBlock title="参考答案" content={reference} />}
          {explanation && <AnswerBlock title="解析" content={explanation} />}
          {!hasContent && <p className="mt-2 text-sm text-muted">暂无答案或解析快照。</p>}
        </div>
      )}
    </section>
  );
}

function AnswerBlock({ title, content }: { title: string; content: string }) {
  return (
    <div className="mt-3 min-w-0">
      <h5 className="text-[13px] font-medium text-muted">{title}</h5>
      <div className="mt-1 min-w-0">
        <MarkdownAnswer content={content} />
      </div>
    </div>
  );
}
