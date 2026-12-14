import { useEffect, useState, type CSSProperties } from "react";
import { Link } from "react-router-dom";
import { ArrowUpRight, Bookmark, BookOpen, Compass, GitCompare, RefreshCw, Sparkles } from "lucide-react";
import { api } from "../../api/client";
import type { QuoteCategoryFilter, TodayQuote } from "../../api/types";
import { useToast } from "../Toast";

const STARTER_PROMPTS = [
  { key: "course", title: "梳理概念", prompt: "梳理我最近资料里的核心概念框架", Icon: Compass },
  { key: "review", title: "辨析知识点", prompt: "帮我对比容易混淆的知识点", Icon: GitCompare },
  { key: "practice", title: "用 2 道题测一下薄弱点", prompt: "结合我的薄弱点出 2 道针对性练习题，请等我作答后再给解析。", Icon: Sparkles },
] as const;

export type AgentStarterSuggestions = Partial<Record<"course" | "review", { title: string; href: string }>>;

function timeGreeting() {
  const hour = new Date().getHours();
  if (hour < 5) return "夜深了";
  if (hour < 12) return "早上好";
  if (hour < 14) return "中午好";
  if (hour < 18) return "下午好";
  return "晚上好";
}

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
        <h2 className="font-sans text-2xl font-semibold leading-tight tracking-[-0.015em] text-text sm:text-3xl">{timeGreeting()}，想学点什么？</h2>
        {quoteEnabled && todayQuote?.quote && (
          <div className="mt-2 inline-flex max-w-full items-center gap-0.5 text-[13px] text-muted">
            <p className="min-w-0 line-clamp-2 text-balance" title={`“${todayQuote.quote.text}” — ${todayQuote.quote.author}`}>
              “{todayQuote.quote.text}” — {todayQuote.quote.author}
            </p>
            <button
              type="button"
              onClick={() => void toggleQuoteFavorite()}
              title={todayQuote.favorite ? "取消收藏名言" : "收藏名言"}
              className={`editorial-press inline-flex h-8 w-7 shrink-0 items-center justify-center rounded-control hover:bg-surface ${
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
              className="editorial-press inline-flex h-8 w-7 shrink-0 items-center justify-center rounded-control text-muted hover:bg-surface disabled:opacity-50"
            >
              <RefreshCw size={11} className={quoteLoading ? "animate-spin" : ""} />
            </button>
          </div>
        )}
      </div>
    </div>
  );
}

export function AgentStarterPrompts({ suggestions, onPick }: {
  suggestions?: AgentStarterSuggestions;
  onPick: (prompt: string) => void;
}) {
  return (
    <ul aria-label="快捷建议" className="mx-auto mb-4 grid w-fit max-w-full gap-0.5">
      {STARTER_PROMPTS.map(({ key, title, prompt, Icon }, index) => {
        const suggestion = key === "practice" ? undefined : suggestions?.[key];
        const EntryIcon = key === "course" && suggestion ? BookOpen : Icon;
        const label = suggestion?.title ?? title;
        const className = "group flex min-h-9 w-full min-w-0 items-center gap-2 rounded-row px-2 text-left text-[13px] text-muted hover:text-text";
        const content = <>
          <EntryIcon size={14} className="shrink-0 text-accent" aria-hidden="true" />
          <span className="min-w-0 flex-1 truncate group-hover:underline">{label}</span>
          <ArrowUpRight size={12} className="shrink-0" aria-hidden="true" />
        </>;
        return (
          <li key={key} className="editorial-enter min-w-0" style={{ "--editorial-delay": `${index * 40}ms` } as CSSProperties}>
            {suggestion
              ? <Link to={suggestion.href} title={label} className={className}>{content}</Link>
              : <button type="button" title={label} className={className} onClick={() => onPick(prompt)}>{content}</button>}
          </li>
        );
      })}
    </ul>
  );
}
