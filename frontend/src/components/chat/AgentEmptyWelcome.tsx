import { useEffect, useState } from "react";
import { ArrowUpRight, Bookmark, Compass, GitCompare, RefreshCw, Sparkles } from "lucide-react";
import { api } from "../../api/client";
import type { QuoteCategoryFilter, TodayQuote } from "../../api/types";
import { useToast } from "../Toast";

const STARTER_PROMPTS = [
  { title: "梳理概念", prompt: "梳理我最近资料里的核心概念框架", Icon: Compass },
  { title: "针对性练习", prompt: "结合我的薄弱点出 2 道针对性练习题", Icon: Sparkles },
  { title: "辨析知识点", prompt: "帮我对比容易混淆的知识点", Icon: GitCompare },
];

export function AgentWelcomeHero() {
  const toast = useToast();
  const [quoteEnabled, setQuoteEnabled] = useState(true);
  const [quoteCategory, setQuoteCategory] = useState<QuoteCategoryFilter | undefined>(undefined);
  const [todayQuote, setTodayQuote] = useState<TodayQuote | null>(null);
  const [quoteLoading, setQuoteLoading] = useState(false);

  useEffect(() => {
    let active = true;
    void api.quotePreferences()
      .then((prefs) => {
        if (!active) return;
        setQuoteEnabled(prefs.quote_enabled !== false);
        if (prefs.quote_categories && prefs.quote_categories !== "all") {
          setQuoteCategory(prefs.quote_categories);
        }
      })
      .catch(() => undefined);
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (!quoteEnabled) {
      setTodayQuote(null);
      return;
    }
    let active = true;
    setQuoteLoading(true);
    void api.todayQuote(quoteCategory)
      .then((data) => { if (active) setTodayQuote(data); })
      .catch(() => { if (active) setTodayQuote(null); })
      .finally(() => { if (active) setQuoteLoading(false); });
    return () => { active = false; };
  }, [quoteEnabled, quoteCategory]);

  async function toggleQuoteFavorite() {
    if (!todayQuote?.quote) return;
    try {
      const res = todayQuote.favorite
        ? await api.unfavoriteQuote(todayQuote.quote.id)
        : await api.favoriteQuote(todayQuote.quote.id);
      setTodayQuote((prev) => (prev ? { ...prev, favorite: res.favorite } : prev));
      toast(res.favorite ? "已收藏这句名言" : "已取消收藏", "success");
    } catch (error) {
      toast(error);
    }
  }

  function switchQuoteCategory() {
    if (quoteLoading || !todayQuote?.quote) return;
    setQuoteCategory(todayQuote.quote.category === "inspiration" ? "reflection" : "inspiration");
  }

  return (
    <div className="editorial-enter mx-auto max-w-2xl">
      <div className="text-center">
        <img src="/icon.svg" alt="" aria-hidden="true" width={36} height={36} className="mx-auto mb-3 rounded-control" />
        <h2 className="font-display text-3xl leading-tight tracking-[-0.02em] text-text sm:text-4xl">今天想学点什么？</h2>
        {quoteEnabled && todayQuote?.quote && (
          <div className="mt-3 inline-flex flex-col items-center">
            <p className="max-w-lg text-sm leading-relaxed text-muted">
              “{todayQuote.quote.text}”
            </p>
            <div className="mt-1.5 flex flex-wrap items-center justify-center gap-1 text-[13px] text-muted">
              <span>— {todayQuote.quote.author}</span>
              <button
                type="button"
                onClick={() => void toggleQuoteFavorite()}
                title={todayQuote.favorite ? "取消收藏名言" : "收藏名言"}
                className={`editorial-press inline-flex h-8 w-8 items-center justify-center rounded-control hover:bg-surface ${
                  todayQuote.favorite ? "text-accent" : "text-muted"
                }`}
              >
                <Bookmark size={11} fill={todayQuote.favorite ? "currentColor" : "none"} />
              </button>
              <button
                type="button"
                onClick={switchQuoteCategory}
                disabled={quoteLoading}
                title="换一句名言"
                className="editorial-press inline-flex h-8 w-8 items-center justify-center rounded-control text-muted hover:bg-surface disabled:opacity-50"
              >
                <RefreshCw size={11} className={quoteLoading ? "animate-spin" : ""} />
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

export function AgentStarterPrompts({ onPick }: { onPick: (prompt: string) => void }) {
  return (
    <div className="mx-auto grid w-full max-w-4xl gap-2 px-3 pb-5 sm:grid-cols-3 sm:gap-3 sm:px-6">
      {STARTER_PROMPTS.map(({ title, prompt, Icon }) => (
        <button
          key={prompt}
          type="button"
          onClick={() => onPick(prompt)}
          className="editorial-card-hover editorial-press flex min-w-0 items-start gap-2.5 rounded-panel bg-surface/70 px-3 py-2.5 text-left hover:bg-surface sm:p-4"
        >
          <Icon size={16} className="mt-0.5 shrink-0 text-accent" aria-hidden="true" />
          <span className="min-w-0 flex-1">
            <span className="block text-[13px] font-medium leading-tight text-text">{title}</span>
            <span className="mt-0.5 block text-[13px] leading-snug text-muted">{prompt}</span>
          </span>
          <ArrowUpRight size={14} className="shrink-0 self-center text-muted" aria-hidden="true" />
        </button>
      ))}
    </div>
  );
}
