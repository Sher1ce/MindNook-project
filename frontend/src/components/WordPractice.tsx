import { useToast } from "./Toast";
import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import type { TodayWord, WordExample } from "../api/types";
import { Button } from "./Button";
import { EmptyState } from "./EmptyState";
import { ProgressBar } from "./ProgressBar";
import { Skeleton } from "./Skeleton";
import { WordExamples } from "./WordExamples";
import { WordLevels } from "./WordLevels";
import { WordPhonetics } from "./WordPhonetics";
import { Star } from "lucide-react";
import { addTodayXp } from "../utils/streak";
import { useCartoonTheme } from "../hooks/useCartoonTheme";
import { useThemeCopy } from "../hooks/useTheme";
import { StarBurst, StarParticles, TrophyIllustration } from "./illustrations";

type Review = "known" | "fuzzy" | "forgot";
const EMPTY_EXAMPLES: WordExample[] = [];
function examplesOf(item?: TodayWord): WordExample[] {
  if (!item) return EMPTY_EXAMPLES;
  if (item.word.examples?.length) return item.word.examples;
  if (item.user_word?.examples?.length) return item.user_word.examples;
  return EMPTY_EXAMPLES;
}
function shuffled<T>(items: T[]): T[] {
  const result = [...items];
  for (let i = result.length - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [result[i], result[j]] = [result[j], result[i]]; }
  return result;
}
const meaning = (item: TodayWord) => item.word.translation.join("；").trim();

export function WordPractice({ onChanged, onExamples, word, onCompleted }: { onChanged: () => void; onExamples?: (word: string, examples: WordExample[]) => void; word?: string; onCompleted?: () => void }) {
  const toast = useToast();
  const cartoon = useCartoonTheme();
  const copy = useThemeCopy();
  const [queue, setQueue] = useState<TodayWord[]>([]);
  const [index, setIndex] = useState(0);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [mode, setMode] = useState<"flash" | "quiz">("flash");
  const [flipped, setFlipped] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [answer, setAnswer] = useState<string | null>(null);
  const [options, setOptions] = useState<string[]>([]);
  const [optionsBusy, setOptionsBusy] = useState(false);
  const [optionsError, setOptionsError] = useState("");
  const [optionsRetry, setOptionsRetry] = useState(0);
  const [completed, setCompleted] = useState({ new: 0, review: 0 });
  const [celebrate, setCelebrate] = useState(false);
  const lock = useRef(false);
  const alive = useRef(true);
  const timer = useRef<ReturnType<typeof setTimeout>>();
  const current = queue[index];
  const correct = current ? meaning(current) : "";
  const examples = examplesOf(current);
  const earnedXp = (completed.new + completed.review) * 10;
  const completionAction = onCompleted ? <Button onClick={onCompleted}>任务已更新，继续</Button> : <Button onClick={() => void load()}>再来一轮</Button>;

  const applyExamples = useCallback((wordKey: string, next: WordExample[]) => {
    setQueue((old) => old.map((item) => item.word.word === wordKey ? { ...item, word: { ...item.word, examples: next } } : item));
    onExamples?.(wordKey, next);
  }, [onExamples]);

  const load = useCallback(async () => {
    setLoading(true); setLoadError("");
    try {
      let data: TodayWord[];
      if (word) {
        const book = await api.listWordbook({ due: true, word });
        data = book.filter((item) => item.word === word).map((item) => ({
          word: { word: item.word, phonetic: item.phonetic ?? "", phonetic_uk: item.phonetic_uk, phonetic_us: item.phonetic_us,
            examples: item.examples, translation: item.translation,
            pos: "", definition: [], levels: [], in_wordbook: true },
          user_word: item, mode: "review",
        }));
      } else {
        data = await api.wordbookToday(10, 20);
      }
      if (!alive.current) return;
      setQueue(data); setIndex(0); setCompleted({ new: 0, review: 0 });
      setFlipped(false); setAnswer(null); setError("");
    } catch (error) { if (alive.current) { toast(error); setLoadError(error instanceof Error ? error.message : "今日任务加载失败"); } }
    finally { if (alive.current) setLoading(false); }
  }, [toast, word]);
  useEffect(() => { alive.current = true; void load(); return () => { alive.current = false; clearTimeout(timer.current); }; }, [load]);

  useEffect(() => {
    if (mode !== "quiz" || !current || !correct) return;
    let active = true;
    setOptions([]); setOptionsBusy(true); setOptionsError("");
    async function prepare() {
      const candidates = new Set(queue.filter((item) => item.word.word !== current.word.word).map(meaning).filter((text) => text && text !== correct));
      let fallbackFailed = false;
      if (candidates.size < 3) {
        // Search has no random endpoint; sample random prefixes from the local dictionary.
        const prefixes = shuffled("abcdefghijklmnopqrstuvwxyz".split(""));
        for (const prefix of prefixes.slice(0, 6)) {
          try {
            const data = await api.searchWords(prefix, 50);
            if (!active) return;
            data.local.forEach((entry) => { const text = entry.translation.join("；").trim(); if (entry.word !== current.word.word && text && text !== correct) candidates.add(text); });
          } catch { fallbackFailed = true; }
          if (!active || candidates.size >= 3) break;
        }
      }
      if (!active) return;
      if (candidates.size >= 3) setOptions(shuffled([correct, ...shuffled([...candidates]).slice(0, 3)]));
      else setOptionsError(fallbackFailed ? "干扰选项加载失败，请重试或切换闪卡。" : "词库中可用释义不足四项，请切换闪卡或重试。");
      setOptionsBusy(false);
    }
    void prepare();
    return () => { active = false; };
  }, [current, correct, queue, mode, optionsRetry]);

  async function submit(result: Review, selected?: string) {
    if (!current || lock.current) return;
    lock.current = true; setBusy(true); setError("");
    const started = Date.now();
    if (selected !== undefined) setAnswer(selected);
    try {
      await api.reviewWord(current.word.word, result);
      if (!alive.current) return;
      onChanged();
      addTodayXp(10);
      const advance = () => {
        if (!alive.current) return;
        setCompleted((old) => ({ ...old, [current.mode]: old[current.mode] + 1 }));
        setIndex((old) => old + 1); setFlipped(false); setAnswer(null); setError("");
        setBusy(false); lock.current = false;
        setCelebrate(true);
        if (timer.current) clearTimeout(timer.current);
        timer.current = setTimeout(() => { if (alive.current) setCelebrate(false); }, 900);
        onCompleted?.();
      };
      if (selected !== undefined) timer.current = setTimeout(advance, Math.max(0, 1200 - (Date.now() - started)));
      else advance();
    } catch (error) {
      if (alive.current) { toast(error); setError(error instanceof Error ? error.message : "提交失败，请重试"); setBusy(false); }
      lock.current = false;
    }
  }
  return <section aria-label="今日单词任务">
    <div className="mb-4 flex flex-wrap items-center justify-between gap-3"><div role="tablist" aria-label="练习模式" className="flex gap-2 border-b border-line">{([["flash", "闪卡"], ["quiz", "选择题"]] as const).map(([value, label]) => <button key={value} role="tab" aria-selected={mode === value} disabled={busy || answer !== null} onClick={() => { setMode(value); setFlipped(false); setError(""); }} className={`transition-[transform,background-color,border-color,color,opacity] duration-150 ease-out active:scale-[0.98] disabled:active:scale-100 border-b-2 px-4 py-2 text-sm disabled:opacity-50 ${mode === value ? "border-accent text-text" : "border-transparent text-muted"}`}>{label}</button>)}</div>
      {!loading && !loadError && queue.length > 0 && <p className="num text-sm text-muted" aria-live="polite">第 {Math.min(index + 1, queue.length)} / {queue.length} 张</p>}</div>
    {loading ? <Skeleton rowClassName="h-24" /> : loadError ? <EmptyState title="今日任务加载失败" description={loadError} action={<Button onClick={() => void load()}>重试</Button>} /> : !current ? (
      cartoon && queue.length > 0 ? <div className="b-card relative mx-auto max-w-2xl overflow-hidden px-6 py-10 text-center">
        <StarParticles />
        <StarBurst size={26} className="cartoon-twinkle absolute left-5 top-5" />
        <StarBurst size={18} className="cartoon-twinkle absolute right-7 top-9" color="var(--illus-blue, #1cb0f6)" />
        <StarBurst size={20} className="cartoon-twinkle absolute bottom-9 left-9" color="var(--illus-green, #58cc02)" />
        <div className="flex justify-center"><TrophyIllustration size={128} className="cartoon-float" /></div>
        <h2 className="mt-4 text-2xl font-semibold text-text">今日完成！</h2>
        <p className="num mt-2 text-sm text-muted">新词 {completed.new} · 复习 {completed.review}</p>
        <span className="cartoon-medal cartoon-pop mt-5 inline-flex items-center gap-2 rounded-full px-4 py-2 text-lg font-bold leading-none">
          <StarBurst size={18} color="var(--xp-ink, #3d2b00)" outlined={false} />
          +{earnedXp} XP
        </span>
        <p className="mt-4 text-[13px] text-muted">{copy.done}</p>
        <div className="mt-6">{completionAction}</div>
      </div> : <EmptyState
        title={word ? "此单词已完成或已移出生词本" : `今日完成！新词 ${completed.new} · 复习 ${completed.review}`}
        description={queue.length ? copy.done : "当前没有可学习的单词，可以先搜索并加入生词本。"}
        action={completionAction}
      />
    ) : <div className="mx-auto max-w-2xl space-y-6">
      {mode === "flash" ? <>
        <div className="flip-card relative">
          {cartoon && (
            <>
              <StarBurst size={26} className="cartoon-twinkle pointer-events-none absolute -left-2 -top-3 z-10" />
              <StarBurst size={16} className="cartoon-twinkle pointer-events-none absolute -right-1 top-16 z-10" color="var(--illus-blue, #1cb0f6)" />
              <StarBurst size={20} className="cartoon-twinkle pointer-events-none absolute -bottom-3 right-10 z-10" color="var(--illus-green, #58cc02)" />
            </>
          )}
          <div className={`flip-inner ${flipped ? "flipped" : ""}`}>
            <div className="flip-face space-y-5 rounded-panel border-2 border-line bg-surface px-6 py-10 text-center">
              <div className="flex justify-center"><span className="rounded-control bg-ground px-3 py-1 text-[13px] text-muted">{current.mode === "new" ? "新词" : "复习"}</span></div>
              <h2 className="break-words text-4xl font-semibold text-text">{current.word.word}</h2>
              <WordPhonetics word={current.word.word} phonetic={current.word.phonetic || current.user_word?.phonetic || ""} phoneticUk={current.word.phonetic_uk || current.user_word?.phonetic_uk} phoneticUs={current.word.phonetic_us || current.user_word?.phonetic_us} align="center" />
              <WordLevels levels={current.word.levels} />
              <p className="text-[13px] text-muted">回想释义，再翻面查看</p>
            </div>
            <div className="flip-face flip-back space-y-5 rounded-panel border-2 border-line bg-surface px-6 py-10">
              <div className="space-y-2 whitespace-pre-wrap text-center text-text">{current.word.translation.length ? current.word.translation.map((text, i) => <p key={i} className="text-[15px] leading-7">{text}</p>) : <p className="text-sm">暂无中文释义，可在搜索区查询详情。</p>}</div>
              <div className="border-t border-line pt-5 text-left"><WordExamples word={current.word.word} examples={examples} onGenerated={(next) => applyExamples(current.word.word, next)} /></div>
            </div>
          </div>
        </div>
        <div className="text-center"><Button variant="secondary" disabled={busy} onClick={() => setFlipped((old) => !old)}>{flipped ? "查看正面" : "翻面看释义"}</Button></div>
        <div className="grid grid-cols-3 gap-3">
          <button type="button" disabled={busy || !flipped} onClick={() => void submit("known")} className="min-h-12 rounded-row border-2 border-positive px-3 py-3 text-[15px] font-semibold text-positive transition-[background-color] duration-150 disabled:cursor-not-allowed disabled:opacity-40">认识</button>
          <button type="button" disabled={busy || !flipped} onClick={() => void submit("fuzzy")} className="min-h-12 rounded-row border-2 border-warning px-3 py-3 text-[15px] font-semibold text-warning transition-[background-color] duration-150 disabled:cursor-not-allowed disabled:opacity-40">模糊</button>
          <button type="button" disabled={busy || !flipped} onClick={() => void submit("forgot")} className="min-h-12 rounded-row border-2 border-negative px-3 py-3 text-[15px] font-semibold text-negative transition-[background-color] duration-150 disabled:cursor-not-allowed disabled:opacity-40">忘了</button>
        </div>
      </> : <>
        {!correct ? <p className="text-center text-sm text-warning">此词暂无中文释义，请切换闪卡学习。</p> : optionsBusy ? <Skeleton rows={4} rowClassName="h-14" /> : optionsError ? <div className="space-y-3 text-center"><p role="status" className="text-sm text-warning">{optionsError}</p><Button variant="secondary" onClick={() => setOptionsRetry((old) => old + 1)}>重试选项</Button></div> : <div className="grid gap-3">{options.map((option, i) => <button key={option} disabled={busy || answer !== null} onClick={() => void submit(option === correct ? "known" : "forgot", option)} className={`transition-[transform,background-color,border-color,color,opacity] duration-150 ease-out active:scale-[0.98] disabled:active:scale-100 rounded-row border border-line px-4 py-3 text-left text-sm disabled:cursor-default ${answer !== null && option === correct ? "border-positive badge-positive" : answer === option ? "border-negative badge-negative" : "bg-ground hover:border-control"}`}><span className="mr-3 font-semibold">{"ABCD"[i]}.</span>{option}</button>)}</div>}
        {answer !== null && <div className="space-y-3 border-t border-line pt-4"><p role="status" className={`whitespace-pre-wrap text-sm ${answer === correct ? "text-positive" : "text-negative"}`}>{answer === correct ? "回答正确！" : "回答错误。"}正确释义：{correct}</p><WordExamples word={current.word.word} examples={examples} onGenerated={(next) => applyExamples(current.word.word, next)} /></div>}
      </>}
      <div>
        <div className="mb-2 flex items-baseline justify-between text-[13px] text-muted"><span>第 {Math.min(index + 1, queue.length)} / {queue.length} 张</span><span className="num">已完成 {index}</span></div>
        <ProgressBar value={(index / Math.max(1, queue.length)) * 100} label="闪卡进度" />
      </div>
      {busy && <p role="status" className="text-center text-sm text-muted">{answer !== null ? "正在保存并准备下一题…" : "正在保存…"}</p>}
      {error && <div role="alert" className="space-y-3 text-center"><p className="text-sm text-negative">{error}，本题尚未完成。</p>{answer !== null && <Button variant="secondary" onClick={() => void submit(answer === correct ? "known" : "forgot", answer)}>重试提交</Button>}</div>}
    </div>}
    {celebrate && <div className="pointer-events-none fixed inset-0 z-30 flex items-center justify-center" aria-hidden="true"><div className="flex gap-3">{[0, 1, 2, 3, 4].map((i) => <Star key={i} size={40} className="animate-star-pop" style={{ color: "var(--star)", animationDelay: `${i * 80}ms` }} fill="currentColor" />)}</div></div>}
  </section>;
}
