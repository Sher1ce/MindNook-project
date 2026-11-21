import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { Document } from "../api/types";
import { Button } from "./Button";
import { Modal } from "./Modal";
import { useToast } from "./Toast";

export function LessonAttachMaterialModal({
  courseId,
  lessonId,
  subjectId,
  onClose,
  onAttached,
}: {
  courseId: string;
  lessonId: string;
  subjectId?: string | null;
  onClose: () => void;
  onAttached: () => void;
}) {
  const toast = useToast();
  const [docs, setDocs] = useState<Document[]>([]);
  const [selected, setSelected] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    let live = true;
    void api.documents(subjectId || undefined)
      .then((list) => {
        if (live) setDocs(list);
      })
      .catch((error) => {
        if (live) toast(error);
      })
      .finally(() => {
        if (live) setLoading(false);
      });
    return () => {
      live = false;
    };
  }, [subjectId, toast]);

  function toggle(docId: string) {
    setSelected((prev) => (prev.includes(docId) ? prev.filter((item) => item !== docId) : [...prev, docId]));
  }

  async function submit() {
    if (selected.length === 0) {
      toast("请至少选择一份资料");
      return;
    }
    setSubmitting(true);
    try {
      await api.attachLessonMaterial(courseId, lessonId, selected);
      toast("已为本节挂载原文资料，升级为精讲模式！", "success");
      onAttached();
    } catch (error) {
      toast(error);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Modal title="随学随拍：为本节补齐原文资料" onClose={onClose}>
      <div className="space-y-4 text-sm">
        <p className="text-xs leading-5 text-muted">
          选择已上传（或刚拍照识别入库）的教材书页、PPT 或作业题，将其挂载到本小节，系统会自动将该节从“大纲推演”升级为“原文精讲”。
        </p>
        {loading ? (
          <p className="text-xs text-muted">正在加载资料列表…</p>
        ) : docs.length === 0 ? (
          <p className="rounded-control border border-line bg-surface p-3 text-xs text-muted">
            当前学科下暂无可选资料，请先在资料库或识图工具中上传本节书页或习题图片。
          </p>
        ) : (
          <div className="max-h-56 space-y-1.5 overflow-y-auto rounded-control border border-line bg-surface p-3">
            {docs.map((doc) => (
              <label key={doc.id} className="flex cursor-pointer items-center gap-2 text-xs">
                <input
                  type="checkbox"
                  checked={selected.includes(doc.id)}
                  onChange={() => toggle(doc.id)}
                />
                <span className="truncate font-medium text-text">{doc.title}</span>
              </label>
            ))}
          </div>
        )}
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>取消</Button>
          <Button busy={submitting} disabled={docs.length === 0} onClick={() => void submit()}>
            挂载并升级本节
          </Button>
        </div>
      </div>
    </Modal>
  );
}
