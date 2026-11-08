import clsx from "clsx";
import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "../api/client";
import type { WordExample } from "../api/types";
import { normalizeWordExamples } from "../utils/words";
import { Button } from "./Button";
import { useToast } from "./Toast";

function failureMessage(error: unknown) {
  if (error instanceof ApiError) {
    if (error.status === 409) return "例句正在生成中，请稍后重试。";
    if (error.status === 503) return "例句生成服务暂不可用，请稍后重试。";
    if (error.status === 504) return "例句生成超时，请稍后重试。";
    if (error.status === 502) return "例句生成服务返回异常，请稍后重试。";
    if (error.status === 404) return "未找到该单词，无法生成例句。";
    if (error.status === 0) return "无法连接后端，例句暂不可用。";
  }
  return "例句暂不可用，请稍后重试。";
}

/** 双语例句（最多 2 条）；无例句时提供按需生成入口。 */
export function WordExamples({
  word,
  examples,
  onGenerated,
  className,
}: {
  word: string;
  examples?: WordExample[];
  onGenerated?: (examples: WordExample[]) => void;
  className?: string;
}) {
  const toast = useToast();
  const [items, setItems] = useState(() => normalizeWordExamples(examples));
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const request = useRef(0);
  const alive = useRef(true);

  useEffect(() => {
    alive.current = true;
    return () => { alive.current = false; };
  }, []);

  useEffect(() => {
    request.current += 1;
    setItems(normalizeWordExamples(examples));
    setBusy(false);
    setMessage("");
  }, [word, examples]);

  async function generate() {
    if (busy || !word.trim()) return;
    const token = ++request.current;
    setBusy(true);
    setMessage("");
    try {
      const data = await api.generateWordExamples(word);
      if (!alive.current || token !== request.current) return;
      const next = normalizeWordExamples(data.examples);
      if (!next.length) {
        setMessage("例句暂不可用，请稍后重试。");
        toast("例句生成失败，未返回有效内容，请稍后重试。");
        return;
      }
      setItems(next);
      onGenerated?.(next);
      toast("例句已生成", "success");
    } catch (error) {
      if (!alive.current || token !== request.current) return;
      setMessage("例句暂不可用，请稍后重试。");
      toast(failureMessage(error));
    } finally {
      if (alive.current && token === request.current) setBusy(false);
    }
  }

  return <div className={clsx("space-y-3", className)}>
    <h4 className="text-sm font-medium text-text">例句</h4>
    {items.length ? <ol className="space-y-3">
      {items.map((example, index) => <li key={`${index}:${example.en}`} className="space-y-1">
        <p lang="en" className="break-words text-sm leading-6 text-text">{example.en}</p>
        <p lang="zh-CN" className="break-words text-[13px] leading-5 text-muted">{example.zh}</p>
      </li>)}
    </ol> : <div className="rounded-row border border-dashed border-control px-4 py-3">
      <p className="text-[13px] text-muted">暂无例句</p>
      <div className="mt-2 flex flex-wrap items-center gap-3">
        <Button variant="secondary" busy={busy} disabled={!word.trim()} onClick={() => void generate()}>生成例句</Button>
        {busy && <span role="status" className="text-[13px] text-muted">正在生成…</span>}
        {message && <p role="alert" className="text-[13px] text-negative">{message}</p>}
      </div>
    </div>}
  </div>;
}
