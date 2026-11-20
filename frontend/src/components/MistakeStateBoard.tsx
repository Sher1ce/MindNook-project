import { useCallback, useEffect, useId, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  AlertTriangle, ArrowRight, CheckCircle2, Clock, FileText, Target,
} from "lucide-react";
import { api, ApiError } from "../api/client";
import type {
  ErrorTag, MistakeState, MistakeStatus, MistakeTransition, SourceRef,
} from "../api/types";

const ERROR_TAG_OPTIONS: { value: ErrorTag; label: string }[] = [
  { value: "concept", label: "概念不清" },
  { value: "formula", label: "公式记错" },
  { value: "calculation", label: "计算失误" },
  { value: "reading", label: "审题遗漏" },
  { value: "method", label: "方法卡壳" },
  { value: "other", label: "其他" },
];
const ERROR_TAG_LABELS = Object.fromEntries(ERROR_TAG_OPTIONS.map((o) => [o.value, o.label])) as Record<string, string>;
import { Button } from "./Button";
import { EmptyState } from "./EmptyState";
import { MarkdownAnswer } from "./MarkdownAnswer";
import { MistakeStatusBadge } from "./MistakeStatusBadge";
import { Skeleton } from "./Skeleton";
import { useToast } from "./Toast";
import { courseErrorMessage } from "../utils/courses";
import { newIdempotencyKey } from "../utils/learning";
import {
  attemptRefLabel, formatMistakeTime, mistakePointLabels, mistakeSourceHref, mistakeSourceText,
  mistakeStem, mistakeStatusMeta, mistakeStatusOrder, normalizeMistakeStatus, redoEntry, redoTiming,
} from "../utils/mistakeStates";

/**
 * B2 错题三态面板：列表、三态筛选、详情、订正表单与复做入口。
 * 内嵌在错题本页，不新开路由；答案默认隐藏，必须显式点「查看解析」。
 */
export function MistakeStateBoard({ refreshToken = 0 }: { refreshToken?: number } = {}) {
  const toast = useToast();
  const [items, setItems] = useState<MistakeState[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [unavailable, setUnavailable] = useState(false);
  const [filter, setFilter] = useState<"all" | MistakeStatus>("all");
  const [collapsed, setCollapsed] = useState(true);
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [details, setDetails] = useState<Record<string, MistakeState>>({});
  const [revealed, setRevealed] = useState<Record<string, boolean>>({});
  const [revision, setRevision] = useState(0);
  const loadVersion = useRef(0);

  const load = useCallback(async () => {
    const version = ++loadVersion.current;
    setLoading(true);
    setError("");
    setUnavailable(false);
    try {
      const list = await api.listMistakeStates({ limit: 200 });
      if (version !== loadVersion.current) return;
      setItems(list.items);
      setDetails({});
    } catch (cause) {
      if (version !== loadVersion.current) return;
      if (cause instanceof ApiError && cause.status === 404) {
        setUnavailable(true);
        setItems([]);
      } else {
        setError(courseErrorMessage(cause, "错题状态加载失败，请稍后重试。"));
        setItems(null);
      }
    } finally {
      if (version === loadVersion.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
    return () => { loadVersion.current += 1; };
  }, [load, refreshToken, revision]);

  async function toggleDetail(item: MistakeState) {
    if (expandedId === item.id) {
      setExpandedId(null);
      return;
    }
    setExpandedId(item.id);
    setDetails((old) => (old[item.id] ? old : { ...old, [item.id]: item }));
    try {
      const detail = await api.getMistakeState(item.id);
      setDetails((old) => ({ ...old, [item.id]: detail }));
    } catch (cause) {
      // 列表数据已够渲染详情；详情接口未就绪或失败时静默降级，不打断阅读。
      if (!(cause instanceof ApiError && cause.status === 404)) toast(cause);
    }
  }

  function handleSaved(mistake: MistakeState) {
    setItems((old) => (old ? old.map((item) => (item.id === mistake.id ? mistake : item)) : [mistake]));
    setDetails((old) => ({ ...old, [mistake.id]: mistake }));
    setFilter("all");
    toast("已标记为已订正；次日独立重做通过后才会变为「已复做对」。", "success");
  }

  function handleConflict() {
    setRevision((value) => value + 1);
  }

  function toggleReveal(id: string) {
    setRevealed((old) => ({ ...old, [id]: !old[id] }));
  }

  const all = items ?? [];
  const counts: Record<"all" | MistakeStatus, number> = {
    all: all.length,
    pending: all.filter((item) => normalizeMistakeStatus(item.status) === "pending").length,
    corrected: all.filter((item) => normalizeMistakeStatus(item.status) === "corrected").length,
    redo_passed: all.filter((item) => normalizeMistakeStatus(item.status) === "redo_passed").length,
  };
  const filtered = filter === "all" ? all : all.filter((item) => normalizeMistakeStatus(item.status) === filter);

  return (
    <section aria-labelledby="mistake-states-title" className="b-card mb-6 p-5 sm:p-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 id="mistake-states-title" className="text-lg font-semibold text-text">错题三态</h2>
          <details className="mt-1 text-[13px] leading-5 text-muted">
            <summary className="cursor-pointer list-none">待验证 → 已订正 → 已复做对 <span className="underline underline-offset-2">规则</span></summary>
            <p className="mt-1 break-words">订正不等于已复做对：次日满 24 小时独立重做通过，状态才会升级。</p>
          </details>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="secondary" disabled={loading} onClick={() => setRevision((value) => value + 1)}>刷新</Button>
          <Button
            variant="ghost"
            aria-expanded={!collapsed}
            aria-controls="mistake-states-body"
            onClick={() => setCollapsed((value) => !value)}
          >
            {collapsed ? "展开列表" : "收起列表"}
          </Button>
        </div>
      </div>

      <div id="mistake-states-body" hidden={collapsed}>
        {unavailable ? (
          <div role="status" className="mt-4 rounded-row border border-dashed border-line bg-surface p-4">
            <p className="text-sm text-muted">错题三态接口尚未就绪。后端启用后，这里会显示待验证 / 已订正 / 已复做对。</p>
          </div>
        ) : error ? (
          <div role="alert" className="mt-4 flex flex-wrap items-center gap-3 rounded-row border border-line bg-surface p-4">
            <p className="min-w-0 break-words text-sm text-negative">错题状态加载失败，{error}</p>
            <Button variant="secondary" onClick={() => setRevision((value) => value + 1)}>重试</Button>
          </div>
        ) : loading || !items ? (
          <div className="mt-4"><Skeleton rows={2} rowClassName="h-24" label="正在加载错题三态" /></div>
        ) : !all.length ? (
          <div className="mt-4">
            <EmptyState
              title="还没有错题记录"
              description="录入错题后会先进入待验证，写下错因与订正后变为已订正，次日独立重做通过才是已复做对。"
            />
          </div>
        ) : (
          <>
            <div role="group" aria-label="按错题状态筛选" className="mt-4 flex flex-wrap gap-2">
              <FilterButton active={filter === "all"} count={counts.all} label="全部" onClick={() => setFilter("all")} />
              {mistakeStatusOrder.map((status) => (
                <FilterButton
                  key={status}
                  active={filter === status}
                  count={counts[status]}
                  label={mistakeStatusMeta[status].label}
                  ink={mistakeStatusMeta[status].ink}
                  hint={mistakeStatusMeta[status].hint}
                  onClick={() => setFilter(status)}
                />
              ))}
            </div>

            {filtered.length ? (
              <ul className="mt-4 space-y-3">
                {filtered.map((item) => (
                  <MistakeCard
                    key={item.id}
                    item={item}
                    detail={details[item.id]}
                    expanded={expandedId === item.id}
                    revealed={revealed[item.id] === true}
                    onToggle={() => void toggleDetail(item)}
                    onReveal={() => toggleReveal(item.id)}
                    onSaved={handleSaved}
                    onConflict={handleConflict}
                  />
                ))}
              </ul>
            ) : (
              <p role="status" className="mt-4 rounded-row border border-dashed border-line bg-surface p-4 text-sm text-muted">
                当前筛选下没有错题。
              </p>
            )}

            <div className="mt-4 border-t border-line pt-3">
              <p className="text-[13px] text-muted">状态由服务端证据推进，页面只负责展示与提交订正。</p>
            </div>
          </>
        )}
      </div>
    </section>
  );
}

function FilterButton({ active, count, label, ink, hint, onClick }: {
  active: boolean;
  count: number;
  label: string;
  ink?: string;
  hint?: string;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      aria-pressed={active}
      title={hint}
      onClick={onClick}
      className={`filter-pill inline-flex min-h-11 items-center gap-2 rounded-control border border-control px-3.5 text-sm transition-colors ${active ? "bg-active font-medium text-text" : "bg-ground text-muted"}`}
    >
      {ink && <span className="h-2 w-2 shrink-0 rounded-full" style={{ backgroundColor: ink }} aria-hidden="true" />}
      <span>{label}</span>
      <span className="num text-muted">({count})</span>
    </button>
  );
}

function MistakeCard({ item, detail, expanded, revealed, onToggle, onReveal, onSaved, onConflict }: {
  item: MistakeState;
  detail?: MistakeState;
  expanded: boolean;
  revealed: boolean;
  onToggle: () => void;
  onReveal: () => void;
  onSaved: (mistake: MistakeState) => void;
  onConflict: () => void;
}) {
  const navigate = useNavigate();
  const current = detail ?? item;
  const status = normalizeMistakeStatus(current.status);
  const timing = redoTiming(current);
  const entry = redoEntry(current);
  const points = mistakePointLabels(current);
  const cycle = current.cycle ?? 1;
  const lastWrong = formatMistakeTime(current.last_wrong_at ?? current.origin_snapshot?.occurred_at ?? current.created_at);
  const detailId = `mistake-detail-${current.id}`;

  return (
    <li className="min-w-0 rounded-row border border-line bg-ground p-4">
      <div className="flex flex-wrap items-center gap-2">
        <MistakeStatusBadge status={current.status} />
        {current.subject_name && <span className="text-[13px] text-muted">{current.subject_name}</span>}
        {cycle > 1 && <span className="rounded-control bg-surface px-2 py-0.5 text-[13px] text-muted">第 {cycle} 轮</span>}
        {lastWrong && <span className="num ml-auto text-[13px] text-muted">最近错答 {lastWrong}</span>}
      </div>

      <p className="mt-2 break-words text-sm font-medium leading-6 text-text">{mistakeStem(current)}</p>

      <div className="mt-1.5 flex min-w-0 flex-wrap items-center gap-x-3 gap-y-1 text-[13px] text-muted">
        <span className="inline-flex min-w-0 items-center gap-1">
          <FileText size={14} aria-hidden="true" />
          <span className="shrink-0">来源：</span>
          <SourceText source={current.source} />
        </span>
        {points.length > 0 && (
          <span className="inline-flex min-w-0 items-center gap-1">
            <Target size={14} aria-hidden="true" />
            <span className="break-all">{points.join("、")}</span>
          </span>
        )}
        {current.origin_ref?.kind && <span>{attemptRefLabel(current.origin_ref.kind)}</span>}
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-2">
        <Button variant="secondary" aria-expanded={expanded} aria-controls={detailId} onClick={onToggle}>
          {expanded ? "收起详情" : status === "pending" ? "写订正 / 详情" : "查看详情"}
        </Button>
        {status === "pending" && <span className="text-[13px] text-warning">待验证 · 需要错因与订正</span>}
        {status === "corrected" && (
          <>
            <span className="inline-flex items-center gap-1 text-[13px] text-muted">
              <Clock size={14} aria-hidden="true" />
              {timing.atLabel ? `可重做时间 ${timing.atLabel}${timing.due ? " · 已到" : ""}` : "订正后次日可重做"}
            </span>
            {timing.due && <Button variant="secondary" onClick={() => navigate(entry.href)}>{entry.label}</Button>}
          </>
        )}
        {status === "redo_passed" && (
          <span className="inline-flex items-center gap-1 text-[13px] text-positive">
            <CheckCircle2 size={14} aria-hidden="true" />已通过独立复做
          </span>
        )}
        {status !== "pending" && current.error_tag && ERROR_TAG_LABELS[current.error_tag] && (
          <span className="rounded-row border border-line px-2 py-0.5 text-[13px] text-muted">
            {ERROR_TAG_LABELS[current.error_tag]}
          </span>
        )}
      </div>

      {expanded && (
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
                <Button variant={timing.due ? "primary" : "secondary"} disabled={!timing.due} onClick={() => navigate(entry.href)}>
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
      )}
    </li>
  );
}

function SourceText({ source }: { source?: SourceRef | null }) {
  const text = mistakeSourceText(source);
  const href = mistakeSourceHref(source);
  if (!href) {
    return <span className={`min-w-0 break-words ${source ? "" : "text-warning"}`}>{text}</span>;
  }
  const external = /^https?:\/\//i.test(href) || href.startsWith("/api/");
  const className = "min-w-0 break-words text-accent underline decoration-accent underline-offset-2";
  return external
    ? <a className={className} href={href} target="_blank" rel="noreferrer">{text}</a>
    : <Link className={className} to={href}>{text}</Link>;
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
