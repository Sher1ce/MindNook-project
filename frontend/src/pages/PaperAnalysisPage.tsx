import { ImportModal } from "../components/ImportModal";
import { KnowledgePacksModal } from "../components/KnowledgePacksModal";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import type { PaperAnalysis, PaperChecks, Subject } from "../api/types";
import { Button } from "../components/Button";
import { PageHeader } from "../components/PageHeader";
import { DomainSubNav, MATERIALS_NAV } from "../components/DomainSubNav";
import { Skeleton } from "../components/Skeleton";
import { MarkdownAnswer } from "../components/MarkdownAnswer";
import { paperNote, paperSections, paperSourceLink } from "../utils/papers";
import { PaperCompareActions } from "../components/PaperComparePicker";
import { PaperGuide } from "../components/paper/PaperGuide";
import { PaperSourceForm } from "../components/paper/PaperSourceForm";
import { EmptyState } from "../components/EmptyState";
import { useQuickAskRegister } from "../components/quickAsk/QuickAskContext";

export function PaperAnalysisPage() {
  const [params] = useSearchParams();
  const sourceKey = params.get("analysis") ?? params.get("document_id") ?? params.get("url") ?? "";
  return <PaperAnalysisResult key={sourceKey} />;
}

function PaperAnalysisResult() {
  const [params, setParams] = useSearchParams();
  const [importOpen, setImportOpen] = useState(false);
  const [packsOpen, setPacksOpen] = useState(params.get("packs") === "1");
  // Sidebar navigation can change only the query while this page stays mounted.
  useEffect(() => { setPacksOpen(params.get("packs") === "1"); }, [params]);
  function closePacks() {
    setPacksOpen(false);
    setParams(previous => { const next = new URLSearchParams(previous); next.delete("packs"); return next; }, { replace: true });
  }
  const navigate = useNavigate();
  const analysisId = params.get("analysis");
  const documentId = params.get("document_id");
  const sourceUrl = params.get("url");
  const [paper, setPaper] = useState<PaperAnalysis | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [subjectError, setSubjectError] = useState("");
  const [subjectRetry, setSubjectRetry] = useState(0);
  const [subjectId, setSubjectId] = useState("");
  useQuickAskRegister(subjectId ? { subject_id: subjectId, label: paper?.title } : null);
  const [checks, setChecks] = useState<PaperChecks | null>(null);
  const [count, setCount] = useState(4);
  const [busy, setBusy] = useState<"questions" | "quiz" | "note" | null>(null);
  const [actionError, setActionError] = useState("");
  const [noteId, setNoteId] = useState<string | null>(null);
  // F1 四阶段导读：仅当后端开关开启且该分析可用时显示入口与目录锚点。
  const [guideReady, setGuideReady] = useState(false);
  const source = paper ? paperSourceLink(paper.source_url) : undefined;
  // One in-flight analysis per source, including React StrictMode's effect replay.
  const pending = useRef<{ key: string; promise: Promise<PaperAnalysis> } | null>(null);
  useEffect(() => {
    let active = true;
    const key = JSON.stringify([analysisId, documentId, sourceUrl, retry]);
    if (!analysisId && !documentId && !sourceUrl) {
      return;
    }
    setLoading(true); setError("");
    if (pending.current?.key !== key) {
      pending.current = { key, promise: analysisId ? api.paperAnalysis(analysisId)
        : documentId ? api.analyzePaper({ document_id: documentId }) : api.analyzePaper({ url: sourceUrl! }) };
    }
    void pending.current.promise.then(data => {
      if (!active) return;
      setPaper(data); setSubjectId(data.subject_id ?? "");
      if (!analysisId) navigate(`/papers?analysis=${encodeURIComponent(data.id)}`, { replace: true });
    }).catch((err: unknown) => {
      if (active) setError(err instanceof Error ? err.message : "论文分析失败，请稍后重试。");
    }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [analysisId, documentId, sourceUrl, retry, navigate]);
  useEffect(() => {
    let active = true;
    void api.listSubjects().then(data => { if (active) { setSubjects(data); setSubjectError(""); } })
      .catch(() => { if (active) setSubjectError("学科加载失败，请重试后选择笔记归属。"); });
    return () => { active = false; };
  }, [subjectRetry]);
  async function generate(saveAsQuiz = false) {
    if (!paper || busy) return;
    setBusy(saveAsQuiz ? "quiz" : "questions"); setActionError("");
    try {
      const data = await api.paperChecks(paper.id, count, saveAsQuiz);
      setChecks(data);
      if (data.quiz) setPaper(old => old ? { ...old, quiz_id: data.quiz!.id } : old);
    } catch (err) { setActionError(err instanceof Error ? err.message : "检查题生成失败，请重试。"); }
    finally { setBusy(null); }
  }
  async function saveNote() {
    if (!paper || busy || noteId) return;
    setBusy("note"); setActionError("");
    try {
      const note = await api.text(`论文分析：${paper.title}`, paperNote(paper), ["论文分析"], subjectId || undefined,
        source ? { source_url: source } : {});
      setNoteId(note.id);
    } catch (err) { setActionError(err instanceof Error ? err.message : "笔记保存失败，请重试；解读内容已保留。"); }
    finally { setBusy(null); }
  }
  return <>
    <DomainSubNav label="资料与课程导航" items={MATERIALS_NAV} />
    <PageHeader title="论文研究" description={paper?.title}
      backTo="/library"
      primaryAction={<Button onClick={() => setImportOpen(true)}>导入论文</Button>}
      segments={
        <nav aria-label="论文研究" className="segmented-track text-[13px]">
          <Link aria-current="page" to="/papers" className="inline-flex h-8 items-center rounded-[7px] bg-canvas px-3 font-semibold text-accent shadow-card">分析</Link>
          <Link to="/papers/compare" className="inline-flex h-8 items-center rounded-[7px] px-3 font-medium text-muted transition-colors hover:text-text">对比</Link>
          <button type="button" onClick={() => setPacksOpen(true)} className="inline-flex h-8 items-center rounded-[7px] px-3 font-medium text-muted transition-colors hover:text-text">知识包</button>
        </nav>
      }
      overflowActions={<PaperCompareActions paper={paper} />} />
    {importOpen && <ImportModal mode="arxiv" onClose={() => setImportOpen(false)} onImported={async document => { setImportOpen(false); navigate(`/papers?document_id=${encodeURIComponent(document.id)}`); }} />}
    {packsOpen && <KnowledgePacksModal onClose={closePacks} onInstalled={async () => { closePacks(); }} />}
    {!analysisId && !documentId && !sourceUrl ? <PaperSourceForm
      onAnalyze={url => navigate(`/papers?url=${encodeURIComponent(url)}`)}
      onImport={() => setImportOpen(true)}
    /> : loading ? <div role="status" aria-live="polite"><p className="mb-4 text-sm text-muted">正在解析论文并整理精读内容，通常需要约一分钟，可以先离开去做别的，回来再看。</p><Skeleton rows={4} /></div>
      : error ? <EmptyState title="论文分析失败" description={error}
        action={<div className="flex flex-wrap items-center justify-center gap-2">
          <Button onClick={() => setRetry(n => n + 1)}>重试分析</Button>
          <Link to="/papers" className="button-secondary inline-flex h-9 items-center justify-center rounded-control px-4 text-sm font-medium text-text">换一篇论文</Link>
        </div>} />
      : paper && <div className="space-y-8">
        <div className="space-y-3">
          {source && <a href={source} target="_blank" rel="noreferrer" className="break-all text-sm underline underline-offset-4">查看原文</a>}
          {paper.warnings.map(warning => <p key={warning} className="text-sm text-warning">{warning}</p>)}
          <p className="text-sm text-muted">内容依据原文提取整理，重要数据、公式与结论请以原文为准。</p>
        </div>
        <PaperGuide analysisId={paper.id} onAvailableChange={setGuideReady} />
        <nav aria-label="解读分区" className="flex flex-wrap gap-x-4 gap-y-3 text-sm">
          {[...paperSections, ["glossary", "术语表"], ["key_formulas", "关键公式解释"],
            ...(guideReady ? [["guide", "四阶段导读"] as [string, string]] : []),
            ["checks", "读懂检查"]].map(([key, title]) =>
            <a key={key} href={`#${key}`} className="underline underline-offset-4">{title}</a>)}
        </nav>
        <article className="max-w-3xl space-y-8">
          {paperSections.map(([key, title]) => {
            const value = paper.analysis[key];
            return <section key={key} id={key} className="scroll-mt-8" aria-labelledby={`${key}-title`}>
              <h2 id={`${key}-title`} className="mb-3 text-xl font-semibold">{title}</h2>
              {Array.isArray(value) ? <ul className="list-disc space-y-3 pl-5">{value.map((item, index) => <li key={index}><MarkdownAnswer content={item} /></li>)}</ul>
                : <MarkdownAnswer content={value} />}
            </section>;
          })}
          <section id="glossary" className="scroll-mt-8" aria-labelledby="glossary-title">
            <h2 id="glossary-title" className="mb-3 text-xl font-semibold">术语表</h2>
            <dl className="space-y-4">{paper.analysis.glossary.map((item, index) => <div key={index}>
              <dt className="font-medium">{item.term}</dt><dd><MarkdownAnswer content={item.explanation} /></dd>
            </div>)}</dl>
            {!paper.analysis.glossary.length && <p className="text-muted">原文未提供可解释的术语。</p>}
          </section>
          <section id="key_formulas" className="scroll-mt-8" aria-labelledby="formulas-title">
            <h2 id="formulas-title" className="mb-3 text-xl font-semibold">关键公式解释</h2>
            <div className="space-y-6">{paper.analysis.key_formulas.map((item, index) => <div key={index} className="min-w-0 overflow-x-auto">
              <MarkdownAnswer content={`$$\n${item.formula}\n$$\n\n${item.explanation}`} />
              <p className="mt-2 text-sm">符号说明：{item.variables}</p>
            </div>)}</div>
            {!paper.analysis.key_formulas.length && <p className="text-muted">原文未提供可提取的关键公式。</p>}
          </section>
        </article>
        <section id="checks" className="scroll-mt-8 space-y-4" aria-labelledby="checks-title">
          <h2 id="checks-title" className="text-xl font-semibold">读懂检查</h2>
          <div className="flex flex-wrap items-center gap-3">
            <label className="flex items-center gap-2 text-sm">题目数量<select aria-label="检查题数量" value={count} disabled={!!busy || !!checks || !!paper.quiz_id} onChange={e => setCount(Number(e.target.value))}>
              {[3, 4, 5].map(n => <option key={n} value={n}>{n} 道</option>)}
            </select></label>
            <Button variant="secondary" busy={busy === "questions"} disabled={!!busy || !!checks || !!paper.quiz_id} onClick={() => void generate()}>生成检查题</Button>
            {checks && !paper.quiz_id && <Button busy={busy === "quiz"} disabled={!!busy} onClick={() => void generate(true)}>保存为一次自测</Button>}
            {paper.quiz_id && <Link to={`/quiz?quiz=${encodeURIComponent(paper.quiz_id)}`} className="underline underline-offset-4">进入自测</Link>}
          </div>
          {checks && <ol className="max-w-3xl list-decimal space-y-6 pl-5">{checks.questions.map((item, index) => <li key={index}>
            <MarkdownAnswer content={item.stem} />
            {item.options.map(option => <p key={option.key} className="my-2 text-sm">{option.key}. {option.text}</p>)}
            <details className="mt-3 text-sm"><summary className="cursor-pointer">查看参考答案与依据</summary>
              <p className="my-3">参考答案：{item.answer}</p><MarkdownAnswer content={item.explanation} />
              <blockquote className="mt-3 whitespace-pre-wrap text-muted">原文依据：{item.source_quote}</blockquote>
            </details>
          </li>)}</ol>}
        </section>
        <section className="space-y-4" aria-labelledby="save-title">
          <h2 id="save-title" className="text-xl font-semibold">保存到学科笔记</h2>
          <div className="flex flex-wrap items-center gap-3">
            <label className="flex max-w-full items-center gap-2 text-sm">所属学科<select aria-label="笔记所属学科" value={subjectId} disabled={!!busy || !!noteId || !!subjectError} onChange={e => setSubjectId(e.target.value)}>
              <option value="">未分类</option>{subjects.map(subject => <option key={subject.id} value={subject.id}>{subject.name}</option>)}
            </select></label>
            <Button busy={busy === "note"} disabled={!!busy || !!noteId || !!subjectError} onClick={() => void saveNote()}>{noteId ? "笔记已保存" : "保存笔记"}</Button>
          </div>
          {subjectError && <p role="alert" className="text-sm text-negative">{subjectError} <Button variant="ghost" onClick={() => setSubjectRetry(n => n + 1)}>重试加载学科</Button></p>}
          {noteId && <p role="status" className="text-sm">已保存，标签为“论文分析”，包含原文链接。<Link to={`/library?tag=${encodeURIComponent("论文分析")}`} className="ml-2 underline underline-offset-4">查看笔记</Link></p>}
        </section>
        {actionError && <p role="alert" className="text-negative">{actionError}</p>}
      </div>}
  </>;
}
