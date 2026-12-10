import { AlertTriangle } from "lucide-react";
import type { UploadInspectResult } from "../../api/types";
import { Button } from "../Button";
import { Modal } from "../Modal";

export type LargeUploadDecision = "split" | "single" | "cancel";

export function LargeUploadDialog({
  inspection,
  onChoose,
}: {
  inspection: UploadInspectResult;
  onChoose: (decision: LargeUploadDecision) => void;
}) {
  const mb = (inspection.size_bytes / (1024 * 1024)).toFixed(1);
  const tooManyPages = inspection.page_count !== null && inspection.page_count > 600;
  const canSplit = inspection.needs_split && inspection.recommended_parts > 1 && !tooManyPages;
  return (
    <Modal compact title="超大文件解析提示" onClose={() => onChoose("cancel")}>
      <div className="space-y-4 text-sm">
        <div className="flex items-start gap-2.5 rounded-row border border-line bg-canvas p-3">
          <AlertTriangle size={18} className="mt-0.5 shrink-0 text-accent" aria-hidden="true" />
          <div className="min-w-0 space-y-1.5">
            <p className="break-words font-medium text-text">{inspection.filename}</p>
            <p className="num text-xs text-muted">
              体积约 {mb} MB
              {inspection.page_count !== null ? ` · 共 ${inspection.page_count} 页` : ""}
              {inspection.estimated_minutes > 0 ? ` · 预计耗时约 ${inspection.estimated_minutes} 分钟` : ""}
            </p>
            {inspection.warning && (
              <p className="break-words leading-6 text-muted">{inspection.warning}</p>
            )}
          </div>
        </div>
        <p className="leading-6 text-muted">
          大体积或超多页 PDF 在进行版面重建和 OCR 识别时会占用较长时间与内存，系统将放入后台串行队列慢慢解析，不会阻塞日常使用。
        </p>
        <div className="flex flex-wrap justify-end gap-2">
          <Button variant="secondary" onClick={() => onChoose("cancel")}>跳过此文件</Button>
          {!inspection.exceeds_single_limit && (
            <Button variant={canSplit ? "secondary" : "primary"} onClick={() => onChoose("single")}>
              仍整份后台导入
            </Button>
          )}
          {canSplit && (
            <Button autoFocus variant="primary" onClick={() => onChoose("split")}>
              自动拆成 {inspection.recommended_parts} 份并后台解析
            </Button>
          )}
        </div>
      </div>
    </Modal>
  );
}
