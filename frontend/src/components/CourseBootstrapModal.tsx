import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { BootstrapMode, CourseBootstrapOut, Document, Subject } from "../api/types";
import { isUsableDocument } from "../utils/courseWizard";
import { Button } from "./Button";
import { Modal } from "./Modal";
import { motion, useReducedMotion } from "motion/react";
import { uiSpring } from "./chat/motion";
import { useToast } from "./Toast";

const MODE_OPTIONS: { value: BootstrapMode; label: string; desc: string }[] = [
  { value: "outline_only", label: "主题 / 目录", desc: "用学习主题、目标或教材目录搭出课程骨架，资料可选。" },
  { value: "exam_reverse", label: "真题反推", desc: "拆解真题题型与高频考点，按考频排序生成复习骨架，并提示盲区。" },
  { value: "hybrid", label: "教材 + 真题", desc: "用教材 / ISBN 锁定知识体系边界，再用真题标注各章考频权重。" },
];

const SAMPLE_TOC = "第1章 绪论\n第2章 基本数据类型与表达式\n第3章 分支与循环\n第4章 函数\n第5章 数组与指针";
const TOC_MAX = 12000;
const EXAM_MAX = 20000;
const label = "mb-1.5 block text-[13px] font-medium text-text";

export function CourseBootstrapModal({
  onClose,
  onCreated,
}: {
  onClose: () => void;
  onCreated: (course: CourseBootstrapOut) => void;
}) {
  const toast = useToast();
  const reduceMotion = useReducedMotion();
  const [mode, setMode] = useState<BootstrapMode>("outline_only");
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [documents, setDocuments] = useState<Document[]>([]);
  const [subjectId, setSubjectId] = useState("");
  const [title, setTitle] = useState("");
  const [textbookTitle, setTextbookTitle] = useState("");
  const [isbn, setIsbn] = useState("");
  const [tocText, setTocText] = useState("");
  const [examText, setExamText] = useState("");
  const [selectedDocs, setSelectedDocs] = useState<string[]>([]);
  const [goal, setGoal] = useState("");
  const [formError, setFormError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    let live = true;
    void Promise.all([api.listSubjects().catch(() => []), api.documents().catch(() => [])]).then(([subs, docs]) => {
      if (!live) return;
      setSubjects(subs);
      setDocuments(docs);
    });
    return () => {
      live = false;
    };
  }, []);

  const showBook = mode === "outline_only" || mode === "hybrid";
  const showExam = mode === "exam_reverse" || mode === "hybrid";
  const usableDocs = documents.filter(isUsableDocument);
  const active = MODE_OPTIONS.find((option) => option.value === mode)!;

  function changeMode(next: BootstrapMode) {
    setMode(next);
    setFormError("");
  }

  function toggleDoc(docId: string) {
    setSelectedDocs((prev) => (prev.includes(docId) ? prev.filter((item) => item !== docId) : [...prev, docId]));
  }

  async function submit() {
    const hasBook = Boolean(textbookTitle.trim() || isbn.trim() || tocText.trim());
    const hasExam = Boolean(examText.trim() || selectedDocs.length);
    const problem = mode === "outline_only" && !title.trim() && !goal.trim() && !hasBook ? "填写课程名称、学习目标或教材信息中的任意一项即可。"
      : mode === "exam_reverse" && !hasExam ? "粘贴几道历年真题，或勾选资料库中的真题资料。"
      : mode === "hybrid" && !hasBook ? "还缺教材信息：填写书名、ISBN 或目录任意一项。"
      : mode === "hybrid" && !hasExam ? "还缺真题：粘贴真题文本，或勾选资料库中的真题资料。"
      : "";
    setFormError(problem);
    if (problem) return;

    setSubmitting(true);
    try {
      const created = await api.bootstrapCourse({
        subject_id: subjectId || null,
        mode,
        title: title.trim() || null,
        textbook_title: showBook ? textbookTitle.trim() || null : null,
        isbn: showBook ? isbn.trim() || null : null,
        toc_text: showBook ? tocText.trim() || null : null,
        exam_text: showExam ? examText.trim() || null : null,
        document_ids: showExam ? selectedDocs : [],
        goal: goal.trim() || (mode === "outline_only" && !hasBook ? title.trim() : null),
      });
      toast("课程骨架已生成，可以开始补充资料和课时。", "success");
      onCreated(created);
    } catch (error) {
      toast(error);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Modal title="极简建课" onClose={onClose}>
      <motion.div initial={{ opacity: 0, y: reduceMotion ? 0 : 4 }} animate={{ opacity: 1, y: 0 }}
        transition={uiSpring} className="space-y-5 text-sm">
        <div>
          <div role="radiogroup" aria-label="建课方式" className="inline-flex max-w-full flex-wrap rounded-control bg-surface p-0.5 text-[13px]">
            {MODE_OPTIONS.map((option) => (
              <button
                key={option.value}
                type="button"
                role="radio"
                aria-checked={mode === option.value}
                onClick={() => changeMode(option.value)}
                className={`min-h-8 rounded-control px-3 transition-[background-color,color] duration-150 ${mode === option.value ? "bg-ground font-medium text-text shadow-card" : "text-muted hover:text-text"}`}
              >
                {option.label}
              </button>
            ))}
          </div>
          <p className="mt-2 text-[13px] leading-5 text-muted">{active.desc}只生成章节骨架与先修关系，AI 调用通常在 1–2 分钟内完成。</p>
        </div>

        <div className="grid gap-3 sm:grid-cols-2">
          <label className="block">
            <span className={label}>课程名称 <span className="font-normal text-muted">（可选）</span></span>
            <input type="text" maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} placeholder="如：结构化程序设计（期末冲刺）" className="w-full" />
          </label>
          <label className="block">
            <span className={label}>归属学科 <span className="font-normal text-muted">（可选）</span></span>
            <select value={subjectId} onChange={(e) => setSubjectId(e.target.value)} className="w-full">
              <option value="">不限学科</option>
              {subjects.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
            </select>
          </label>
        </div>

        {showBook && (
          <div className="space-y-3">
            <div className="grid gap-3 sm:grid-cols-2">
              <label className="block">
                <span className={label}>教材书名</span>
                <input type="text" maxLength={200} value={textbookTitle} onChange={(e) => setTextbookTitle(e.target.value)} placeholder="如：C/C++程序设计导论" className="w-full" />
              </label>
              <label className="block">
                <span className={label}>ISBN <span className="font-normal text-muted">（可选）</span></span>
                <input type="text" inputMode="numeric" maxLength={40} value={isbn} onChange={(e) => setIsbn(e.target.value)} placeholder="如：9787302592020" className="w-full" />
              </label>
            </div>
            <label className="block">
              <span className="flex items-baseline justify-between gap-3">
                <span className={label}>教材目录 <span className="font-normal text-muted">（可粘贴识图结果）</span></span>
                {!tocText && <button type="button" onClick={() => setTocText(SAMPLE_TOC)} className="mb-1.5 text-[13px] text-accent">填入示例</button>}
              </span>
              <textarea rows={4} maxLength={TOC_MAX} value={tocText} onChange={(e) => setTocText(e.target.value)} placeholder={"每行一章，例如：\n第1章 绪论\n第2章 基本数据类型"} className="w-full" />
              <span className="mt-1 block text-[13px] text-muted">手机拍的目录可先到<Link to="/ocr" className="mx-0.5 text-accent underline underline-offset-2">识图</Link>转成文字再粘贴过来。</span>
            </label>
          </div>
        )}

        {showExam && (
          <div className="space-y-3">
            {usableDocs.length > 0 ? (
              <fieldset>
                <legend className={label}>资料库中的真题 <span className="font-normal text-muted">（可多选，已选 {selectedDocs.length}）</span></legend>
                <div className="-mx-1 max-h-36 overflow-y-auto px-1">
                  {usableDocs.map((doc) => (
                    <label key={doc.id} className={`flex cursor-pointer items-center gap-2.5 rounded-row px-2 py-2 text-[13px] transition-colors hover:bg-surface ${selectedDocs.includes(doc.id) ? "bg-surface" : ""}`}>
                      <input type="checkbox" checked={selectedDocs.includes(doc.id)} onChange={() => toggleDoc(doc.id)} />
                      <span className="truncate" title={doc.title}>{doc.title}</span>
                    </label>
                  ))}
                </div>
              </fieldset>
            ) : (
              <p className="text-[13px] text-muted">资料库里还没有可用资料。可以直接粘贴真题文本，或先去<Link to="/library" className="mx-0.5 text-accent underline underline-offset-2">资料库</Link>上传真题。</p>
            )}
            <label className="block">
              <span className={label}>粘贴历年真题 <span className="font-normal text-muted">（几道典型题或整份样卷）</span></span>
              <textarea rows={4} maxLength={EXAM_MAX} value={examText} onChange={(e) => setExamText(e.target.value)} placeholder="粘贴后会自动拆题、聚类，并统计各考点的出现频率。" className="w-full" />
              {examText.length > EXAM_MAX * 0.8 && <span className="num mt-1 block text-right text-[13px] text-muted">{examText.length}/{EXAM_MAX}</span>}
            </label>
          </div>
        )}

        <label className="block">
          <span className={label}>学习目标 <span className="font-normal text-muted">（可选）</span></span>
          <input type="text" maxLength={500} value={goal} onChange={(e) => setGoal(e.target.value)} placeholder="例如：期末冲刺 85+，重点攻克指针与结构体大题" className="w-full" />
        </label>

        <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
          <p role="alert" className="min-w-0 flex-1 text-[13px] text-negative">{formError}</p>
          <div className="flex gap-2">
            <Button variant="secondary" onClick={onClose}>取消</Button>
            <Button busy={submitting} onClick={() => void submit()}>生成课程骨架</Button>
          </div>
        </div>
      </motion.div>
    </Modal>
  );
}
