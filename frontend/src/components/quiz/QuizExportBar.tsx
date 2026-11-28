import { useEffect, useState } from "react";
import { api, downloadBlob, examApi, onExamAnswersRevealed, type QuizExportFormat } from "../../api/client";
import type { Quiz } from "../../api/types";
import { Button } from "../Button";
import { Card } from "../Card";
import { useToast } from "../Toast";

function showPrintableQuiz(preview: Window, html: string, title: string) {
  const doc = preview.document;
  doc.title = title;
  doc.body.style.margin = "0";
  const frame = doc.createElement("iframe");
  frame.title = title;
  frame.style.cssText = "display:block;width:100%;height:100vh;border:0";
  frame.setAttribute("sandbox", "allow-same-origin allow-modals");
  const policy = "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'";
  frame.srcdoc = `<!doctype html><meta http-equiv="Content-Security-Policy" content="${policy}">${html.replace(/^<!doctype html>/i, "")}`;
  frame.addEventListener("load", () => frame.contentWindow?.print(), { once: true });
  doc.body.replaceChildren(frame);
}

export function QuizExportBar({ quiz, busy, hasResult, checking, needsExamAccess, running }: {
  quiz: Quiz; busy: boolean; hasResult: boolean; checking: boolean; needsExamAccess: boolean; running: boolean;
}) {
  const toast = useToast();
  const [includeAnswers, setIncludeAnswers] = useState(false);
  const [operation, setOperation] = useState<QuizExportFormat | "save" | null>(null);
  const [examRevealed, setExamRevealed] = useState(false);
  const [accessRefresh, setAccessRefresh] = useState(0);
  const canIncludeAnswers = !running && !checking && (needsExamAccess ? examRevealed : hasResult);
  useEffect(() => onExamAnswersRevealed((quizId) => {
    if (quizId === quiz.id) setAccessRefresh((value) => value + 1);
  }), [quiz.id]);
  useEffect(() => {
    setExamRevealed(false);
    setIncludeAnswers(false);
    if (!needsExamAccess || running || checking) return;
    let active = true;
    void examApi.currentExam(quiz.id).then((progress) => {
      if (active) setExamRevealed(progress?.status === "submitted" && Boolean(progress.revealed_at));
    }).catch((error) => { if (active) toast(error); });
    return () => { active = false; };
  }, [accessRefresh, needsExamAccess, running, checking, quiz.id, toast]);

  async function run(action: QuizExportFormat | "save") {
    const withAnswers = canIncludeAnswers && includeAnswers;
    const preview = action === "html" ? window.open("", "_blank") : null;
    if (action === "html" && !preview) {
      toast("打印窗口被拦截，请允许本站打开弹窗后重试。");
      return;
    }
    if (preview) preview.opener = null;
    setOperation(action);
    try {
      if (preview) preview.document.body.textContent = "正在准备打印视图…";
      if (action === "save") {
        const saved = await api.saveQuizToWorkspace(quiz.id, { format: "docx", include_answers: withAnswers });
        toast(`已保存至工作区：${saved.path}`, "success");
      } else {
        const file = await api.exportQuizBlob(quiz.id, action, withAnswers);
        if (preview) {
          const html = await file.blob.text();
          if (!preview.closed) showPrintableQuiz(preview, html, quiz.title);
        } else {
          downloadBlob(file);
        }
      }
    } catch (error) {
      preview?.close();
      toast(error);
    } finally {
      setOperation(null);
    }
  }

  const actions = { docx: "导出 Word (.docx)", html: "打印 / 导出 PDF", md: "导出 Markdown", save: "保存到工作区" };
  const disabled = busy || operation !== null;
  return (
    <Card className="mb-5 space-y-3 print:hidden">
      <h2 className="break-words font-semibold">{quiz.title}</h2>
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={includeAnswers && canIncludeAnswers} disabled={disabled || !canIncludeAnswers}
            onChange={(event) => setIncludeAnswers(event.target.checked)} />
          附带答案与解析
        </label>
        {!canIncludeAnswers && <span className="text-sm text-muted">
          {needsExamAccess && !running ? "交卷并查看答案后可导出含答案版" : "提交后可导出含答案版"}
        </span>}
      </div>
      <div role="group" aria-label="试卷导出" className="flex flex-wrap gap-2">
        {(Object.keys(actions) as (keyof typeof actions)[]).map((value) => (
          <Button key={value} variant="secondary" disabled={disabled} busy={operation === value}
            onClick={() => void run(value)}>{actions[value]}</Button>
        ))}
      </div>
    </Card>
  );
}
