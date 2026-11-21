import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { BootstrapMode, CourseBootstrapOut, Document, Subject } from "../api/types";
import { Button } from "./Button";
import { Modal } from "./Modal";
import { useToast } from "./Toast";

const MODE_OPTIONS: { value: BootstrapMode; label: string; desc: string }[] = [
  { value: "outline_only", label: "拍目录 / 报书名", desc: "仅凭教材书名、ISBN 或目录大纲直接生成课程骨架（0 正文即可开课）" },
  { value: "exam_reverse", label: "历年真题反推考纲", desc: "拆解真题题型与高频考点，自动生成按考频排序的复习骨架与盲区提醒" },
  { value: "hybrid", label: "教材 + 真题叠加", desc: "用教材/ISBN 锁定语言与体系边界，再用真题标注各章考频权重" },
];

export function CourseBootstrapModal({
  onClose,
  onCreated,
}: {
  onClose: () => void;
  onCreated: (course: CourseBootstrapOut) => void;
}) {
  const toast = useToast();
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

  function toggleDoc(docId: string) {
    setSelectedDocs((prev) => (prev.includes(docId) ? prev.filter((item) => item !== docId) : [...prev, docId]));
  }

  async function submit() {
    if (mode === "outline_only" && !textbookTitle.trim() && !isbn.trim() && !tocText.trim()) {
      toast("请至少填写教材书名、ISBN 或目录内容");
      return;
    }
    if (mode === "exam_reverse" && !examText.trim() && selectedDocs.length === 0) {
      toast("请粘贴历年真题文本或勾选已上传的真题资料");
      return;
    }
    if (mode === "hybrid" && !tocText.trim() && !textbookTitle.trim() && !examText.trim() && selectedDocs.length === 0) {
      toast("请填写教材信息/目录或真题资料");
      return;
    }

    setSubmitting(true);
    try {
      const created = await api.bootstrapCourse({
        subject_id: subjectId || null,
        mode,
        title: title.trim() || null,
        textbook_title: textbookTitle.trim() || null,
        isbn: isbn.trim() || null,
        toc_text: tocText.trim() || null,
        exam_text: examText.trim() || null,
        document_ids: selectedDocs,
        goal: goal.trim() || null,
      });
      toast("极简冷启动建课成功，已生成先修骨架！", "success");
      onCreated(created);
    } catch (error) {
      toast(error);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Modal title="极简建课（目录 / 历年真题冷启动）" onClose={onClose}>
      <div className="space-y-4 text-sm">
        <div className="grid gap-2 sm:grid-cols-3">
          {MODE_OPTIONS.map((option) => (
            <button
              key={option.value}
              type="button"
              onClick={() => setMode(option.value)}
              className={`rounded-panel border p-3 text-left transition-colors ${
                mode === option.value ? "border-accent bg-surface" : "border-line bg-ground hover:border-control"
              }`}
            >
              <div className="font-medium text-text">{option.label}</div>
              <p className="mt-1 text-xs leading-5 text-muted">{option.desc}</p>
            </button>
          ))}
        </div>

        <div className="grid gap-3 sm:grid-cols-2">
          <label className="block">
            <span className="mb-1 block font-medium">归属学科（可选）</span>
            <select
              value={subjectId}
              onChange={(e) => setSubjectId(e.target.value)}
              className="w-full rounded-control border border-control bg-ground px-3 py-2 text-sm"
            >
              <option value="">不限学科</option>
              {subjects.map((s) => (
                <option key={s.id} value={s.id}>{s.name}</option>
              ))}
            </select>
          </label>
          <label className="block">
            <span className="mb-1 block font-medium">课程名称（可选）</span>
            <input
              type="text"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="如：结构化程序设计（期末冲刺）"
              className="w-full rounded-control border border-control bg-ground px-3 py-2 text-sm"
            />
          </label>
        </div>

        {(mode === "outline_only" || mode === "hybrid") && (
          <>
            <div className="grid gap-3 sm:grid-cols-2">
              <label className="block">
                <span className="mb-1 block font-medium">教材书名</span>
                <input
                  type="text"
                  value={textbookTitle}
                  onChange={(e) => setTextbookTitle(e.target.value)}
                  placeholder="如：C/C++程序设计导论——从计算到编程"
                  className="w-full rounded-control border border-control bg-ground px-3 py-2 text-sm"
                />
              </label>
              <label className="block">
                <span className="mb-1 block font-medium">ISBN（可选）</span>
                <input
                  type="text"
                  value={isbn}
                  onChange={(e) => setIsbn(e.target.value)}
                  placeholder="如：9787302592020"
                  className="w-full rounded-control border border-control bg-ground px-3 py-2 text-sm"
                />
              </label>
            </div>
            <label className="block">
              <span className="mb-1 block font-medium">教材目录文本（可粘贴识图结果）</span>
              <textarea
                rows={4}
                value={tocText}
                onChange={(e) => setTocText(e.target.value)}
                placeholder={"第1章 计算与程序设计概述\n第2章 基本数据类型与表达式\n第3章 分支与循环\n第4章 函数与指针…"}
                className="w-full rounded-control border border-control bg-ground px-3 py-2 text-sm"
              />
            </label>
          </>
        )}

        {(mode === "exam_reverse" || mode === "hybrid") && (
          <>
            {documents.length > 0 && (
              <div>
                <span className="mb-1 block font-medium">勾选资料库中的历年真题（可选）</span>
                <div className="max-h-32 space-y-1 overflow-y-auto rounded-control border border-line bg-surface p-2.5">
                  {documents.map((doc) => (
                    <label key={doc.id} className="flex cursor-pointer items-center gap-2 text-xs">
                      <input
                        type="checkbox"
                        checked={selectedDocs.includes(doc.id)}
                        onChange={() => toggleDoc(doc.id)}
                      />
                      <span className="truncate">{doc.title}</span>
                    </label>
                  ))}
                </div>
              </div>
            )}
            <label className="block">
              <span className="mb-1 block font-medium">或直接粘贴历年真题内容</span>
              <textarea
                rows={4}
                value={examText}
                onChange={(e) => setExamText(e.target.value)}
                placeholder="粘贴几道典型真题/样卷，AI 会自动拆题聚类并生成高频考纲…"
                className="w-full rounded-control border border-control bg-ground px-3 py-2 text-sm"
              />
            </label>
          </>
        )}

        <label className="block">
          <span className="mb-1 block font-medium">学习目标（可选）</span>
          <input
            type="text"
            value={goal}
            onChange={(e) => setGoal(e.target.value)}
            placeholder="例如：期末冲刺 85+，重点攻克指针与结构体编程大题"
            className="w-full rounded-control border border-control bg-ground px-3 py-2 text-sm"
          />
        </label>

        <div className="flex justify-end gap-2 pt-2">
          <Button variant="secondary" onClick={onClose}>取消</Button>
          <Button busy={submitting} onClick={() => void submit()}>生成课程骨架</Button>
        </div>
      </div>
    </Modal>
  );
}
