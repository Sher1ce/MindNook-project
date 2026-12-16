import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { GoodQuestion, GoodQuestionCategory, GoodQuestionScan, Subject } from "../api/types";
import { Badge } from "../components/Badge";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { MathText } from "../components/MathText";
import { PageHeader } from "../components/PageHeader";
import { Skeleton } from "../components/Skeleton";
import { useToast } from "../components/Toast";

const categories: { value: GoodQuestionCategory | ""; label: string }[] = [
  { value: "", label: "全部" }, { value: "classic", label: "经典题" },
  { value: "comprehensive", label: "综合题" }, { value: "trap", label: "易错题" },
];

export function GoodQuestionsPage({ embedded = false }: { embedded?: boolean }) {
  const toast = useToast();
  const [category, setCategory] = useState<GoodQuestionCategory | "">("");
  const [subject, setSubject] = useState("");
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [items, setItems] = useState<GoodQuestion[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [subjectError, setSubjectError] = useState("");
  const [busy, setBusy] = useState(false);
  const [scanResult, setScanResult] = useState<GoodQuestionScan | null>(null);
  const requestVersion = useRef(0);
  const load = useCallback(async () => {
    const version = ++requestVersion.current;
    setLoading(true);
    setError("");
    try {
      const data = await api.goodQuestions(category || undefined, subject || undefined);
      if (version === requestVersion.current) setItems(data);
    } catch (failure) {
      if (version === requestVersion.current) setError(failure instanceof Error ? failure.message : "好题库加载失败，请重试");
    } finally {
      if (version === requestVersion.current) setLoading(false);
    }
  }, [category, subject]);
  useEffect(() => {
    void load();
    return () => { requestVersion.current += 1; };
  }, [load]);
  const loadSubjects = useCallback(async () => {
    try { setSubjects(await api.listSubjects()); setSubjectError(""); }
    catch (failure) { setSubjectError(failure instanceof Error ? failure.message : "学科加载失败"); }
  }, []);
  useEffect(() => { void loadSubjects(); }, [loadSubjects]);

  async function scan() {
    setBusy(true);
    setError("");
    try {
      setScanResult(await api.scanGoodQuestions());
      await load();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "扫描失败，请重试");
    } finally { setBusy(false); }
  }
  async function decide(item: GoodQuestion, action: "accept" | "reject") {
    setBusy(true);
    try {
      const updated = await (action === "accept" ? api.acceptGoodQuestion(item.id) : api.rejectGoodQuestion(item.id));
      setItems(old => updated.status === "rejected" ? old.filter(row => row.id !== item.id)
        : old.map(row => row.id === item.id ? updated : row));
      toast(updated.status === "rejected" ? "已否决，后续扫描会跳过此题" : "已采纳好题", "success");
    } catch (failure) { toast(failure); }
    finally { setBusy(false); }
  }

  return <>
    {!embedded && <Link to="/review" className="mb-4 inline-flex min-h-11 items-center text-sm text-accent underline">返回错题本</Link>}
    <PageHeader level={embedded ? "h2" : "h1"} title="好题库" description="根据答案、解析、考点覆盖与作答证据，自动建议值得保留的题目"
      primaryAction={!embedded ? <Button busy={busy} disabled={loading} onClick={() => void scan()}>手动扫描</Button> : undefined}
      secondaryActions={embedded ? <Button variant="secondary" busy={busy} disabled={loading} onClick={() => void scan()}>手动扫描</Button> : undefined}
    />
    <div className="mb-6 flex flex-wrap items-center justify-between gap-4">
      <nav aria-label="好题分类" className="segmented-track">
        {categories.map(tab => (
          <button
            key={tab.value}
            type="button"
            aria-pressed={category === tab.value}
            disabled={busy}
            onClick={() => setCategory(tab.value)}
            className={`inline-flex h-8 items-center rounded-[7px] px-3 text-[13px] transition-colors disabled:opacity-50 ${
              category === tab.value
                ? "bg-canvas font-semibold text-accent shadow-card"
                : "font-medium text-muted hover:text-text"
            }`}
          >
            {tab.label}
          </button>
        ))}
      </nav>
      <label className="flex items-center gap-2 text-sm text-muted">学科
        <select aria-label="好题学科" value={subject} disabled={busy} className="max-w-full" onChange={event => setSubject(event.target.value)}>
          <option value="">全部学科</option>
          {subjects.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
        </select>
      </label>
    </div>
    {subjectError && <p role="alert" className="mb-4 text-sm text-negative">{subjectError} <Button variant="ghost" onClick={() => void loadSubjects()}>重试学科</Button></p>}
    {scanResult && <section aria-label="扫描结果" className="mb-6 rounded-panel border border-line bg-right-pane p-4 text-sm">
      <p role="status">已扫描 {scanResult.scanned} 题，新增建议 {scanResult.suggested} 题</p>
      <p className="mt-2 text-muted">判定版本 {scanResult.version}。有效样本满 5 次后，错误率参与评分。</p>
      {scanResult.decisions.some(row => row.outcome === "skipped") && <details className="mt-2">
        <summary className="cursor-pointer">查看跳过原因</summary>
        <ul className="mt-2 space-y-2 text-muted">{scanResult.decisions.filter(row => row.outcome === "skipped").map(row =>
          <li key={row.question_id}>{row.reason}</li>)}</ul>
      </details>}
    </section>}
    {error && <div role="alert" className="mb-4 text-sm text-negative">{error} <Button variant="secondary" disabled={busy} onClick={() => void load()}>重新加载</Button></div>}
    {loading ? <Skeleton rows={3} rowClassName="h-48" label="正在加载好题" /> : !error && (items.length ?
      <section aria-label="好题列表" className="space-y-4">
        {items.map(item => <Card key={item.id}>
          <article className="min-w-0 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2 text-sm text-muted">
              <span>{categories.find(tab => tab.value === item.category)?.label} · {subjects.find(s => s.id === item.subject_id)?.name ?? "未指定学科"}</span>
              <div className="flex items-center gap-2">
                <Badge tone={item.status === "accepted" ? "accent" : "neutral"}>{item.status === "accepted" ? "已采纳" : "待采纳"}</Badge>
                <span className="num text-xs text-muted">综合分 {item.score.toFixed(2)}</span>
              </div>
            </div>
            <h2 className="max-w-[68ch] break-words font-sans text-[15px] font-medium leading-relaxed text-text"><MathText content={item.stem} /></h2>
            <p className="whitespace-pre-wrap break-words text-sm text-muted">{item.reason}</p>
            <div className="flex flex-wrap items-center justify-between gap-4">
              <span className="text-xs text-muted">判定版本 {item.version}</span>
              <div className="flex flex-wrap items-center gap-2">
                <Link className="rounded px-3 py-2 text-sm underline focus-visible:outline focus-visible:outline-2" to={`/quiz?quiz=${encodeURIComponent(item.quiz_id)}&question=${encodeURIComponent(item.question_id)}`}>查看原题</Link>
                {item.status === "suggested" && <Button disabled={busy} onClick={() => void decide(item, "accept")}>采纳</Button>}
                <Button variant="secondary" disabled={busy} onClick={() => void decide(item, "reject")}>否决</Button>
              </div>
            </div>
          </article>
        </Card>)}
      </section> : <section className="rounded-lg border border-line p-6">
        <h2 className="text-lg font-medium">当前分类暂无好题</h2>
        <p className="mt-2 text-sm text-muted">录入错题后会自动核验并建议收录，也可手动扫描已有题目。</p>
        <Link to="/review" className="mt-4 inline-flex min-h-11 items-center text-sm text-accent underline">去录入错题</Link>
      </section>)}
  </>;
}
