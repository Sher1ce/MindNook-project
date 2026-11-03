import { useCallback, useEffect, useRef, useState } from "react";
import { Trash2, RotateCw } from "lucide-react";
import { api } from "../api/client";
import type { Card as NoteCard, Document } from "../api/types";
import { Card } from "../components/Card";
import { Button } from "../components/Button";
import { Badge } from "../components/Badge";
import { EmptyState } from "../components/EmptyState";
import { Skeleton } from "../components/Skeleton";
import { DocumentSelect } from "../components/DocumentSelect";
import { useToast } from "../components/Toast";
export function CardsPage() {
  const toast = useToast();
  const [cards, setCards] = useState<NoteCard[]>([]);
  const [documents, setDocuments] = useState<Document[]>([]);
  const [scope, setScope] = useState<string[]>([]);
  const [filter, setFilter] = useState("");
  const [count, setCount] = useState(5);
  const [flipped, setFlipped] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const form = useRef<HTMLDivElement>(null);
  const generation = useRef(0);
  const load = useCallback(async () => {
    const current = ++generation.current;
    setLoading(true);
    try {
      const data = await api.cards(filter);
      if (current === generation.current) {
        setCards(data);
        setFailed(false);
      }
    } catch (error) {
      if (current === generation.current) {
        toast(error);
        setFailed(true);
      }
    } finally {
      if (current === generation.current) setLoading(false);
    }
  }, [filter, toast]);
  useEffect(() => {
    api.documents().then(setDocuments).catch(toast);
  }, [toast]);
  useEffect(() => {
    void load();
    return () => {
      generation.current++;
    };
  }, [load]);
  async function generate() {
    setBusy(true);
    try {
      await api.generateCards(scope, count);
      toast("卡片已生成", "success");
      await load();
    } catch (error) {
      toast(error);
    } finally {
      setBusy(false);
    }
  }
  async function remove(card: NoteCard) {
    if (!window.confirm(`确定删除卡片“${card.front}”？`)) return;
    setBusy(true);
    try {
      await api.deleteCard(card.id);
      setCards((old) => old.filter((c) => c.id !== card.id));
      setFlipped((old) => old.filter((key) => key !== card.id));
    } catch (error) {
      toast(error);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <div className="page-heading">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">学习卡片</h1>
          <p className="page-subtitle">翻转卡片，主动回忆关键知识</p>
        </div>
      </div>
      <Card className="mb-6">
        <div ref={form}>
          <h2 className="mb-4 font-semibold">生成笔记卡片</h2>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void generate();
            }}
            className="space-y-4"
          >
            <DocumentSelect documents={documents} value={scope} onChange={setScope} disabled={busy} />
            <div className="flex items-center gap-3">
              <label className="text-sm">
                数量{" "}
                <input
                  type="number"
                  min={1}
                  max={50}
                  value={count}
                  disabled={busy}
                  onChange={(e) => setCount(Number(e.target.value))}
                  className="num ml-2 w-20"
                />
              </label>
              <Button type="submit" busy={busy} disabled={!Number.isInteger(count) || count < 1 || count > 50}>
                {busy ? "生成中…" : "生成卡片"}
              </Button>
            </div>
          </form>
        </div>
      </Card>
      <div className="mb-4 flex items-center justify-between gap-3">
        <label className="text-sm">
          筛选资料{" "}
          <select value={filter} disabled={busy} className="ml-2 max-w-xs" onChange={(e) => setFilter(e.target.value)}>
            <option value="">全部资料</option>
            {documents.map((d) => (
              <option key={d.id} value={d.id}>
                {d.title}
              </option>
            ))}
          </select>
        </label>
        <span className="text-sm text-slate-500">点击卡片翻面</span>
      </div>
      {loading ? (
        <Skeleton rowClassName="h-64" />
      ) : failed ? (
        <EmptyState title="卡片加载失败" action={<Button onClick={() => void load()}>重试</Button>} />
      ) : !cards.length ? (
        <EmptyState
          title="还没有学习卡片"
          description="选择资料，生成一组知识卡片"
          action={
            <Button
              onClick={() => {
                form.current?.scrollIntoView({ behavior: "smooth" });
                form.current?.querySelector("select")?.focus();
              }}
            >
              去生成
            </Button>
          }
        />
      ) : (
        <div className="grid grid-cols-2 gap-4 xl:grid-cols-3">
          {cards.map((card) => {
            const back = flipped.includes(card.id);
            return (
              <div key={card.id} className="flip-card group relative hover-lift rounded-card">
                <button
                  aria-label={`删除卡片 ${card.front}`}
                  disabled={busy}
                  onClick={() => void remove(card)}
                  className="active:scale-[0.98] motion-reduce:transition-none motion-reduce:active:scale-100 disabled:active:scale-100 absolute right-2 top-2 z-10 rounded-lg bg-white p-2 text-red-500 opacity-0 shadow-card transition-[transform,background-color,color,opacity] duration-150 ease-out focus:opacity-100 group-hover:opacity-100 disabled:opacity-30"
                >
                  <Trash2 size={16} />
                </button>
                <button
                  aria-pressed={back}
                  aria-label={`翻转卡片：${card.front}`}
                  className="transition-[transform,background-color,border-color,color,opacity] duration-150 ease-out active:scale-[0.98] motion-reduce:transition-none motion-reduce:active:scale-100 disabled:active:scale-100 block w-full text-left"
                  onClick={() => setFlipped((old) => (back ? old.filter((key) => key !== card.id) : [...old, card.id]))}
                >
                  <div className={`flip-inner relative grid min-h-64 ${back ? "flipped" : ""}`}>
                    <div
                      aria-hidden={back}
                      className="flip-face col-start-1 row-start-1 flex flex-col rounded-card bg-white p-6 shadow-card"
                    >
                      <p className="mb-4 text-xs text-indigo-600">问题</p>
                      <p className="flex-1 whitespace-pre-wrap break-words font-medium">{card.front}</p>
                      <span className="mt-5 flex items-center gap-1 text-xs text-slate-500">
                        <RotateCw size={13} />
                        点击查看答案
                      </span>
                    </div>
                    <div
                      aria-hidden={!back}
                      className="flip-face flip-back col-start-1 row-start-1 rounded-card bg-indigo-50 p-6 shadow-card"
                    >
                      <p className="mb-4 text-xs text-indigo-600">答案</p>
                      <p className="whitespace-pre-wrap break-words text-sm leading-7">{card.back}</p>
                      {card.source_quote && (
                        <p className="mt-4 border-t border-slate-200/70 pt-3 text-xs text-slate-500">来源：{card.source_quote}</p>
                      )}
                      <div className="mt-3 flex flex-wrap gap-1">
                        {card.tags.map((tag) => (
                          <Badge key={tag}>{tag}</Badge>
                        ))}
                      </div>
                    </div>
                  </div>
                </button>
              </div>
            );
          })}
        </div>
      )}
    </>
  );
}
