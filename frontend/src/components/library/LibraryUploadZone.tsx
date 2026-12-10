import { useId, useState, type DragEvent, type KeyboardEvent, type RefObject } from "react";
import { UploadCloud } from "lucide-react";
import { useToast } from "../Toast";

export const documentFileAccept = ".pdf,.docx,.pptx,.ppt,.md,.txt,.html,.htm,.png,.jpg,.jpeg,.webp,.bmp";
export const documentFileFormats = "PDF、Word（DOCX）、PPTX、Markdown、TXT、HTML 或图片。旧版 .ppt 需先另存为 .pptx 或 .pdf";

export function AiEnhanceCheckbox({ checked, disabled, onChange }: {
  checked: boolean;
  disabled?: boolean;
  onChange: (checked: boolean) => void;
}) {
  const hint = useId();
  return (
    <label className="flex cursor-pointer items-start gap-2 text-sm text-text" onClick={(e) => e.stopPropagation()}>
      <input type="checkbox" className="mt-1 shrink-0 accent-accent" checked={checked} disabled={disabled}
        aria-describedby={hint} onChange={(e) => onChange(e.currentTarget.checked)} />
      <span>
        <span className="font-medium">使用 AI 加强</span>
        <span id={hint} className="block text-[13px] text-muted">启用多模态大模型识图转写扫描版 PDF/公式，未配置视觉模型时自动回退本地 RapidOCR</span>
      </span>
    </label>
  );
}

/** 收拢进工具栏的紧凑 AI 加强开关，保留完整无障碍说明。 */
export function DocumentUploadAiToggle({ checked, disabled, onChange }: {
  checked: boolean;
  disabled?: boolean;
  onChange: (checked: boolean) => void;
}) {
  const hint = useId();
  return (
    <label
      title="启用多模态大模型识图转写扫描版 PDF/公式，未配置视觉模型时自动回退本地 RapidOCR"
      className={`inline-flex min-h-9 cursor-pointer items-center gap-1.5 rounded-control border px-2.5 text-[13px] transition-colors ${
        checked ? "border-accent bg-active font-medium text-text" : "border-control bg-ground text-muted hover:text-text"
      } ${disabled ? "cursor-not-allowed opacity-50" : ""}`}
      onClick={(e) => e.stopPropagation()}
    >
      <input
        type="checkbox"
        className="h-3.5 w-3.5 shrink-0 accent-accent"
        checked={checked}
        disabled={disabled}
        aria-label="使用 AI 加强"
        aria-describedby={hint}
        onChange={(e) => onChange(e.currentTarget.checked)}
      />
      <span className="whitespace-nowrap">AI 加强</span>
      <span id={hint} className="sr-only">启用多模态大模型识图转写扫描版 PDF/公式，未配置视觉模型时自动回退本地 RapidOCR</span>
    </label>
  );
}

export function excludeLegacyPpt(files: FileList | File[], toast: (message: string) => void): File[] {
  return Array.from(files).filter((file) => {
    if (!/\.ppt$/i.test(file.name)) return true;
    toast(`检测到旧版 .ppt 文件（${file.name}），请先用 PowerPoint 或 WPS 另存为 .pptx 或 .pdf 后上传`);
    return false;
  });
}

/** 资料库拖拽 / 点击上传区：样式与交互保持原样，进度条由上层传入。 */
export function LibraryUploadZone({
  busy, progress, inputRef, onFiles, aiEnhance = false, onAiEnhanceChange,
}: {
  busy: boolean;
  progress: number | null;
  inputRef: RefObject<HTMLInputElement>;
  onFiles: (files: FileList | File[]) => void;
  aiEnhance?: boolean;
  onAiEnhanceChange?: (value: boolean) => void;
}) {
  const [drag, setDrag] = useState(false);
  const toast = useToast();

  function forwardFiles(files: FileList) {
    const accepted = excludeLegacyPpt(files, toast);
    if (accepted.length) onFiles(accepted);
  }

  function pick() {
    if (!busy) inputRef.current?.click();
  }

  function onKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (!busy && (event.key === "Enter" || event.key === " ")) {
      event.preventDefault();
      inputRef.current?.click();
    }
  }

  function onDragOver(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    if (!busy) setDrag(true);
  }

  return (
    <div className="mb-5 space-y-2">
    <div
      role="button"
      tabIndex={busy ? -1 : 0}
      aria-disabled={busy}
      aria-label="上传学习资料"
      onKeyDown={onKeyDown}
      onClick={pick}
      onDragOver={onDragOver}
      onDragLeave={() => setDrag(false)}
      onDrop={(event) => {
        event.preventDefault();
        setDrag(false);
        if (!busy) forwardFiles(event.dataTransfer.files);
      }}
      className={`upload-zone flex cursor-pointer flex-wrap items-center justify-between gap-3 rounded-row border border-dashed px-4 py-3 transition-[background-color,border-color] duration-150 ${drag ? "border-accent bg-surface" : "border-control bg-canvas"} ${busy ? "opacity-60" : ""}`}
    >
      <div className="flex min-w-0 items-center gap-3">
        <UploadCloud className="shrink-0 text-muted" size={18} aria-hidden="true" />
        <p className="text-sm font-medium text-text">拖拽文件到这里，或点击上传</p>
      </div>
      <p className="text-sm text-muted">{documentFileFormats} · 单图 ≤ 10MB · 大 PDF 自动预警拆卷</p>
      <input
        ref={inputRef}
        type="file"
        multiple
        accept={documentFileAccept}
        disabled={busy}
        className="hidden"
        onChange={(event) => {
          if (event.currentTarget.files) forwardFiles(event.currentTarget.files);
          event.currentTarget.value = "";
        }}
      />
      {progress !== null && (
        <div className="mx-auto mt-4 max-w-sm">
          <p className="num mb-2 text-sm">上传并解析中… {progress}%（按文件计）</p>
          <div
            role="progressbar"
            aria-valuenow={progress}
            aria-valuemin={0}
            aria-valuemax={100}
            className="h-2 overflow-hidden rounded bg-surface"
          >
            <div className="h-full bg-accent transition-colors duration-150 ease-out" style={{ width: `${progress}%` }} />
          </div>
        </div>
      )}
    </div>
    {onAiEnhanceChange && <AiEnhanceCheckbox checked={aiEnhance} disabled={busy} onChange={onAiEnhanceChange} />}
    </div>
  );
}
