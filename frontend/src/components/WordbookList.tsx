import { useState } from "react";
import { api } from "../api/client";
import type { UserWord, WordbookStats } from "../api/types";
import { Button } from "./Button";
import { Card } from "./Card";
import { EmptyState } from "./EmptyState";
import { MasteryBar } from "./KnowledgeDetails";
import { Skeleton } from "./Skeleton";
import { useToast } from "./Toast";

export function WordbookList({ words, stats, loading, error, onChanged, onRetry }: { words: UserWord[]; stats: WordbookStats | null; loading: boolean; error: string; onChanged: () => void; onRetry: () => void }) {
  const toast = useToast();
  const [filter, setFilter] = useState<"" | "learning" | "mastered">("");
  const [deleting, setDeleting] = useState<Set<string>>(new Set());
  const visible = words.filter((word) => !filter || (filter === "learning" ? word.status !== "mastered" : word.status === "mastered"));
  async function remove(word: string) {
    setDeleting((old) => new Set(old).add(word));
    try { await api.removeWordbook(word); onChanged(); toast("已从生词本删除", "success"); }
    catch (error) { toast(error); }
    finally { setDeleting((old) => { const next = new Set(old); next.delete(word); return next; }); }
  }
  const labels = { new: "新词", learning: "学习中", mastered: "已掌握" };
  return <section aria-label="生词本列表">
    <div className="mb-5 grid grid-cols-2 gap-3 xl:grid-cols-4">{[["总词数", stats?.total], ["今日到期", stats?.due_today], ["已掌握", stats?.mastered], ["CET4 / CET6 词库总量", stats ? `${stats.cet4_total} / ${stats.cet6_total}` : undefined]].map(([label, value]) => <Card key={label}><p className="text-sm text-muted">{label}</p><p className="num mt-3 text-2xl font-semibold text-text">{value ?? "—"}</p></Card>)}</div>
    <div className="mb-4"><label className="mr-3 text-sm" htmlFor="word-status">状态筛选</label><select id="word-status" value={filter} onChange={(event) => setFilter(event.target.value as typeof filter)}><option value="">全部</option><option value="learning">学习中（含新词）</option><option value="mastered">已掌握</option></select></div>
    {error ? <EmptyState title="生词本加载失败" description={error} action={<Button onClick={onRetry}>重试</Button>} /> : loading ? <Skeleton /> : !visible.length ? <EmptyState title={filter ? "当前状态下没有单词" : "生词本还是空的"} description="在上方搜索英文单词或中文释义，加入生词本后开始学习。" action={<Button variant="secondary" onClick={() => { document.getElementById("word-search")?.scrollIntoView({ behavior: "smooth" }); document.querySelector<HTMLInputElement>('#word-search input')?.focus(); }}>去搜索</Button>} /> : <div className="stagger-list space-y-3">{visible.map((word) => <div key={word.word} className="flex flex-wrap items-center gap-4 border-b border-line py-5"><div className="min-w-40 flex-1"><div className="flex flex-wrap items-center gap-3"><h3 className="break-words text-3xl font-medium">{word.word}</h3><span className={`rounded px-2 py-1 text-[13px] ${word.status === "mastered" ? "badge-positive" : "bg-surface text-muted"}`}>{labels[word.status]} · {word.status}</span></div><p className="mt-2 text-sm text-muted">{word.phonetic ? `/${word.phonetic}/` : "暂无音标"}</p><p className="mt-2 line-clamp-2 text-sm text-muted">{word.translation.join("；") || "暂无中文释义"}</p><p className="num mt-2 text-[13px] text-muted">到期时间：{word.due_at ? new Date(word.due_at).toLocaleString("zh-CN") : "—"}</p></div><div className="w-40"><MasteryBar value={word.mastery} /></div><Button variant="ghost" busy={deleting.has(word.word)} onClick={() => void remove(word.word)}>删除</Button></div>)}</div>}
  </section>;
}
