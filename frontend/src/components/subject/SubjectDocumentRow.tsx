// Domain: assets — subject document presentation and guarded maintenance actions.
import { useState } from "react";
import { api } from "../../api/client";
import type { Document, DocumentDetail } from "../../api/types";
import { ActionMenu } from "../ActionMenu";
import { Badge } from "../Badge";
import { Button } from "../Button";
import { ClassifyConfirm, emptyCandidates } from "../ClassifyConfirm";
import { useToast } from "../Toast";

type Props = {
  document: Document;
  busy: boolean;
  perform: (label: string, action: () => Promise<void>) => Promise<void>;
  onPreview: (document: DocumentDetail) => void;
};

export function SubjectDocumentRow({ document, busy, perform, onPreview }: Props) {
  const [moving, setMoving] = useState(false);
  const toast = useToast();
  const maintenanceDisabled = busy || document.status === "processing";
  const run = (label: string, action: () => Promise<void>) => void perform(label, action);
  return <li className="flex min-w-0 flex-col gap-4 p-4 sm:flex-row sm:items-center sm:justify-between">
    <div className="min-w-0">
      <h3 className="break-words text-base font-medium">{document.title}</h3>
      <div className="mt-2 flex flex-wrap items-center gap-2 text-sm text-muted">
        <Badge tone={document.status === "failed" ? "negative" : document.status === "ready" ? "positive" : "warning"}>
          {document.status === "ready" ? "已就绪" : document.status === "failed" ? "解析失败" : "解析中"}
        </Badge>
        <span>{document.source_type.toUpperCase()} · {document.chunk_count} 个片段</span>
      </div>
      {document.error && <p className="mt-2 break-words text-sm text-negative">{document.error}</p>}
    </div>
    <div className="flex shrink-0 items-center gap-2">
      <Button className="min-h-11 !px-3" variant="secondary" disabled={busy}
        onClick={() => run("正在加载资料…", async () => onPreview(await api.document(document.id)))}>查看</Button>
      <ActionMenu label={`资料「${document.title}」的更多操作`}>
        <Button variant="ghost" disabled={maintenanceDisabled} onClick={() => {
          const title = window.prompt("资料新名称", document.title)?.trim();
          if (!title || title === document.title) return;
          run("正在重命名资料…", async () => { await api.updateDocument(document.id, { title }); toast("资料已重命名", "success"); });
        }}>重命名</Button>
        <Button variant="ghost" disabled={maintenanceDisabled} onClick={() => {
          if (!window.confirm(`重新解析「${document.title}」？现有片段与引用可能更新。`)) return;
          run("正在重新解析…", async () => { await api.reparse(document.id); toast("资料已重新解析", "success"); });
        }}>重新解析</Button>
        <Button variant="ghost" disabled={maintenanceDisabled} onClick={() => run("正在重建索引…", async () => {
          await api.reindex(document.id); toast("资料索引已重建", "success");
        })}>重建索引</Button>
        <Button variant="ghost" disabled={maintenanceDisabled} onClick={() => setMoving(true)}>移动到分类（学科 / 章节）</Button>
        <Button variant="ghost" className="text-negative" disabled={maintenanceDisabled} onClick={() => {
          if (!window.confirm(`删除「${document.title}」？这会移除该资料及其索引，请确认。`)) return;
          run("正在删除资料…", async () => { await api.deleteDocument(document.id); toast("资料已删除", "success"); });
        }}>删除</Button>
      </ActionMenu>
    </div>
    {moving && <ClassifyConfirm candidates={emptyCandidates}
      initial={{ ...document.classification, subject_id: document.subject_id, chapter_id: document.chapter_id }}
      onCancel={() => setMoving(false)} onConfirm={async selection => {
        if (!window.confirm(`确认将「${document.title}」移动到所选学科和章节？`)) return;
        await api.updateDocument(document.id, selection);
        setMoving(false);
        await perform("正在刷新资料…", async () => { toast("资料分类已更新", "success"); });
      }} />}
  </li>;
}
