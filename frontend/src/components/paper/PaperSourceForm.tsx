import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { Button } from "../Button";

/** 把链接当作一等入口：粘贴论文地址即可分析，不必先绕道资料库。 */
export function PaperSourceForm({ onAnalyze, onImport }: { onAnalyze: (url: string) => void; onImport: () => void }) {
  const [url, setUrl] = useState("");
  const [error, setError] = useState("");

  function submit(event: FormEvent) {
    event.preventDefault();
    const value = url.trim();
    let valid = false;
    try { valid = /^https?:$/.test(new URL(value).protocol); } catch { /* invalid URL */ }
    if (!valid) { setError("请粘贴以 http:// 或 https:// 开头的论文链接，例如 arXiv 页面。"); return; }
    setError("");
    onAnalyze(value);
  }

  return (
    <section aria-labelledby="paper-start-title" className="max-w-xl py-4">
      <h2 id="paper-start-title" className="text-lg font-medium text-text">分析一篇论文</h2>
      <p className="mt-1 text-[13px] leading-5 text-muted">会提取方法、结论、术语和关键公式，并生成读懂检查题。整个过程通常需要约一分钟。</p>
      <form onSubmit={submit} className="mt-4" noValidate>
        <label htmlFor="paper-url" className="mb-1.5 block text-[13px] font-medium text-text">论文链接</label>
        <div className="flex flex-wrap gap-2">
          <input
            id="paper-url"
            type="url"
            inputMode="url"
            value={url}
            aria-invalid={error ? true : undefined}
            aria-describedby={error ? "paper-url-error" : undefined}
            onChange={(event) => { setUrl(event.target.value); if (error) setError(""); }}
            placeholder="https://arxiv.org/abs/1706.03762"
            className="min-w-0 flex-1 basis-64"
          />
          <Button type="submit">开始分析</Button>
        </div>
        {error && <p id="paper-url-error" role="alert" className="mt-1.5 text-[13px] text-negative">{error}</p>}
      </form>
      <p className="mt-5 text-[13px] text-muted">
        也可以
        <button type="button" onClick={onImport} className="mx-1 text-accent underline underline-offset-2">按 arXiv 编号导入</button>
        ，或
        <Link to="/library" className="mx-1 text-accent underline underline-offset-2">从资料库选择已上传的 PDF</Link>。
      </p>
    </section>
  );
}
