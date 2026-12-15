import { verdictLabel } from "../utils/trueFalse";
import { useId, useState } from "react";
import { api, documentRawUrl } from "../api/client";
import type { QuizResult } from "../api/types";
import { Badge } from "./Badge";
import { Button } from "./Button";
import { MarkdownAnswer } from "./MarkdownAnswer";

export function AnswerComparison({ quizId, item, canCorrect, isTrueFalse }: {
  quizId: string;
  item: QuizResult["results"][number];
  canCorrect: boolean;
  isTrueFalse: boolean;
}) {
  const formId = useId();
  const [correction, setCorrection] = useState<Partial<typeof item> | null>(null);
  const [editing, setEditing] = useState(false);
  const [answer, setAnswer] = useState("");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const reference = { ...item, ...correction };
  const citations = reference.reference_citations ?? [];
  const source = reference.answer_source ?? "none";
  const referenceAnswer = reference.reference_answer ?? item.correct_answer;
  const display = (text: string) => isTrueFalse ? verdictLabel(text) : text;
  const pending = item.grading_status === "pending";
  const sourceLabel = !reference.answer_source ? "历史内置答案，待核对" : { official: "官方答案", ai: "AI 推导，仅供参考", user: "已采用你的纠正", builtin: "题目内置答案", none: "未经官方答案核对" }[source];

  async function save() {
    setBusy(true);
    setError("");
    try {
      setCorrection(await api.correctQuizAnswer(quizId, item.question_id, answer.trim(), reason.trim() || undefined));
      setEditing(false);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "纠正保存失败，请重试。");
    } finally {
      setBusy(false);
    }
  }

  return (
    <details open className="mt-4 min-w-0 border-t border-line pt-3 text-sm">
      <summary className="cursor-pointer font-medium">答案对照</summary>
      <div className="mt-3 space-y-3 break-words">
        <Badge tone={source === "ai" || source === "none" ? "warning" : "neutral"}>{sourceLabel}</Badge>
        <div>
          <p className="mb-1 text-muted">参考答案</p>
          <MarkdownAnswer content={display(referenceAnswer || "") || "暂无可靠参考答案，需人工核对。"} citations={citations} />
          {citations.map(citation => {
            const page = /p\.(\d+)/.exec(citation.locator ?? "")?.[1];
            return <a key={citation.index} className="mt-1 inline-block text-accent underline underline-offset-4" href={`${documentRawUrl(citation.document_id)}${page ? `#page=${page}` : ""}`} target="_blank" rel="noreferrer">打开 [{citation.index}] 原文{page ? `第 ${page} 页` : ""}</a>;
          })}
        </div>
        {!!reference.reference_steps?.length && <details>
          <summary className="cursor-pointer text-accent">推导与自我验算</summary>
          <ol className="mt-2 list-decimal space-y-2 pl-5">
            {reference.reference_steps.map((step, index) => <li key={index}><MarkdownAnswer content={step} /></li>)}
          </ol>
        </details>}
        <div>
          <p className="mb-1 text-muted">我的作答</p>
          <MarkdownAnswer content={display(item.my_answer || "") || "未作答"} />
        </div>
        <p className="text-muted">{correction ? "纠正已保存，后续同题干判分会采用此答案。本次得分保留提交时的记录。" : pending ? "本题待人工判分，未计入总分。" : item.correct ? "本次判分通过。" : "本次作答与判分依据存在差异，请对照解析检查条件和步骤。"}</p>
        {!correction && <div>
          <p className="num mb-1 text-muted">{pending ? "待人工判分" : `本题得分 ${item.score} / 100`}</p>
          {!pending && !item.correct && <p className="mb-1 font-medium">错因与解析</p>}
          <MarkdownAnswer content={item.explanation} />
        </div>}
        {!!reference.reference_warnings?.length && <ul className="list-disc space-y-1 pl-5 text-muted">
          {reference.reference_warnings.map(warning => <li key={warning}>{warning}</li>)}
        </ul>}
        {item.source_quote && <details>
          <summary className="cursor-pointer text-muted">题目来源片段</summary>
          <blockquote className="mt-2 whitespace-pre-wrap text-muted">{item.source_quote}</blockquote>
        </details>}
        {canCorrect && !editing && <Button variant="secondary" onClick={() => { setAnswer(referenceAnswer ?? ""); setEditing(true); }}>纠正答案</Button>}
        {editing && <form className="space-y-3" onSubmit={event => { event.preventDefault(); void save(); }}>
          <div>
            <label htmlFor={`${formId}-answer`} className="mb-1 block">正确答案</label>
            <textarea id={`${formId}-answer`} className="min-h-28 w-full" required maxLength={20000} value={answer} disabled={busy} onChange={event => setAnswer(event.target.value)} />
          </div>
          <div>
            <label htmlFor={`${formId}-reason`} className="mb-1 block">纠正原因（可选）</label>
            <textarea id={`${formId}-reason`} className="w-full" maxLength={2000} value={reason} disabled={busy} onChange={event => setReason(event.target.value)} />
          </div>
          {error && <p role="alert" className="text-negative">{error}</p>}
          <div className="flex flex-wrap gap-2">
            <Button type="submit" busy={busy} disabled={!answer.trim()}>保存纠正</Button>
            <Button variant="secondary" disabled={busy} onClick={() => setEditing(false)}>取消</Button>
          </div>
        </form>}
      </div>
    </details>
  );
}
