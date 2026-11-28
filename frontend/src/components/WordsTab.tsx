import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api/client";
import type { UserWord, WordbookStats, WordExample } from "../api/types";
import { Button } from "../components/Button";
import { WordSearch } from "../components/WordSearch";
import { WordbookList } from "../components/WordbookList";
import { WordPlanPanel } from "./words/WordPlanPanel";
import { useToast } from "./Toast";

function notifyWords(count: number) {
  if (!count || !("Notification" in window) || Notification.permission !== "granted") return;
  const now = new Date();
  const today = `${now.getFullYear()}-${now.getMonth() + 1}-${now.getDate()}`;
  if (localStorage.getItem("words_notify") !== "1" || localStorage.getItem("words_notify_date") === today) return;
  new Notification("MindNook 单词本", { body: `今天有 ${count} 个单词到期` });
  localStorage.setItem("words_notify_date", today);
}

export function WordsTab() {
  const toast = useToast();
  const [tab, setTab] = useState<"today" | "book">("today");
  const [words, setWords] = useState<UserWord[]>([]);
  const [stats, setStats] = useState<WordbookStats | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  const sequence = useRef({ value: 0 });
  const [permission, setPermission] = useState<NotificationPermission | "unsupported">(() => "Notification" in window ? Notification.permission : "unsupported");
  const [enabled, setEnabled] = useState(() => { try { return localStorage.getItem("words_notify") === "1"; } catch { return false; } });
  const [requesting, setRequesting] = useState(false);
  const members = useMemo(() => new Set(words.map((word) => word.word)), [words]);
  const changed = useCallback(() => setRevision((old) => old + 1), []);
  const applyExamples = useCallback((word: string, examples: WordExample[]) => {
    setWords((old) => old.map((item) => item.word === word ? { ...item, examples } : item));
  }, []);
  useEffect(() => {
    // 切换今日任务/生词本时停止上一面板的朗读，避免声音残留。
    try { window.speechSynthesis?.cancel(); } catch { /* 浏览器不支持时忽略 */ }
  }, [tab]);
  useEffect(() => {
    const current = sequence.current;
    const token = ++current.value;
    setLoading(true);
    Promise.all([api.listWordbook(), api.wordbookStats()]).then(([book, totals]) => {
      if (token !== current.value) return;
      setWords(book); setStats(totals); setError("");
    }).catch((error: unknown) => { if (token === current.value) setError(error instanceof Error ? error.message : "加载失败"); })
      .finally(() => { if (token === current.value) setLoading(false); });
    return () => { ++current.value; };
  }, [revision]);
  useEffect(() => {
    if (!stats || !enabled) return;
    try { notifyWords(stats.due_today); } catch (error) { toast(error); }
  }, [stats, enabled, toast]);
  async function enable() {
    if (!("Notification" in window)) return;
    setRequesting(true);
    try {
      const result = await Notification.requestPermission(); setPermission(result);
      if (result === "granted") { localStorage.setItem("words_notify", "1"); setEnabled(true); toast("每日提醒已开启", "success"); }
      else toast(result === "denied" ? "通知权限已被拒绝，可在浏览器站点设置中开启。" : "尚未授予通知权限，可再次开启提醒。");
    } catch (error) { toast(error); }
    finally { setRequesting(false); }
  }
  const leftTop = (
    <>
      <WordSearch revision={revision} members={members} onChanged={changed} onExamples={applyExamples} />
      <div role="tablist" aria-label="单词本内容" className="flex gap-4 border-b border-line">
        {([["today", "今日分组"], ["book", "生词本"]] as const).map(([value, label]) => (
          <button
            key={value}
            id={`words-tab-${value}`}
            role="tab"
            aria-selected={tab === value}
            aria-controls={`words-panel-${value}`}
            onClick={() => setTab(value)}
            className={`transition-[transform,background-color,border-color,color,opacity] duration-150 ease-out active:scale-[0.98] disabled:active:scale-100 border-b-2 px-4 py-2.5 text-sm ${
              tab === value ? "border-accent font-medium text-text" : "border-transparent text-muted"
            }`}
          >
            {label}
          </button>
        ))}
      </div>
    </>
  );

  const reminderCard = (
    <section aria-label="每日提醒" className="rounded-panel border border-line bg-ground p-4">
      <div className="flex items-center justify-between gap-3">
        <div className="min-w-0">
          <h2 className="text-sm font-medium text-text">每日提醒</h2>
          <p className="mt-0.5 text-xs text-muted">
            {permission === "unsupported"
              ? "当前浏览器不支持桌面通知"
              : permission === "granted" && enabled
                ? "已开启桌面到期提醒"
                : "有到期单词时发送桌面通知"}
          </p>
        </div>
        <Button
          variant="secondary"
          busy={requesting}
          disabled={permission === "unsupported" || (permission === "granted" && enabled)}
          onClick={() => void enable()}
        >
          {permission === "unsupported" ? "不支持" : permission === "granted" && enabled ? "已开启" : "开启"}
        </Button>
      </div>
    </section>
  );

  return (
    <WordPlanPanel
      leftTop={leftTop}
      activeSubTab={tab}
      bookPanel={
        <div role="tabpanel" id="words-panel-book" aria-labelledby="words-tab-book">
          <WordbookList words={words} stats={stats} loading={loading} error={error} onChanged={changed} onRetry={changed} onExamples={applyExamples} />
        </div>
      }
      reminderCard={reminderCard}
    />
  );
}
