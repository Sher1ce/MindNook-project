import { useRef, useState, type FormEvent } from "react";
import { ImagePlus, X } from "lucide-react";
import { api } from "../api/client";
import { imageAccept } from "../utils/imageFiles";
import { Button } from "./Button";
import { Modal } from "./Modal";
import { useToast } from "./Toast";
import { usePastedImages } from "./chat/usePastedImages";

const categories = ["问题反馈", "体验建议", "内容纠错"] as const;

export function FeedbackModal({ onClose }: { onClose: () => void }) {
  const toast = useToast();
  const file = useRef<HTMLInputElement>(null);
  const [pagePath] = useState(() => window.location.pathname);
  const [category, setCategory] = useState<(typeof categories)[number]>("问题反馈");
  const [content, setContent] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");
  const lock = useRef(false);
  const { images, addFiles, handlePaste, removeImage, hasReading, buildImageDataUrls } = usePastedImages(5);
  const canSubmit = content.trim().length > 0 && !hasReading && images.every((image) => image.status === "ready");

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (lock.current || !canSubmit) return;
    lock.current = true;
    setSending(true);
    setError("");
    try {
      await api.submitFeedback({ category, content: content.trim(), page_path: pagePath, images: buildImageDataUrls() });
      toast("反馈已提交", "success");
      onClose();
    } catch (error) {
      setError(error instanceof Error ? error.message : "提交失败，请重试。");
    } finally {
      lock.current = false;
      setSending(false);
    }
  }

  return (
    <Modal title="提交反馈" onClose={() => { if (!lock.current) onClose(); }} compact>
      <form
        className="space-y-4"
        onSubmit={submit}
        onPaste={(event) => {
          event.stopPropagation();
          if (!sending) handlePaste(event);
        }}
      >
        <label className="block space-y-1 text-sm text-text">
          <span>反馈类别</span>
          <select value={category} onChange={(event) => setCategory(event.target.value as typeof category)}
            disabled={sending} className="block min-h-10 w-full rounded-control border border-control bg-ground px-3 text-sm">
            {categories.map((value) => <option key={value}>{value}</option>)}
          </select>
        </label>
        <label className="block space-y-1 text-sm text-text">
          <span>反馈内容</span>
          <textarea required rows={5} maxLength={10000} value={content} onChange={(event) => setContent(event.target.value)}
            readOnly={sending} placeholder="描述遇到的问题或想改进的地方"
            className="block w-full resize-y rounded-control border border-control bg-ground px-3 py-2 text-base text-text" />
        </label>
        <div>
          <input ref={file} type="file" accept={imageAccept} hidden multiple disabled={sending}
            onChange={(event) => {
              addFiles(Array.from(event.currentTarget.files ?? []));
              event.currentTarget.value = "";
            }} />
          <div className="flex flex-wrap items-center gap-2">
            <Button variant="secondary" disabled={sending || images.length >= 5} onClick={() => file.current?.click()}>
              <ImagePlus size={15} aria-hidden="true" /> 添加图片
            </Button>
            <p className="text-[13px] text-muted">可粘贴图片 · {images.length}/5</p>
          </div>
          {images.length > 0 && <ul className="mt-2 flex flex-wrap gap-2">
            {images.map((image) => (
              <li key={image.id} className="relative w-16">
                <img src={image.previewUrl} alt={image.file.name} className="h-16 w-16 rounded-control object-cover" />
                <button type="button" onClick={() => removeImage(image.id)} disabled={sending}
                  aria-label={"移除 " + image.file.name}
                  className="absolute right-0 top-0 flex h-7 w-7 items-center justify-center rounded-control bg-ground text-text">
                  <X size={14} aria-hidden="true" />
                </button>
                {image.status === "error" && <p role="alert" className="mt-1 text-[13px] text-negative">读取失败</p>}
              </li>
            ))}
          </ul>}
        </div>
        <p className="text-[13px] text-muted [overflow-wrap:anywhere]">随反馈附上当前页面路径 {pagePath}</p>
        {error && <p role="alert" className="text-sm text-negative">{error}</p>}
        <div className="flex justify-end">
          <Button type="submit" disabled={!canSubmit || sending} busy={sending}>提交反馈</Button>
        </div>
      </form>
    </Modal>
  );
}
