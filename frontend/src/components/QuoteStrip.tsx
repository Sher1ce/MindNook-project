import { useCallback, useEffect, useState } from "react";
import { Bookmark, RefreshCw } from "lucide-react";
import { api } from "../api/client";
import type { QuoteCategoryFilter, TodayQuote } from "../api/types";
import { useToast } from "./Toast";
import { BookStackIllustration } from "./illustrations";

/** 反思类名言的固定思考提示：不随机，避免同一句每天给出不同引导。 */
const REFLECTION_PROMPT = "这句话放到今天的学习里，会改变哪一个小决定？";

/**
 * 资料库页头下方的「今日名言」细带。
 * 同一天同一类别由后端确定性挑选，前端只按 category 切换激励 / 反思视角，不做随机。
 */
export function QuoteStrip() {
  const toast = useToast();
  const [data, setData] = useState<TodayQuote | null>(null);
  const [category, setCategory] = useState<QuoteCategoryFilter | undefined>(undefined);
  const [loading, setLoading] = useState(true);
  const [favorite, setFavorite] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let live = true;
    setLoading(true);
    void api.todayQuote(category)
      .then((today) => {
        if (!live) return;
        setData(today);
        setFavorite(today.favorite);
      })
      .catch(() => {
        // 名言只是页头装饰，接口不可用时静默隐藏，不影响资料库主流程。
        if (live) setData(null);
      })
      .finally(() => {
        if (live) setLoading(false);
      });
    return () => { live = false; };
  }, [category]);

  const toggleFavorite = useCallback(async () => {
    if (!data?.quote || busy) return;
    setBusy(true);
    try {
      const result = favorite
        ? await api.unfavoriteQuote(data.quote.id)
        : await api.favoriteQuote(data.quote.id);
      setFavorite(result.favorite);
      toast(result.favorite ? "已收藏这句，闲时再读。" : "已取消收藏。", "success");
    } catch (error) {
      toast(error);
    } finally {
      setBusy(false);
    }
  }, [busy, data, favorite, toast]);

  function switchView() {
    if (loading || !data?.quote) return;
    setCategory(data.quote.category === "inspiration" ? "reflection" : "inspiration");
  }

  if (!data?.quote) return null;
  const quote = data.quote;
  const isReflection = quote.category === "reflection";

  return (
    <section aria-label="今日名言" className="quote-strip mb-6">
      <div className="relative z-[1] flex min-w-0 flex-col gap-3 sm:flex-row sm:items-center sm:gap-5">
        <button
          type="button"
          aria-pressed={favorite}
          aria-label={favorite ? "取消收藏今日名言" : "收藏今日名言"}
          onClick={() => void toggleFavorite()}
          className="quote-copy min-w-0 flex-1 rounded-row text-left focus-visible:outline focus-visible:outline-2 disabled:opacity-70"
        >
          <blockquote className="quote-text">“{quote.text}”</blockquote>
          <p className="quote-source flex flex-wrap items-center gap-x-2 gap-y-1">
            <span>— {quote.author} · {quote.source}</span>
            <span className="quote-favorite" data-on={favorite}>
              <Bookmark size={12} aria-hidden="true" fill={favorite ? "currentColor" : "none"} />
              {favorite ? "已收藏" : "点击收藏"}
            </span>
          </p>
          {isReflection && <p className="quote-thought">想一想：{REFLECTION_PROMPT}</p>}
        </button>

        <div className="flex shrink-0 items-center gap-2 sm:flex-col sm:items-end">
          <button
            type="button"
            className="quote-action"
            aria-label="换一句"
            title="换一句（激励 / 反思）"
            disabled={loading}
            onClick={switchView}
          >
            <RefreshCw size={15} className={loading ? "animate-spin" : undefined} aria-hidden="true" />
          </button>
          <span className="hidden sm:block" aria-hidden="true">
            <BookStackIllustration size={54} />
          </span>
        </div>
      </div>
    </section>
  );
}
