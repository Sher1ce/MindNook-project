import { useEffect, useState } from "react";
import { api } from "../api/client";
import type { Classification } from "../api/types";
import { Button } from "./Button";

export function ClassifyResult({ classification, onEdit, automatic = false }: { classification: Classification; onEdit: () => void; automatic?: boolean }) {
  const [names, setNames] = useState({ subject: "", chapter: "" });
  useEffect(() => {
    let active = true;
    void Promise.all([classification.subject_id && !classification.subject_name ? api.listSubjects() : Promise.resolve([]), classification.chapter_id && !classification.chapter_name ? api.listChapters(classification.subject_id ?? undefined) : Promise.resolve([])]).then(([subjects, chapters]) => {
      if (active) setNames({ subject: subjects.find((s) => s.id === classification.subject_id)?.name ?? "", chapter: chapters.find((c) => c.id === classification.chapter_id)?.name ?? "" });
    }).catch(() => {});
    return () => { active = false; };
  }, [classification]);
  return <div role="status" className="mb-4 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800"><span>{automatic ? "已自动归到" : "已归到"} {[classification.subject_name || names.subject, classification.chapter_name || names.chapter].filter(Boolean).join(" · ") || (classification.subject_id ? "所选学科" : "未分类")}</span><Button variant="secondary" onClick={onEdit}>修改</Button></div>;
}
