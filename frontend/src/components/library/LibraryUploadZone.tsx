import { useState, type DragEvent, type KeyboardEvent, type RefObject } from "react";
import { UploadCloud } from "lucide-react";

/** 资料库拖拽 / 点击上传区：样式与交互保持原样，进度条由上层传入。 */
export function LibraryUploadZone({
  busy, progress, inputRef, onFiles,
}: {
  busy: boolean;
  progress: number | null;
  inputRef: RefObject<HTMLInputElement>;
  onFiles: (files: FileList | File[]) => void;
}) {
  const [drag, setDrag] = useState(false);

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
        if (!busy) onFiles(event.dataTransfer.files);
      }}
      className={`upload-zone mb-6 cursor-pointer rounded-panel border border-dashed p-8 text-center transition-[background-color,border-color] duration-150 ${drag ? "border-accent bg-surface" : "border-control bg-canvas"} ${busy ? "opacity-60" : ""}`}
    >
      <UploadCloud className="mx-auto mb-3 text-muted" size={24} aria-hidden="true" />
      <p className="font-medium">拖拽文件到这里，或点击上传</p>
      <p className="mt-2 text-[13px] text-muted">PDF / Word / Markdown / 图片 等 · 支持多选，单张图片 ≤ 10MB</p>
      <input
        ref={inputRef}
        type="file"
        multiple
        accept=".pdf,.docx,.md,.txt,.png,.jpg,.jpeg,.webp,.bmp"
        disabled={busy}
        className="hidden"
        onChange={(event) => event.target.files && onFiles(event.target.files)}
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
  );
}
