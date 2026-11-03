import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api/client";
import type { WordEntry, WordLookupResult } from "../api/types";
import { Button } from "./Button";
import { Card } from "./Card";
import { Skeleton } from "./Skeleton";
import { useToast } from "./Toast";

function webUrl(value: string) {
  try { const url = new URL(value); return ["https:", "http:"].includes(url.protocol) ? url : null; }
  catch { return null; }
}

function WordDetails({ word, initial }: { word: string; initial?: WordEntry }) {
  const [entry, setEntry] = useState(initial);
  const [lookup, setLookup] = useState<WordLookupResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [detailError, setDetailError] = useState("");
  const active = useRef(true);
  useEffect(() => {
    active.current = true;
    api.getWord(word).then((data) => { if (active.current) setEntry(data); }).catch((error: unknown) => {
      if (active.current) setDetailError(error instanceof ApiError && error.status === 404 ? "本地词库暂无此词，可尝试联网查询。" : error instanceof Error ? error.message : "词条加载失败");
    });
    return () => { active.current = false; };
  }, [word]);
  async function lookupMore() {
    setBusy(true); setMessage("");
    try {
      const data = await api.lookupWord(word);
      if (!active.current) return;
      setLookup(data);
      if (data.local) { setEntry(data.local); setDetailError(""); }
      if (!data.web.length) setMessage("接口优先返回本地词条，暂无更多联网结果。可稍后重试或查阅在线词典。");
    } catch (error) {
      if (active.current) setMessage(error instanceof ApiError && error.status === 503
        ? "联网查询暂不可用，请先使用本地词库；配置 Tavily 搜索服务后可查询更多内容。"
        : error instanceof Error ? error.message : "查询失败，请稍后重试");
    } finally { if (active.current) setBusy(false); }
  }
  return <Card className="mt-3 space-y-4">
    <h3 className="text-lg font-semibold">{word} · 词条详情</h3>
    {detailError && <p className="text-sm text-slate-500" role="status">{detailError}</p>}
    {entry && <><div><h4 className="mb-2 text-sm font-medium">完整释义</h4>{entry.translation.length ? entry.translation.map((text, i) => <p className="whitespace-pre-wrap break-words text-sm" key={i}>{text}</p>) : <p className="text-sm text-slate-500">暂无中文释义</p>}</div>
      <div><h4 className="mb-2 text-sm font-medium">英英释义</h4>{entry.definition.length ? entry.definition.map((text, i) => <p className="whitespace-pre-wrap break-words text-sm text-slate-500" key={i}>{text}</p>) : <p className="text-sm text-slate-500">暂无英英释义</p>}</div></>}
    <Button variant="secondary" busy={busy} onClick={() => void lookupMore()}>联网查更多</Button>
    {message && <p role="status" className="text-sm text-slate-500">{message}</p>}
    {lookup?.web.map((result, index) => {
      const url = webUrl(result.url);
      return <div className="border-t border-slate-200/70 py-3" key={`${result.url}:${index}`}><h4 className="font-medium">{url ? <a className="text-indigo-600 hover:underline" href={url.href} target="_blank" rel="noopener noreferrer">{result.title}</a> : result.title}</h4><p className="my-2 whitespace-pre-wrap text-sm text-slate-500">{result.snippet}</p>{url && <a href={url.href} target="_blank" rel="noopener noreferrer" className="break-all text-xs text-slate-500 underline">{url.hostname}</a>}</div>;
    })}
  </Card>;
}

export function WordSearch({ revision, members, onChanged }: { revision: number; members: Set<string>; onChanged: () => void }) {
  const toast = useToast();
  const [q, setQ] = useState("");
  const [results, setResults] = useState<WordEntry[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const [adding, setAdding] = useState<Set<string>>(new Set());
  const [added, setAdded] = useState<Set<string>>(new Set());
  const sequence = useRef(0);
  const timer = useRef<ReturnType<typeof setTimeout>>();
  async function search(query: string, token: number) {
    if (!query) { setResults([]); setLoading(false); return; }
    try { const data = await api.searchWords(query); if (token === sequence.current) { setResults(data.local); setError(""); } }
    catch (error) { if (token === sequence.current) setError(error instanceof Error ? error.message : "搜索失败"); }
    finally { if (token === sequence.current) setLoading(false); }
  }
  useEffect(() => {
    const token = ++sequence.current;
    setLoading(Boolean(q.trim())); setError("");
    timer.current = setTimeout(() => void search(q.trim(), token), 300);
    return () => { clearTimeout(timer.current); ++sequence.current; };
  }, [q, retry, revision]);
  async function add(word: string) {
    if (adding.has(word)) return;
    setAdding((old) => new Set(old).add(word));
    try { await api.addWordbook(word); setAdded((old) => new Set(old).add(word)); onChanged(); toast("已加入生词本", "success"); }
    catch (error) { toast(error); }
    finally { setAdding((old) => { const next = new Set(old); next.delete(word); return next; }); }
  }
  // Newly added entries stay disabled while the parent refreshes membership.
  useEffect(() => { setAdded(new Set()); }, [members]);
  return <section aria-label="搜索单词" id="word-search" className="mb-6">
    <form className="flex gap-3" onSubmit={(event) => { event.preventDefault(); clearTimeout(timer.current); const token = ++sequence.current; setLoading(Boolean(q.trim())); setError(""); void search(q.trim(), token); }}>
      <input aria-label="搜索单词" className="min-w-0 flex-1" placeholder="输入英文单词或中文释义，回车搜索" value={q} onChange={(event) => { ++sequence.current; setQ(event.target.value); setSelected(null); }} />
      <Button type="submit">搜索</Button>
    </form>
    {loading ? <div className="mt-4"><Skeleton /></div> : error ? <div className="mt-4" role="alert"><p className="mb-2 text-sm text-red-600">{error}</p><Button variant="secondary" onClick={() => setRetry((n) => n + 1)}>重试搜索</Button></div> : q.trim() && <div className="mt-4 space-y-3">
      {!results.length && <div className="rounded-xl border bg-white p-4"><p className="mb-3 text-sm text-slate-500">本地词库未找到匹配词条，请换个关键词，或联网查询英文单词。</p><Button variant="secondary" onClick={() => setSelected(q.trim())}>查询「{q.trim()}」</Button></div>}
      {results.map((entry) => {
        const inBook = members.has(entry.word) || added.has(entry.word) || entry.in_wordbook;
        return <div key={entry.word}><div className="flex flex-wrap items-center gap-3 rounded-card bg-white p-4 shadow-card hover-lift">
          <button className="transition-[transform,background-color,border-color,color,opacity] duration-150 ease-out active:scale-[0.98] motion-reduce:transition-none motion-reduce:active:scale-100 disabled:active:scale-100 min-w-40 flex-1 text-left" aria-expanded={selected === entry.word} onClick={() => setSelected(selected === entry.word ? null : entry.word)}>
            <span className="text-lg font-bold">{entry.word}</span><span className="ml-3 text-sm text-slate-500">{entry.phonetic && `/${entry.phonetic}/`} {entry.pos}</span>
            <span className="mt-2 block line-clamp-2 whitespace-pre-wrap text-sm text-slate-500">{entry.translation.join("；") || "暂无中文释义"}</span>
            <span className="mt-2 flex gap-2">{entry.levels.map((level) => <span key={level} className={`rounded px-2 py-1 text-xs ${level.toLowerCase() === "cet6" ? "bg-purple-50 text-purple-700" : "bg-blue-50 text-blue-700"}`}>{level.toUpperCase()}</span>)}</span>
          </button>
          <Button variant="secondary" disabled={inBook} busy={adding.has(entry.word)} onClick={() => void add(entry.word)}>{inBook ? "已在" : "＋ 加入生词本"}</Button>
        </div>{selected === entry.word && <WordDetails key={entry.word} word={entry.word} initial={entry} />}</div>;
      })}
    </div>}
    {selected && !results.some((entry) => entry.word === selected) && <WordDetails key={selected} word={selected} />}
  </section>;
}
