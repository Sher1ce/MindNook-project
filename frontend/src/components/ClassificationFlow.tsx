import { useState } from "react";
import { api } from "../api/client";
import type { Classification, ClassificationResponse, ClassificationSelection } from "../api/types";
import { ClassifyConfirm, emptyCandidates } from "./ClassifyConfirm";
import { ClassifyResult } from "./ClassifyResult";
import { useToast } from "./Toast";
import { Button } from "./Button";

export function ClassificationFlow({ response, recordId, kind, automatic, canConfirm = true, onResolved, onUpdated }: {
  response: ClassificationResponse;
  recordId: string;
  kind: "document" | "question";
  automatic?: boolean;
  canConfirm?: boolean;
  onResolved?: () => void;
  onUpdated?: () => void | Promise<void>;
}) {
  const toast = useToast();
  const initial = response.classification;
  const needsConfirmation = response.needs_confirmation || initial?.needs_confirmation;
  const [editing, setEditing] = useState(!!needsConfirmation);
  const [classification, setClassification] = useState<Classification | null>(initial && !needsConfirmation && initial.auto ? initial : null);
  async function confirm(value: ClassificationSelection) {
    const body = { subject_id: value.subject_id, chapter_id: value.chapter_id, knowledge_point_ids: value.knowledge_point_ids };
    if (kind === "document") await api.updateDocument(recordId, body);
    else await api.updateQuestion(recordId, body);
    const next = { ...value, auto: false };
    setClassification(next);
    setEditing(false);
    onResolved?.();
    // A refresh failure must not make a successful PATCH appear to have failed.
    try {
      const subjects = value.subject_id ? await api.listSubjects() : [];
      const chapters = value.chapter_id ? await api.listChapters(value.subject_id ?? undefined) : [];
      const named = { ...next, subject_name: subjects.find((s) => s.id === value.subject_id)?.name, chapter_name: chapters.find((c) => c.id === value.chapter_id)?.name };
      setClassification(named);
      toast(`已归类到 ${[named.subject_name, named.chapter_name].filter(Boolean).join(" · ") || "未分类"}`, "success");
    } catch (error) { toast(error); }
    try { await onUpdated?.(); } catch (error) { toast(error); }
  }
  if (!initial && !needsConfirmation) return null;
  return <>
    {classification && <ClassifyResult classification={classification} automatic={automatic && classification.auto} onEdit={() => setEditing(true)} />}
    {!classification && needsConfirmation && <div className="mb-4 flex items-center justify-between rounded-lg badge-warning p-3 text-sm text-warning"><span>内容已保存，分类待确认</span><Button variant="secondary" onClick={() => setEditing(true)}>选择分类</Button></div>}
    {editing && canConfirm && <ClassifyConfirm candidates={initial?.candidates ?? response.candidates ?? emptyCandidates} initial={classification ?? initial ?? undefined} onConfirm={confirm} onCancel={() => { setEditing(false); onResolved?.(); }} />}
  </>;
}
