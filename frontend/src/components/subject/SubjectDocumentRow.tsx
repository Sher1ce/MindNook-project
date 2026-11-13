// Domain: assets — subject document presentation and guarded maintenance actions.
import { useState } from "react";
import { api } from "../../api/client";
import type { Document, DocumentDetail } from "../../api/types";
import { ActionMenu } from "../ActionMenu";
import { Badge } from "../Badge";
import { Button } from "../Button";
import { ConfirmActionDialog } from "../ConfirmActionDialog";
import { DocumentDeleteDialog } from "../library/DocumentDeleteDialog";
import { DocumentMoveDialog } from "../library/DocumentMoveDialog";
import { Modal } from "../Modal";
import { useToast } from "../Toast";

type Props = {
  document: Document;
  busy: boolean;
  perform: (label: string, action: () => Promise<void>) => Promise<void>;
  onPreview: (document: DocumentDetail) => void;
};

export function SubjectDocumentRow({ document, busy, perform, onPreview }: Props) {
  const [dialog, setDialog] = useState<"rename" | "reparse" | "move" | "remove" | "delete" | null>(null);
  const [title, setTitle] = useState(document.title);
  const [renameBusy, setRenameBusy] = useState(false);
  const [renameError, setRenameError] = useState("");
  const toast = useToast();
  const maintenanceDisabled = busy || document.status === "processing";
  const run = (label: string, action: () => Promise<void>) => void perform(label, action);
  const refresh = (message: string) => perform("正在刷新资料…", async () => { toast(message, "success"); });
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
        <Button variant="ghost" disabled={maintenanceDisabled} onClick={() => { setTitle(document.title); setRenameError(""); setDialog("rename"); }}>重命名</Button>
        <Button variant="ghost" disabled={maintenanceDisabled} onClick={() => setDialog("reparse")}>重新解析</Button>
        <Button variant="ghost" disabled={maintenanceDisabled} onClick={() => run("正在重建索引…", async () => {
          await api.reindex(document.id); toast("资料索引已重建", "success");
        })}>重建索引</Button>
        <Button variant="ghost" disabled={maintenanceDisabled} onClick={() => setDialog("move")}>移动到分类</Button>
        <Button variant="ghost" disabled={maintenanceDisabled} onClick={() => setDialog("remove")}>移出学科</Button>
        <Button variant="ghost" className="text-negative" disabled={maintenanceDisabled} onClick={() => setDialog("delete")}>删除</Button>
      </ActionMenu>
    </div>
    {dialog === "rename" && <Modal title="重命名资料" compact onClose={() => { if (!renameBusy) setDialog(null); }}>
      <form className="space-y-4" onSubmit={event => {
        event.preventDefault();
        if (!title.trim() || renameBusy) return;
        setRenameBusy(true); setRenameError("");
        void perform("正在重命名资料…", async () => {
          try {
            await api.updateDocument(document.id, { title: title.trim() });
            toast("资料已重命名", "success"); setDialog(null);
          } catch (cause) {
            setRenameError(cause instanceof Error ? cause.message : "重命名失败，请重试。");
            throw cause;
          } finally { setRenameBusy(false); }
        });
      }}>
        <label className="block text-sm">资料名称<input className="mt-2 w-full" value={title} disabled={renameBusy} onChange={event => setTitle(event.target.value)} /></label>
        {renameError && <p role="alert" className="text-sm text-negative">{renameError}</p>}
        <div className="flex justify-end gap-2"><Button variant="secondary" disabled={renameBusy} onClick={() => setDialog(null)}>取消</Button><Button type="submit" busy={renameBusy} disabled={!title.trim()}>保存名称</Button></div>
      </form>
    </Modal>}
    {dialog === "reparse" && <ConfirmActionDialog title="重新解析资料" danger={false} confirmLabel="重新解析"
      description={<>确定重新解析「{document.title}」？现有片段与引用可能更新。</>}
      onClose={() => setDialog(null)} onConfirm={async () => {
        await api.reparse(document.id); await refresh("资料已重新解析");
      }} />}
    {dialog === "remove" && <ConfirmActionDialog title="移出学科" confirmLabel="确认移出"
      description={<>确定将「{document.title}」移出当前学科？资料将保留在资料库，章节归属会清除。</>}
      onClose={() => setDialog(null)} onConfirm={async () => {
        await api.updateDocument(document.id, { subjectId: null, chapter_id: null });
        await refresh("资料已移出学科");
      }} />}
    {dialog === "move" && <DocumentMoveDialog document={document} onClose={() => setDialog(null)} onMoved={() => refresh("资料分类已更新")} />}
    {dialog === "delete" && <DocumentDeleteDialog document={document} onClose={() => setDialog(null)} onDeleted={() => refresh("资料已删除")} />}
  </li>;
}
