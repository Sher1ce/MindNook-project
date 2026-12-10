import { useEffect, useId, useState } from "react";
import { Link } from "react-router-dom";
import { BookOpen, Check as CheckIcon } from "lucide-react";
import { api } from "../../api/client";
import type { QuickReviewItem as Item, QuickReviewQuestion as Check } from "../../api/client";
import type { ReviewAttempt } from "../../api/types";
import { Button } from "../Button";
import { MarkdownAnswer } from "../MarkdownAnswer";

function createAttemptKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `qr-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}

export function QuickReviewCard() {
  const heading = useId();
  const [items, setItems] = useState<Item[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [startingId, setStartingId] = useState<string | null>(null);
  const [check, setCheck] = useState<Check | null>(null);
  const [answer, setAnswer] = useState("");
  const [result, setResult] = useState<ReviewAttempt | null>(null);
  const [attemptKey, setAttemptKey] = useState("");

  async function load() {
    setLoading(true);
    setError("");
    try { setItems(await api.quickReview()); }
    catch { setError("复习列表加载失败，请重试。"); }
    finally { setLoading(false); }
  }
  useEffect(() => { void load(); }, []);

  async function start(item: Item) {
    setBusy(true);
    setStartingId(item.id);
    setError("");
    try {
      setCheck(await api.startQuickReview(item.id));
      setAnswer("");
      setResult(null);
      setAttemptKey(createAttemptKey());
    } catch { setError("暂时无法开测，复习项可能已更新或正在考试中。请刷新后重试。"); }
    finally {
      setBusy(false);
      setStartingId(null);
    }
  }

  async function submit() {
    if (!check || !answer.trim() || busy || result !== null) return;
    setBusy(true);
    setError("");
    try {
      const grade = await api.submitQuickReview(check.review_id, answer.trim(), attemptKey);
      setResult(grade);
    } catch { setError("提交失败，请重试。重复提交不会重复记账。"); }
    finally { setBusy(false); }
  }

  function backToList() {
    setCheck(null);
    setAnswer("");
    setResult(null);
    setError("");
    void load();
  }

  const compactOptions = Boolean(
    check && check.options.length >= 2 && check.options.every((o) => o.text.trim().length <= 14),
  );

  return (
    <section
      aria-labelledby={heading}
      className={`mx-3 mt-2 shrink-0 overflow-y-auto overscroll-contain rounded-panel border border-line bg-ground px-3.5 py-2.5 sm:mx-6 sm:px-4 sm:py-3 ${
        check ? "max-h-[58dvh] sm:max-h-[50dvh]" : "max-h-[38dvh] sm:max-h-[34dvh]"
      }`}
    >
      <div className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5">
        <h2 id={heading} className="text-sm font-semibold text-text">今日 3 分钟复习</h2>
        <span className="text-[13px] text-muted">每题约 1 分钟 · 独立作答后更新证据</span>
      </div>

      {loading && !check && (
        <p role="status" className="mt-2 animate-pulse text-sm text-muted">正在整理到期复习与薄弱点…</p>
      )}
      {!loading && !error && !items.length && !check && (
        <p className="mt-2 text-sm text-muted">今天暂无到期题目或薄弱知识点，继续学习后再来看看。</p>
      )}

      {!check && !loading && items.length > 0 && (
        <ul className="mt-2 divide-y divide-rule">
          {items.map((item) => (
            <li key={item.id} className="flex min-w-0 flex-wrap items-center justify-between gap-x-3 gap-y-1.5 py-1.5 first:pt-0 last:pb-0 text-sm">
              <div className="min-w-0 flex-1">
                <p className="truncate font-medium text-text" title={item.title}>{item.title}</p>
                <p className="truncate text-[13px] text-muted">
                  <span>{item.reason}</span>
                  {item.knowledge_point_name && item.knowledge_point_name !== item.title && (
                    <span> · {item.knowledge_point_name}</span>
                  )}
                  {(item.independent_count ?? 0) > 0 && (
                    <span className="tabular-nums"> · 已独立做对 {item.independent_count} 次</span>
                  )}
                </p>
              </div>
              {item.available ? (
                <Button
                  variant="secondary"
                  className="mn-press !h-8 shrink-0 !px-3 text-[13px]"
                  busy={startingId === item.id}
                  disabled={busy}
                  onClick={() => void start(item)}
                >
                  1 分钟快测
                </Button>
              ) : (
                <Link to="/memories" className="mn-press shrink-0 text-[13px] font-medium text-accent underline underline-offset-2">
                  暂无题目，查看薄弱点
                </Link>
              )}
            </li>
          ))}
        </ul>
      )}

      {check && (
        <form onSubmit={(e) => { e.preventDefault(); void submit(); }} className="mn-reveal mt-2.5 min-w-0 space-y-2.5">
          {(check.knowledge_point_name || (check.independent_count ?? 0) > 0) && (
            <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
              {check.knowledge_point_name && (
                <span className="rounded-control border border-line bg-surface px-2 py-0.5 text-text">
                  {check.knowledge_point_name}
                </span>
              )}
              {(check.independent_count ?? 0) > 0 && (
                <span className="tabular-nums">已独立做对 {check.independent_count} 次</span>
              )}
            </div>
          )}
          <div className="min-w-0 text-sm text-text [&_p]:my-1">
            <MarkdownAnswer content={check.stem} />
          </div>
          {check.options.length > 0 ? (
            <div role="radiogroup" aria-label="快测选项" className={compactOptions ? "grid grid-cols-2 gap-1.5 sm:grid-cols-4" : "space-y-1.5"}>
              {check.options.map((o) => {
                const selected = answer.trim().toUpperCase() === o.key.trim().toUpperCase();
                return (
                  <button
                    key={o.key}
                    type="button"
                    role="radio"
                    aria-checked={selected}
                    disabled={busy || result !== null}
                    onClick={() => setAnswer(o.key)}
                    className={`mn-press flex min-w-0 items-start gap-2 break-words rounded-control border px-2.5 py-1.5 text-left text-[13px] transition-colors disabled:cursor-not-allowed disabled:opacity-60 ${
                      selected
                        ? "border-accent bg-active font-medium text-text"
                        : "border-line bg-canvas text-text hover:border-control hover:bg-surface"
                    }`}
                  >
                    <span
                      className={`mt-0.5 flex h-3.5 w-3.5 shrink-0 items-center justify-center rounded-full border transition-colors ${
                        selected ? "border-accent bg-accent text-accent-ink" : "border-control bg-transparent"
                      }`}
                      aria-hidden="true"
                    >
                      {selected && <CheckIcon size={9} strokeWidth={2.75} className="mn-check-pop" />}
                    </span>
                    <span className="min-w-0 flex-1 break-words">{o.key}. {o.text}</span>
                  </button>
                );
              })}
            </div>
          ) : (
            <>
              <label htmlFor={`${heading}-answer`} className="block text-[13px] text-muted">你的答案</label>
              <textarea
                id={`${heading}-answer`}
                rows={2}
                maxLength={2000}
                disabled={busy || result !== null}
                value={answer}
                onChange={(e) => setAnswer(e.target.value)}
                placeholder="请输入你的答案…"
                className="w-full min-w-0 rounded-control border border-control bg-ground px-3 py-2 text-base text-text focus:border-accent"
              />
            </>
          )}
          <div className="flex flex-wrap items-center gap-2">
            <Button type="submit" busy={busy} disabled={!answer.trim() || result !== null}>提交快测</Button>
            <Button variant="ghost" disabled={busy} onClick={backToList}>返回复习列表</Button>
          </div>
          {result !== null && (
            <div role="status" className="mn-reveal space-y-1.5 rounded-row border border-line bg-surface/65 px-3 py-2 text-sm">
              <p className={`font-medium ${result.correct ? "text-positive" : "text-warning"}`}>
                {result.correct ? "回答正确" : "还需巩固"}
                <span className="ml-1.5 font-normal text-muted tabular-nums">
                  {result.status === "mastered"
                    ? "已达标巩固"
                    : `约 ${Math.max(1, Math.round(result.interval_days))} 天后复测`}
                  {(result.independent_count ?? 0) > 0 ? ` · 累计独立做对 ${result.independent_count} 次` : ""}
                </span>
              </p>
              {(result.source_document_id || check.source_document_id) && (
                <Link
                  to={`/library?document=${encodeURIComponent(result.source_document_id || check.source_document_id || "")}`}
                  className="mn-press inline-flex items-center gap-1.5 text-xs font-medium text-accent hover:underline"
                >
                  <BookOpen size={12} aria-hidden="true" />
                  <span>
                    查看对应资料原文
                    {(result.source_locator || check.source_locator) ? `（${result.source_locator || check.source_locator}）` : ""}
                  </span>
                </Link>
              )}
            </div>
          )}
        </form>
      )}

      {error && (
        <div role="alert" className="mt-2 flex flex-wrap items-center gap-2 text-sm text-negative">
          <span>{error}</span>
          {check ? (
            <button type="button" className="font-medium underline" disabled={busy} onClick={() => void submit()}>
              重试提交
            </button>
          ) : (
            <button type="button" className="font-medium underline" disabled={loading || busy} onClick={() => void load()}>
              刷新列表
            </button>
          )}
        </div>
      )}
    </section>
  );
}
