import { useRef, useState } from "react";
import { api, ocrPreview } from "../api/client";
import type { WritingLevel, WritingReport as Report, WritingTask, WritingType } from "../api/types";
import { imageAccept, imageFileError } from "../utils/imageFiles";
import { Button } from "./Button";
import { useToast } from "./Toast";
import { WritingHistory } from "./WritingHistory";
import { WritingReport, writingTypeNames } from "./WritingReport";

function lengthGuidance(task: WritingTask) {
  if (task.type === "essay") return task.level === "cet6" ? "建议 150–200 词" : "建议 120–180 词";
  return task.type === "translation" ? "完整翻译原文" : "完整翻译单句";
}

export function WritingTab() {
  const toast = useToast();
  const [type, setType] = useState<WritingType>("essay");
  const [level, setLevel] = useState<WritingLevel>("cet4");
  const [mode, setMode] = useState<"ai" | "user">("ai");
  const [topic, setTopic] = useState("");
  const [prompt, setPrompt] = useState("");
  const [direction, setDirection] = useState<WritingTask["direction"]>("zh2en");
  const [task, setTask] = useState<WritingTask | null>(null);
  const [content, setContent] = useState("");
  const [report, setReport] = useState<Report | null>(null);
  const [busy, setBusy] = useState<"generate" | "save" | "ocr" | "submit" | null>(null);
  const operation = useRef(false);
  const [revision, setRevision] = useState(0);
  const imageInput = useRef<HTMLInputElement>(null);
  const history = useRef<HTMLDivElement>(null);
  const selection = useRef<HTMLDivElement>(null);
  const wordCount = content.trim() ? content.trim().split(/\s+/).length : 0;

  async function chooseTask(generate: boolean) {
    if (operation.current) return;
    if (!generate && !prompt.trim()) {
      toast("请输入题面或待翻译原文");
      return;
    }
    operation.current = true;
    setBusy(generate ? "generate" : "save");
    try {
      const next = generate
        ? await api.generateWritingTask({ type, level, ...(topic.trim() ? { topic: topic.trim() } : {}) })
        : await api.createWritingTask({ type, level, prompt: prompt.trim(), ...(type === "essay" ? {} : { direction }) });
      setTask(next);
      setReport(null);
      toast(content.trim() ? "题目已更新，已有作答保留，请核对题目后编辑。" : "题目已就绪，可以开始作答", "success");
    } catch (error) {
      toast(error);
    } finally {
      operation.current = false;
      setBusy(null);
    }
  }

  async function recognize(file: File) {
    if (operation.current) return;
    const error = imageFileError(file);
    if (error) {
      toast(error);
      return;
    }
    operation.current = true;
    setBusy("ocr");
    try {
      const result = await ocrPreview(file);
      if (!result.text.trim()) {
        toast("未识别到文字，请换一张清晰截图");
        return;
      }
      setContent((old) => (old.trim() ? `${old.trimEnd()}\n\n${result.text}` : result.text));
      setReport(null);
      toast("识别文本已填入作答区，请核对后提交", "success");
    } catch (err) {
      toast(err);
    } finally {
      operation.current = false;
      setBusy(null);
    }
  }

  async function submit() {
    if (operation.current) return;
    if (!task) {
      toast("请先生成或保存题目");
      return;
    }
    if (content.trim().length < 20) {
      toast("作答过短，请至少输入 20 个字符后再提交");
      return;
    }
    operation.current = true;
    setBusy("submit");
    try {
      const result = await api.submitWriting({ task_id: task.id, content: content.trim() });
      setReport(result);
      setRevision((old) => old + 1);
      toast("批改完成", "success");
    } catch (error) {
      toast(error);
    } finally {
      operation.current = false;
      setBusy(null);
    }
  }

  function restart() {
    setTask(null);
    setReport(null);
    setContent("");
    setPrompt("");
    selection.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  return (
    <div className="space-y-6">
      <section ref={selection} aria-labelledby="writing-topic-heading" className="rounded-panel border border-line bg-ground p-4">
        <div className="flex flex-wrap items-center gap-2.5">
          <h2 id="writing-topic-heading" className="sr-only">选题</h2>
          <select aria-label="题目类型" disabled={busy !== null} value={type} onChange={(e) => setType(e.target.value as WritingType)} className="h-9 text-sm">
            {Object.entries(writingTypeNames).map(([value, label]) => (
              <option key={value} value={value}>{label}</option>
            ))}
          </select>
          <select aria-label="级别" disabled={busy !== null} value={level} onChange={(e) => setLevel(e.target.value as WritingLevel)} className="h-9 text-sm">
            <option value="cet4">CET-4</option>
            <option value="cet6">CET-6</option>
          </select>
          <div role="group" className="inline-flex rounded-control border border-line bg-surface p-0.5" aria-label="出题方式">
            {([["ai", "AI 出题"], ["user", "自己出题"]] as const).map(([value, label]) => (
              <button
                key={value}
                type="button"
                aria-pressed={mode === value}
                disabled={busy !== null}
                onClick={() => setMode(value)}
                className={`h-8 rounded-[6px] px-3 text-xs font-medium transition-colors ${
                  mode === value ? "bg-ground text-text shadow-sm" : "text-muted hover:text-text"
                }`}
              >
                {label}
              </button>
            ))}
          </div>
          {mode === "ai" && (
            <>
              <input
                aria-label="主题（可选）"
                className="h-9 min-w-[200px] flex-1 text-sm"
                value={topic}
                disabled={busy !== null}
                placeholder="输入主题（可选，如：校园生活、传统文化）"
                onChange={(e) => setTopic(e.target.value)}
              />
              <Button busy={busy === "generate"} disabled={busy !== null} onClick={() => void chooseTask(true)}>
                {busy === "generate" ? "出题中…" : "生成题目"}
              </Button>
            </>
          )}
          {mode === "user" && type !== "essay" && (
            <select aria-label="翻译方向" disabled={busy !== null} value={direction} onChange={(e) => setDirection(e.target.value as WritingTask["direction"])} className="h-9 text-sm">
              <option value="zh2en">中译英</option>
              <option value="en2zh">英译中</option>
            </select>
          )}
        </div>

        {mode === "user" && (
          <div className="mt-3 flex flex-col gap-2 border-t border-line pt-3 sm:flex-row sm:items-end">
            <textarea
              rows={2}
              className="flex-1 text-sm"
              value={prompt}
              disabled={busy !== null}
              onChange={(e) => setPrompt(e.target.value)}
              placeholder="在此粘贴题目或待翻译原文…"
            />
            <Button variant="secondary" busy={busy === "save"} disabled={busy !== null || !prompt.trim()} onClick={() => void chooseTask(false)}>
              {busy === "save" ? "保存中…" : "使用此题"}
            </Button>
          </div>
        )}
      </section>

      <div className="grid gap-5 lg:grid-cols-[minmax(0,380px)_minmax(0,1fr)]">
        <section className="flex flex-col rounded-panel border border-line bg-ground p-4">
          <div className="flex items-center justify-between gap-2 border-b border-line pb-2.5">
            <h3 className="text-sm font-semibold text-text">
              {task ? `${writingTypeNames[task.type]} · ${task.level === "cet6" ? "CET-6" : "CET-4"}` : "当前题面"}
            </h3>
            {task && (
              <div className="flex gap-1.5">
                <Button variant="ghost" onClick={() => {
                  void navigator.clipboard?.writeText(task.prompt).then(() => toast("题目已复制", "success")).catch(() => toast("复制失败"));
                }}>复制</Button>
                <Button variant="secondary" disabled={busy !== null} onClick={() => void chooseTask(true)}>换一题</Button>
              </div>
            )}
          </div>
          {task ? (
            <div className="mt-3 flex-1 space-y-3 text-sm">
              <p className="whitespace-pre-wrap break-words leading-7 text-text">{task.prompt}</p>
              <p className="num text-xs text-muted">要求：{lengthGuidance(task)}</p>
              {task.tips && (
                <div className="rounded-row bg-surface px-3 py-2 text-xs leading-5 text-muted">
                  <span className="font-medium text-text">审题提示：</span>{task.tips}
                </div>
              )}
            </div>
          ) : (
            <div className="flex flex-1 flex-col justify-center py-8 text-sm text-muted">
              <p className="font-medium text-text">尚未选定题目</p>
              <p className="mt-1.5 text-xs leading-6">
                在上方选择类型与级别后点击「生成题目」，或切到「自己出题」粘贴真题题面，即可在右侧开始作答与 AI 批改。
              </p>
            </div>
          )}
        </section>

        <section aria-labelledby="writing-answer-heading" className="rounded-panel border border-line bg-ground p-4">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-2.5">
            <div className="flex items-baseline gap-3">
              <h2 id="writing-answer-heading" className="text-sm font-semibold text-text">作答区</h2>
              <span className="num text-xs text-muted" aria-live="polite">{wordCount} 词 · {content.trim().length} 字符</span>
            </div>
            <Button variant="secondary" busy={busy === "ocr"} disabled={busy !== null} onClick={() => imageInput.current?.click()}>
              {busy === "ocr" ? "识别中…" : "上传截图识别"}
            </Button>
            <input ref={imageInput} type="file" className="hidden" aria-label="上传作答截图" accept={imageAccept} onChange={(e) => { const file = e.target.files?.[0]; e.target.value = ""; if (file) void recognize(file); }} />
          </div>
          <textarea
            rows={11}
            aria-label="作文或译文"
            className="mt-3 w-full text-sm leading-7"
            disabled={busy !== null}
            value={content}
            onChange={(e) => { setContent(e.target.value); setReport(null); }}
            placeholder="在此输入英文作文或译文（支持拍照截图 OCR 追加填入）…"
          />
          <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
            <span role="status" className="num text-xs text-muted">
              {busy === "submit" ? "正在按四六级 15 分制标准批改（约 15–30 秒）…" : "按四六级 15 分制评分并给出逐句修改建议"}
            </span>
            <Button busy={busy === "submit"} disabled={!task || busy !== null} onClick={() => void submit()}>
              {busy === "submit" ? "批改中…" : "提交批改"}
            </Button>
          </div>
        </section>
      </div>

      {report && (
        <section aria-labelledby="writing-report-heading" className="space-y-4">
          <h2 id="writing-report-heading" className="text-base font-semibold">批改报告</h2>
          <WritingReport key={report.id} report={report} />
          <div className="flex gap-3">
            <Button variant="secondary" disabled={busy !== null} onClick={restart}>再写一篇</Button>
            <Button variant="secondary" onClick={() => history.current?.scrollIntoView({ behavior: "smooth", block: "start" })}>查看历史</Button>
          </div>
        </section>
      )}
      <div ref={history}><WritingHistory revision={revision} /></div>
    </div>
  );
}
