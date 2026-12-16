import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api, ApiError } from "../api/client";
import type { CompareClaim, CompareFieldKey, PaperComparison, PaperEvidence, Subject } from "../api/types";
import { Button } from "../components/Button";
import { Modal } from "../components/Modal";
import { PageHeader } from "../components/PageHeader";
import { DomainSubNav, MATERIALS_NAV } from "../components/DomainSubNav";
import { PaperCompareActions } from "../components/PaperComparePicker";
import { Skeleton } from "../components/Skeleton";
import { useToast } from "../components/Toast";
import { paperSourceLink } from "../utils/papers";
import { useQuickAskRegister } from "../components/quickAsk/QuickAskContext";

const fields: [CompareFieldKey, string][] = [
  ["research_question", "研究问题"], ["methods", "方法"], ["data", "数据"],
  ["metrics", "指标"], ["conclusions", "结论"], ["limitations", "局限"],
];
const reviewSections = [["differences", "差异"], ["consensus", "共识"], ["applicability", "适用场景"]] as const;

export function PaperComparePage() {
  const [params] = useSearchParams();
  const comparisonId = params.get("comparison");
  const key = JSON.stringify([comparisonId, comparisonId ? [] : params.getAll("analysis")]);
  return <PaperCompareResult key={key} />;
}

function PaperCompareResult() {
  const [params] = useSearchParams();
  const comparisonId = params.get("comparison");
  const analysisIds = params.getAll("analysis");
  const validSelection = analysisIds.length >= 2 && analysisIds.length <= 5 && new Set(analysisIds).size === analysisIds.length;
  const [comparison, setComparison] = useState<PaperComparison | null>(null);
  const [loading, setLoading] = useState(!!comparisonId || validSelection);
  const [error, setError] = useState("");
  const [missingAnalysis, setMissingAnalysis] = useState(false);
  const [retry, setRetry] = useState(0);
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [subjectId, setSubjectId] = useState("");
  useQuickAskRegister(subjectId ? { subject_id: subjectId, label: "当前论文对比" } : null);
  const [subjectStatus, setSubjectStatus] = useState<"loading" | "ready" | "failed">("loading");
  const [subjectRetry, setSubjectRetry] = useState(0);
  const [busy, setBusy] = useState<"save" | "md" | "csv" | null>(null);
  const [noteSubject, setNoteSubject] = useState<string | null>(null);
  const [reference, setReference] = useState<{ refNo: number; evidence: PaperEvidence[] } | null>(null);
  const pending = useRef<{ retry: number; promise: Promise<PaperComparison> } | null>(null);
  const toast = useToast();
  const navigate = useNavigate();

  useEffect(() => {
    if (!comparisonId && !validSelection) return;
    let active = true;
    setLoading(true); setError(""); setMissingAnalysis(false);
    if (!pending.current || pending.current.retry !== retry) {
      pending.current = { retry, promise: comparisonId ? api.paperComparison(comparisonId) : api.comparePapers(analysisIds) };
    }
    void pending.current.promise.then(data => {
      if (!active) return;
      setComparison(data); setSubjectId(data.subject_id ?? "");
      // Persist the generated snapshot's address so refresh never generates it again.
      if (!comparisonId) navigate(`/papers/compare?comparison=${encodeURIComponent(data.id)}`, { replace: true });
    }).catch((err: unknown) => {
      if (!active) return;
      const message = err instanceof Error ? err.message : "论文对比生成失败，请稍后重试。";
      setError(message); toast(message);
      setMissingAnalysis(!comparisonId && err instanceof ApiError && [404, 422].includes(err.status));
    }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
    // The parent remounts this result when its request inputs change.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [retry, navigate, toast]);

  useEffect(() => {
    let active = true;
    setSubjectStatus("loading");
    void api.listSubjects().then(data => { if (active) { setSubjects(data); setSubjectStatus("ready"); } })
      .catch(() => { if (active) setSubjectStatus("failed"); });
    return () => { active = false; };
  }, [subjectRetry]);

  async function saveNote() {
    if (!comparison || !subjectId || busy || comparison.note_document_id) return;
    setBusy("save");
    try {
      const note = await api.saveComparisonNote(comparison.id, subjectId);
      setComparison(old => old ? { ...old, note_document_id: note.note_document_id } : old);
      setNoteSubject(note.subject_id);
      toast("论文对比已保存为学科笔记。", "success");
    } catch (err) { toast(err instanceof Error ? err.message : "笔记保存失败，请重试。"); }
    finally { setBusy(null); }
  }

  async function exportFile(format: "md" | "csv") {
    if (!comparison || busy) return;
    setBusy(format);
    try {
      const response = await fetch(`/api/papers/comparisons/${encodeURIComponent(comparison.id)}/export?format=${format}`, {
        credentials: "same-origin",
      });
      if (!response.ok) {
        const data = await response.json().catch(() => null) as { detail?: unknown } | null;
        throw new Error(typeof data?.detail === "string" ? data.detail : "导出失败，请稍后重试。");
      }
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url; anchor.download = `comparison-${comparison.id}.${format}`;
      document.body.appendChild(anchor); anchor.click(); anchor.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      toast(format === "md" ? "Markdown 已导出。" : "CSV 已导出。", "success");
    } catch (err) { toast(err instanceof Error && !(err instanceof TypeError) ? err.message : "导出失败，请检查网络后重试。"); }
    finally { setBusy(null); }
  }

  function chip(refNo: number, evidence: PaperEvidence[] = []) {
    const paper = comparison?.papers.find(item => item.ref_no === refNo);
    if (!paper) return `[P${refNo}]`;
    return <button type="button" key={refNo} className="num mx-1 inline-flex min-h-8 items-center rounded-control bg-accent-soft px-2.5 text-xs font-semibold text-accent-soft-ink transition-colors hover:bg-accent hover:text-accent-ink focus-visible:outline focus-visible:outline-2"
      aria-label={`查看引用 P${refNo}，${paper.title}`} onClick={() => setReference({ refNo, evidence })}>[P{refNo}]</button>;
  }
  function claimContent(claim: CompareClaim) {
    const embedded = new Set<number>();
    const parts = claim.text.split(/(\[P[1-5]\])/g).map((part, index) => {
      const match = /^\[P([1-5])\]$/.exec(part);
      if (!match) return <span key={index}>{part}</span>;
      const refNo = Number(match[1]);
      embedded.add(refNo);
      return <span key={index}>{chip(refNo, claim.evidence)}</span>;
    });
    return <>{parts}{claim.ref_nos.filter(refNo => !embedded.has(refNo)).map(refNo => chip(refNo, claim.evidence))}</>;
  }
  const citedPaper = comparison?.papers.find(item => item.ref_no === reference?.refNo);
  const citedEvidence = reference?.evidence.filter(item => item.ref_no === reference.refNo) ?? [];
  const sourceLink = citedPaper && paperSourceLink(citedPaper.source_url);
  return <>
    <DomainSubNav label="资料与课程导航" items={MATERIALS_NAV} />
    <PageHeader title="论文对比" description={comparison?.title} backTo="/papers"
      secondaryActions={<PaperCompareActions />}
      segments={<nav aria-label="论文研究" className="segmented-track text-[13px]"><Link to="/papers" className="inline-flex h-8 items-center rounded-[7px] px-3 font-medium text-muted transition-colors hover:text-text">分析</Link><Link to="/papers/compare" aria-current="page" className="inline-flex h-8 items-center rounded-[7px] bg-canvas px-3 font-semibold text-accent shadow-card">对比</Link><Link to="/papers?packs=1" className="inline-flex h-8 items-center rounded-[7px] px-3 font-medium text-muted transition-colors hover:text-text">知识包</Link></nav>} />
    {loading ? <section aria-busy="true" className="space-y-4">
      <h2 className="text-lg font-medium">{comparisonId ? "正在读取对比结果" : "正在生成对比与综述"}</h2>
      <p role="status" className="text-sm text-muted">{comparisonId ? "正在加载已保存的对比快照。" : "正在逐篇核对核心维度并整理证据，通常需要一至两分钟。"}</p>
      <div className="rounded-panel border border-line bg-ground p-5"><Skeleton rows={6} rowClassName="h-16" label="加载多维对比表中" /></div>
    </section> : error ? <section role="alert" className="space-y-4 rounded-panel border border-line bg-ground p-5">
      <h2 className="text-lg font-medium">对比暂未完成</h2><p className="text-sm text-negative">{error}</p>
      {missingAnalysis && <p className="text-sm">请先在资料库完成各篇论文分析，再重新选择 2 至 5 篇论文进行对比。</p>}
      <div className="flex flex-wrap items-center gap-3"><Button onClick={() => setRetry(value => value + 1)}>重试</Button><Link to="/library" className="text-sm underline underline-offset-4">去做论文分析</Link></div>
    </section> : !comparison ? <section className="space-y-4 rounded-panel border border-line bg-ground p-5">
      <h2 className="text-lg font-medium">选择论文开始对比</h2>
      <p className="text-sm text-muted">请通过顶部「对比」选择 2 至 5 篇不同的已分析论文，也可从单篇分析结果页加入对比。</p>
      <Link to="/library" className="inline-block text-sm underline underline-offset-4">去资料库做论文分析</Link>
    </section> : <div className="space-y-8">
      <section aria-labelledby="compare-table-title" className="min-w-0 space-y-3">
        <h2 id="compare-table-title" className="text-lg font-medium">多维对比 · {comparison.papers.length} 篇</h2>
        <p id="compare-table-help" className="text-sm text-muted">可横向滚动查看各篇论文，点击引用查看原文依据。缺失项显示为「未提及」。</p>
        <div tabIndex={0} role="region" aria-label="论文横向对比表" aria-describedby="compare-table-help" className="max-w-full overflow-x-auto rounded-panel border border-line bg-ground">
          <table className="w-full table-fixed border-collapse text-left text-sm leading-7" style={{ minWidth: `${120 + comparison.papers.length * 260}px` }}>
            <caption className="sr-only">各维度与所选论文的横向对比</caption>
            <colgroup><col style={{ width: "120px" }} />{comparison.papers.map(paper => <col key={paper.ref_no} />)}</colgroup>
            <thead><tr><th scope="col" className="sticky left-0 z-10 bg-ground p-4 align-top font-medium">对比字段</th>
              {comparison.papers.map(paper => <th key={paper.ref_no} scope="col" className="p-4 align-top font-medium">
                {chip(paper.ref_no)}<span className="mt-2 block break-words">{paper.title}</span>
                {!paper.source_available && <span className="mt-2 block font-normal text-warning">原文已不可用 · 保留历史快照</span>}
              </th>)}</tr></thead>
            <tbody>{fields.map(([key, label]) => <tr key={key} className="border-t border-line">
              <th scope="row" className="sticky left-0 z-10 bg-ground p-4 align-top font-medium">{label}</th>
              {comparison.papers.map(paper => {
                const cell = comparison.rows.find(row => row.key === key)?.cells.find(item => item.ref_no === paper.ref_no);
                const missing = !cell || cell.status === "missing" || !cell.text?.trim();
                return <td key={paper.ref_no} className="break-words p-4 align-top">
                  <p className={`whitespace-pre-wrap ${missing ? "text-muted" : "text-text"}`}>{missing ? "未提及" : cell.text}</p>
                  {!missing && <>
                    {cell.status === "inferred" && <p className="mt-2 text-sm text-muted">依据原文推断</p>}
                    {key === "metrics" && <div className="mt-3 text-sm text-muted">
                      <p>{cell.comparability === "comparable" ? "指标上下文一致，可对照" : cell.comparability === "not_comparable" ? "指标上下文不同，无法直接比较" : "可比性尚不确定"}</p>
                      {cell.reason && <p>{cell.reason}</p>}
                      {cell.metric_context && <details className="mt-2"><summary className="cursor-pointer">查看指标上下文</summary>
                        <dl>{Object.entries(cell.metric_context).map(([name, value]) => <div key={name}><dt className="inline">{{ metric: "指标", dataset: "数据集", split: "划分", task: "任务", unit: "单位", direction: "方向", setting: "设置" }[name]} · </dt><dd className="inline">{value}</dd></div>)}</dl>
                      </details>}
                    </div>}
                    {cell.evidence.length > 0 && <div className="mt-3">{chip(paper.ref_no, cell.evidence)}</div>}
                  </>}
                </td>;
              })}
            </tr>)}</tbody>
          </table>
        </div>
      </section>
      {comparison.warnings.length > 0 && <aside aria-label="对比提示" className="rounded-panel border border-line bg-ground p-5 text-sm text-warning">
        <ul className="list-disc space-y-2 pl-5">{comparison.warnings.map((warning, index) => <li key={index}>{warning}</li>)}</ul>
      </aside>}
      <section aria-labelledby="review-title" className="space-y-5">
        <h2 id="review-title" className="text-lg font-medium">对比综述</h2>
        <p className="text-sm text-muted">以下综述依据原文证据整理，适用场景为综合推断，请结合原文摘录核对结论。</p>
        {reviewSections.map(([key, title]) => <section key={key} aria-labelledby={`review-${key}`} className="rounded-panel border border-line bg-ground p-5">
          <h3 id={`review-${key}`} className="mb-3 font-medium">{title}</h3>
          {comparison.review[key].length > 0 ? <ul className="space-y-4 text-sm leading-7">{comparison.review[key].map((claim, index) => <li key={index}>
            {claim.kind === "inferred" && <span className="mr-2 text-muted">推断</span>}{claimContent(claim)}
          </li>)}</ul> : <p className="text-sm text-muted">证据不足</p>}
        </section>)}
      </section>
      <section aria-labelledby="comparison-save-title" className="space-y-4 rounded-panel border border-line bg-ground p-5">
        <h2 id="comparison-save-title" className="text-lg font-medium">保存与导出</h2>
        <div className="flex flex-wrap items-end gap-3">
          <label className="min-w-0 text-sm">笔记所属学科<select aria-label="对比笔记所属学科" className="mt-2 block w-full max-w-xs" value={subjectId} disabled={!!comparison.note_document_id || subjectStatus !== "ready" || busy === "save"} onChange={event => setSubjectId(event.target.value)}>
            <option value="">{subjectStatus === "loading" ? "正在加载学科…" : "请选择学科"}</option>{subjects.map(subject => <option key={subject.id} value={subject.id}>{subject.name}</option>)}
          </select></label>
          <Button busy={busy === "save"} disabled={!!busy || !subjectId || subjectStatus !== "ready" || !!comparison.note_document_id} onClick={() => void saveNote()}>{comparison.note_document_id ? "已保存为学科笔记" : "保存为学科笔记"}</Button>
          <Button variant="secondary" busy={busy === "md"} disabled={!!busy} onClick={() => void exportFile("md")}>导出 Markdown</Button>
          <Button variant="secondary" busy={busy === "csv"} disabled={!!busy} onClick={() => void exportFile("csv")}>导出 CSV</Button>
        </div>
        {subjectStatus === "failed" && <p role="alert" className="text-sm text-negative">学科加载失败。<Button variant="ghost" onClick={() => setSubjectRetry(value => value + 1)}>重试加载学科</Button></p>}
        {subjectStatus === "ready" && !subjects.length && <p className="text-sm">请先<Link to="/subjects" className="mx-1 underline underline-offset-4">新建学科</Link>，再保存笔记。</p>}
        {comparison.note_document_id && <p role="status" className="text-sm">笔记已保存。<Link className="ml-2 underline underline-offset-4" to={`/library?tag=${encodeURIComponent("论文综述")}${noteSubject || comparison.subject_id ? `&subject=${encodeURIComponent(noteSubject || comparison.subject_id!)}` : ""}`}>查看学科笔记</Link></p>}
      </section>
    </div>}
    {reference && citedPaper && <Modal title={`[P${citedPaper.ref_no}] ${citedPaper.title}`} onClose={() => setReference(null)}>
      <div className="space-y-4 text-sm leading-7">
        {citedPaper.source_available ? <div className="flex flex-wrap gap-4">
          <Link to={`/papers?analysis=${encodeURIComponent(citedPaper.analysis_id)}`} className="underline underline-offset-4">查看单篇分析</Link>
          {sourceLink && <a href={sourceLink} target="_blank" rel="noreferrer" className="underline underline-offset-4">查看原文</a>}
        </div> : <p className="text-warning">原文已不可用，以下内容来自对比时保存的快照。</p>}
        {citedPaper.warnings.map((warning, index) => <p key={index} className="text-warning">{warning}</p>)}
        {citedEvidence.length > 0 ? citedEvidence.map((evidence, index) => <figure key={index} className="space-y-2 rounded-row bg-surface p-4">
          <blockquote className="whitespace-pre-wrap break-words">{evidence.quote}</blockquote><figcaption className="break-words text-muted">原文位置 · {evidence.locator}</figcaption>
        </figure>) : <p className="text-muted">点击表格或综述中的引用，可查看该条内容的证据摘录。</p>}
      </div>
    </Modal>}
  </>;
}
