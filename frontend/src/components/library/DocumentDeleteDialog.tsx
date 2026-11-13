// Domain: assets — deletion of a single source document.
import { api } from "../../api/client";
import type { Document } from "../../api/types";
import { ConfirmActionDialog } from "../ConfirmActionDialog";
import { useToast } from "../Toast";

export function DocumentDeleteDialog({ document, onClose, onDeleted }: {
  document: Document;
  onClose: () => void;
  onDeleted: () => void | Promise<void>;
}) {
  const toast = useToast();
  return <ConfirmActionDialog title="删除资料" confirmLabel="确认删除" onClose={onClose}
    description={<>确定删除「{document.title}」？资料及其索引将被移除，此操作无法撤销。</>}
    onConfirm={async () => {
      await api.deleteDocument(document.id);
      toast("资料已删除", "success");
      await onDeleted();
    }} />;
}
