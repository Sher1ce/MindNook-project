import { useEffect, useId, useState } from "react";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { Check as CheckIcon, ChevronRight } from "lucide-react";
import { ApiError, api } from "../../../api/client";
import type { QuickReviewItem as Item, QuickReviewQuestion as Check } from "../../../api/client";
import type { ReviewAttempt } from "../../../api/types";
import { Skeleton } from "../../Skeleton";
import { LoopAnswerPanel } from "./LoopAnswerPanel";
import { LoopFeedbackPanel } from "./LoopFeedbackPanel";
import { LoopFocusDrawer } from "./LoopFocusDrawer";
import { LoopFocusList } from "./LoopFocusList";

function createAttemptKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `qr-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}

function useIsMobileViewport(): boolean {
  const [mobile, setMobile] = useState(() => (typeof window !== "undefined" && window.matchMedia("(max-width: 767px)").matches));
  useEffect(() => {
    const query = window.matchMedia("(max-width: 767px)");
    const sync = () => setMobile(query.matches);
    sync();
    query.addEventListener("change", sync);
    return () => query.removeEventListener("change", sync);
  }, []);
  return mobile;
}

export function LoopCard() {
  const heading = useId();
  const detailsId = useId();
  const reduceMotion = useReducedMotion();
  const isMobile = useIsMobileViewport();
  const [items, setItems] = useState<Item[]>([]);
  const [loading, setLoading] = useState(true);
  const [expanded, setExpanded] = useState(false);
  const [error, setError] = useState("");
  const [conflictNotice, setConflictNotice] = useState(false);
  const [busy, setBusy] = useState(false);
  const [startingId, setStartingId] = useState<string | null>(null);
  const [check, setCheck] = useState<Check | null>(null);
  const [answer, setAnswer] = useState("");
  const [selfReportedGuess, setSelfReportedGuess] = useState(false);
  const [result, setResult] = useState<ReviewAttempt | null>(null);
  const [attemptKey, setAttemptKey] = useState("");

  async function load() {
    setLoading(true);
    setError("");
    setConflictNotice(false);
    try {
      setItems(await api.quickReview());
    } catch {
      setError("复习列表加载失败，请重试。");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
  }, []);

  async function start(item: Item) {
    setBusy(true);
    setStartingId(item.id);
    setError("");
    setConflictNotice(false);
    try {
      setCheck(await api.startQuickReview(item.id));
      setAnswer("");
      setSelfReportedGuess(false);
      setResult(null);
      setAttemptKey(createAttemptKey());
    } catch {
      setError("暂时无法开测，复习项可能已更新或正在考试中。请刷新后重试。");
    } finally {
      setBusy(false);
      setStartingId(null);
    }
  }

  async function submit() {
    if (!check || !answer.trim() || busy || result !== null) return;
    setBusy(true);
    setError("");
    setConflictNotice(false);
    try {
      const grade = await api.submitQuickReview(check.review_id, answer.trim(), attemptKey, {
        reviewToken: check.review_token,
        selfReportedGuess,
      });
      setResult(grade);
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        setConflictNotice(true);
        setError(err.detail || "这道题在本轮次已有作答记录，请刷新复习列表获取新状态。");
      } else {
        setError("提交失败，请重试。重复提交不会重复记账。");
      }
    } finally {
      setBusy(false);
    }
  }

  function backToList() {
    setCheck(null);
    setAnswer("");
    setSelfReportedGuess(false);
    setResult(null);
    setError("");
    setConflictNotice(false);
    void load();
  }

  const activeStageBody = check ? (
    <>
      {result === null ? (
        <LoopAnswerPanel
          headingId={heading}
          check={check}
          answer={answer}
          onAnswerChange={setAnswer}
          selfReportedGuess={selfReportedGuess}
          onGuessChange={setSelfReportedGuess}
          busy={busy}
          onSubmit={() => void submit()}
          onBack={backToList}
        />
      ) : (
        <LoopFeedbackPanel
          check={check}
          result={result}
          selfReportedGuess={selfReportedGuess}
          onBack={backToList}
        />
      )}
      {error && (
        <div role="alert" className="mt-2 flex flex-wrap items-center gap-2 text-sm text-negative">
          <span>{error}</span>
          {conflictNotice ? (
            <button type="button" className="font-medium underline" disabled={busy} onClick={backToList}>
              刷新列表
            </button>
          ) : (
            <button type="button" className="font-medium underline" disabled={busy} onClick={() => void submit()}>
              重试提交
            </button>
          )}
        </div>
      )}
    </>
  ) : null;

  const hero = items[0];
  const showSummary = !check || isMobile;
  const canExpand = Boolean(hero || !error);
  const showDetails = expanded && canExpand && !check && !loading;
  const questionCount = items.filter((item) => item.available).length;

  return (
    <section aria-label="今日复习" className="shrink-0 border-b border-rule/80 bg-canvas px-3 py-1.5 sm:px-6">
      <div className="mx-auto w-full min-w-0 max-w-[70ch]">
      {showSummary && (loading ? (
        <Skeleton rows={1} className="!space-y-0" rowClassName="h-7 w-36 !rounded-control" label="正在加载今日复习" />
      ) : (
        <div className="flex h-7 min-w-0 items-center justify-between gap-2 text-[12px]">
          <button
            type="button"
            disabled={!canExpand}
            aria-expanded={showDetails}
            aria-controls={detailsId}
            onClick={() => setExpanded((value) => !value)}
            className={`editorial-press inline-flex h-7 min-w-0 items-center gap-1.5 rounded-control px-2 text-muted enabled:hover:bg-surface enabled:hover:text-text ${hero ? "bg-surface/75 text-text" : ""}`}
          >
            <span className="truncate">
              今日复习 · {questionCount ? `${questionCount} 题` : hero ? `${items.length} 项待巩固` : error ? "加载失败" : "暂无到期"}
            </span>
            {!hero && !error && <CheckIcon size={12} className="shrink-0 text-positive" aria-hidden="true" />}
            {(hero || showDetails) && (
              <ChevronRight size={12} aria-hidden="true" className={`shrink-0 motion-safe:transition-transform ${showDetails ? "rotate-90" : ""}`} />
            )}
          </button>
          {hero?.available && !expanded && !check && (
            <button type="button" aria-label="1 分钟快测" disabled={busy} onClick={() => void start(hero)}
              aria-busy={startingId === hero.id}
              className="editorial-press inline-flex h-7 min-w-0 items-center gap-1.5 rounded-control px-2 text-accent hover:bg-surface disabled:opacity-60">
              <span className="truncate text-muted">优先复习</span>
              <span className="shrink-0 font-medium">1 分钟快测</span>
            </button>
          )}
        </div>
      ))}

      <div id={detailsId} hidden={!showDetails}>
        {showDetails && (hero ? (
          <div className="mt-1.5 rounded-panel border border-line bg-ground px-3.5 pb-2.5 pt-2">
            <p className="text-[13px] text-muted">每题约 1 分钟 · 独立作答后更新证据</p>
            <LoopFocusList items={items} busy={busy} startingId={startingId} onStart={(item) => void start(item)} />
          </div>
        ) : !error && (
          <p className="px-2 py-1 text-[12px] text-muted">今天暂无到期题目或薄弱知识点，继续学习后再来看看。</p>
        ))}
      </div>

      {!isMobile && (
        <AnimatePresence mode="wait" initial={false}>
          {check && (
            <motion.div
              key={result ? "feedback" : "answering"}
              initial={reduceMotion ? { opacity: 0 } : { opacity: 0, y: 4 }}
              animate={{ opacity: 1, y: 0 }}
              exit={reduceMotion ? { opacity: 0 } : { opacity: 0, y: -4 }}
              transition={{ duration: 0.16, ease: "easeOut" }}
              className="mt-1.5 rounded-panel border border-line bg-ground px-3.5 py-2.5 sm:px-4 sm:py-3"
            >
              <h2 id={heading} className="text-sm font-semibold text-text">今日 3 分钟复习</h2>
              {activeStageBody}
            </motion.div>
          )}
        </AnimatePresence>
      )}

      {!check && error && (
        <div role="alert" className="mt-1.5 flex flex-wrap items-center gap-2 text-xs text-negative">
          <span>{error}</span>
          <button type="button" className="font-medium underline" disabled={loading || busy} onClick={() => void load()}>
            刷新列表
          </button>
        </div>
      )}
      </div>

      <AnimatePresence>
        {isMobile && check && (
          <LoopFocusDrawer open title="今日 3 分钟复习" onClose={backToList}>
            {activeStageBody}
          </LoopFocusDrawer>
        )}
      </AnimatePresence>
    </section>
  );
}
