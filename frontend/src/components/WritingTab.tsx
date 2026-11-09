import { EmptyState } from "./EmptyState";
import { useRef, useState } from "react";
import { api, ocrPreview } from "../api/client";
import type { WritingLevel, WritingReport as Report, WritingTask, WritingType } from "../api/types";
import { imageAccept, imageFileError } from "../utils/imageFiles";
import { Button } from "./Button";
import { useToast } from "./Toast";
import { WritingHistory } from "./WritingHistory";
import { WritingReport, writingTypeNames } from "./WritingReport";

function lengthGuidance(task: WritingTask) {
  if (task.type === "essay") return task.level === "cet6" ? "建议 150–200 个英文单词；以题面具体要求为准。" : "建议 120–180 个英文单词；以题面具体要求为准。";
  return task.type === "translation" ? "完整翻译原文，准确传达信息；字数以题面要求为准。" : "完整翻译单句，注意语法与用词；字数以题面要求为准。";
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
    if (!generate && !prompt.trim()) { toast("请输入题面或待翻译原文"); return; }
    operation.current = true;
    setBusy(generate ? "generate" : "save");
    try {
      const next = generate
        ? await api.generateWritingTask({ type, level, ...(topic.trim() ? { topic: topic.trim() } : {}) })
        : await api.createWritingTask({ type, level, prompt: prompt.trim(), ...(type === "essay" ? {} : { direction }) });
      setTask(next); setReport(null);
      toast(content.trim() ? "题目已更新，已有作答保留，请核对题目后编辑。" : "题目已就绪，可以开始作答", "success");
    } catch (error) { toast(error); }
    finally { operation.current = false; setBusy(null); }
  }
  async function recognize(file: File) {
    if (operation.current) return;
    const error = imageFileError(file);
    if (error) { toast(error); return; }
    operation.current = true; setBusy("ocr");
    try {
      const result = await ocrPreview(file);
      if (!result.text.trim()) { toast("未识别到文字，请换一张清晰截图"); return; }
      setContent(old => old.trim() ? `${old.trimEnd()}\n\n${result.text}` : result.text);
      setReport(null);
      toast("识别文本已填入作答区。手写体识别率有限，请核对后提交", "success");
    } catch (err) { toast(err); }
    finally { operation.current = false; setBusy(null); }
  }
  async function submit() {
    if (operation.current) return;
    if (!task) { toast("先点 AI 出题，或自己粘贴题目"); return; }
    if (content.trim().length < 20) { toast("作答过短，请至少输入 20 个字符后再提交"); return; }
    operation.current = true; setBusy("submit");
    try {
      const result = await api.submitWriting({ task_id: task.id, content: content.trim() });
      setReport(result); setRevision(old => old + 1);
      toast("批改完成", "success");
    } catch (error) { toast(error); }
    finally { operation.current = false; setBusy(null); }
  }
  function restart() {
    setTask(null); setReport(null); setContent(""); setPrompt("");
    selection.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }
  return <div className="space-y-8">
    <section ref={selection} aria-labelledby="writing-topic-heading" className="space-y-4 rounded-panel border border-line bg-white p-5 sm:p-6">
      <h2 id="writing-topic-heading" className="text-lg font-semibold">选题</h2>
      <fieldset disabled={busy !== null} className="flex flex-wrap gap-4">
        <label className="space-y-1 text-sm"><span className="block text-muted">题目类型</span><select value={type} onChange={event => setType(event.target.value as WritingType)}>{Object.entries(writingTypeNames).map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></label>
        <label className="space-y-1 text-sm"><span className="block text-muted">级别</span><select value={level} onChange={event => setLevel(event.target.value as WritingLevel)}><option value="cet4">CET-4</option><option value="cet6">CET-6</option></select></label>
      </fieldset>
      <div role="group" className="inline-flex max-w-full rounded-control bg-surface p-1" aria-label="出题方式">
        {([['ai', 'AI 出题'], ['user', '自己出题']] as const).map(([value, label]) => <button key={value} type="button" aria-pressed={mode === value} disabled={busy !== null} onClick={() => setMode(value)} className={`min-h-11 rounded-control border px-4 text-sm font-medium text-ink transition-[background-color,border-color] duration-150 disabled:cursor-not-allowed disabled:opacity-50 ${mode === value ? "border-control bg-ground" : "border-transparent"}`}>{label}</button>)}
      </div>
      {mode === "ai" ? <div className="flex flex-wrap items-end gap-3"><label className="w-full min-w-0 text-sm sm:w-auto sm:flex-1"><span className="mb-1 block text-muted">主题（可选）</span><input className="w-full" value={topic} disabled={busy !== null} placeholder="例如：校园生活、传统文化" onChange={event => setTopic(event.target.value)} /></label><Button busy={busy === "generate"} disabled={busy !== null} onClick={() => void chooseTask(true)}>{busy === "generate" ? "正在出题…" : "生成题目"}</Button><span className="num text-[13px] text-muted">通常约 10 秒</span></div> : <div className="space-y-3"><label className="block text-sm"><span className="mb-1 block text-muted">题面 / 待翻译原文</span><textarea rows={4} className="w-full" value={prompt} disabled={busy !== null} onChange={event => setPrompt(event.target.value)} placeholder="粘贴题目或待翻译原文" /></label>{type !== "essay" && <label className="flex items-center gap-2 text-sm">翻译方向<select disabled={busy !== null} value={direction} onChange={event => setDirection(event.target.value as WritingTask["direction"])}><option value="zh2en">中译英</option><option value="en2zh">英译中</option></select></label>}<Button variant="secondary" busy={busy === "save"} disabled={busy !== null || !prompt.trim()} onClick={() => void chooseTask(false)}>{busy === "save" ? "正在保存…" : "保存为题目"}</Button></div>}
      {task ? <div className="space-y-3 rounded-lg bg-canvas p-4"><div className="flex flex-wrap items-center justify-between gap-2"><h3 className="text-sm font-semibold">当前题目 · {writingTypeNames[task.type]} · {task.level === "cet6" ? "CET-6" : "CET-4"}{task.type !== "essay" && ` · ${task.direction === "en2zh" ? "英译中" : "中译英"}`}</h3><div className="flex gap-2"><Button variant="secondary" onClick={() => { void navigator.clipboard?.writeText(task.prompt).then(() => toast("题目已复制", "success")).catch(() => toast("复制失败，请手动选中题目复制")); if (!navigator.clipboard) toast("浏览器不支持复制，请手动选中题目复制"); }}>复制题目</Button><Button variant="secondary" disabled={busy !== null} onClick={() => void chooseTask(true)}>换一题</Button></div></div><p className="whitespace-pre-wrap break-words text-sm leading-7">{task.prompt}</p><p className="num text-[13px] text-muted">字数要求：{lengthGuidance(task)}</p>{task.tips && <p className="whitespace-pre-wrap text-sm text-muted">提示：{task.tips}</p>}</div> : <EmptyState title="先点 AI 出题，或自己粘贴题目" action={<Button busy={busy === "generate"} disabled={busy !== null} onClick={() => void chooseTask(true)}>生成练习题</Button>} />}
    </section>
    <section aria-labelledby="writing-answer-heading" className="space-y-4 rounded-panel border border-line bg-white p-5 sm:p-6">
      <div className="flex flex-wrap items-center justify-between gap-3"><h2 id="writing-answer-heading" className="text-lg font-semibold">作答</h2><Button variant="secondary" busy={busy === "ocr"} disabled={busy !== null} onClick={() => imageInput.current?.click()}>{busy === "ocr" ? "正在识别…" : "上传截图识别"}</Button><input ref={imageInput} type="file" className="hidden" aria-label="上传作答截图" accept={imageAccept} onChange={event => { const file = event.target.files?.[0]; event.target.value = ""; if (file) void recognize(file); }} /></div>
      <p className="num text-[13px] text-muted">手写体识别率有限，请核对后提交。已有作答时，识别文本追加到末尾。</p>
      <label className="block"><span className="sr-only">作文或译文</span><textarea rows={12} className="w-full leading-7" disabled={busy !== null} value={content} onChange={event => { setContent(event.target.value); setReport(null); }} placeholder="在此输入作文或译文，也可以上传截图识别后编辑…" /></label>
      <p className="num text-right text-[13px] text-muted" aria-live="polite">字数统计：{wordCount} 词（按空格分词） · {content.trim().length} 字符</p>
      <div className="flex flex-wrap items-center gap-3"><Button variant="secondary" busy={busy === "submit"} disabled={!task || busy !== null} onClick={() => void submit()}>{busy === "submit" ? "正在按四六级标准批改…" : "提交批改"}</Button><span role="status" className="num text-[13px] text-muted">{busy === "submit" ? "通常需要 15–30 秒，请稍候" : "按四六级 15 分制评分"}</span></div>
    </section>
    {report && <section aria-labelledby="writing-report-heading" className="space-y-4"><h2 id="writing-report-heading" className="text-lg font-semibold">批改报告</h2><WritingReport key={report.id} report={report} /><div className="flex gap-3"><Button variant="secondary" disabled={busy !== null} onClick={restart}>再写一篇</Button><Button variant="secondary" onClick={() => history.current?.scrollIntoView({ behavior: "smooth", block: "start" })}>查看历史</Button></div></section>}
    <div ref={history}><WritingHistory revision={revision} /></div>
  </div>;
}
