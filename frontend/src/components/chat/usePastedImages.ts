import { useCallback, useEffect, useRef, useState, type ClipboardEvent } from "react";
import { imageFileError, MAX_CHAT_IMAGE_BYTES } from "../../utils/imageFiles";
import { useToast } from "../Toast";

export interface PastedImageItem {
  id: string;
  file: File;
  previewUrl: string;
  status: "reading" | "ready" | "error";
  dataUrl: string;
  error?: string;
}

const MAX_PASTED_IMAGES = 9;
const NO_IMAGES: PastedImageItem[] = [];
const EXT_BY_MIME: Record<string, string> = {
  "image/png": ".png",
  "image/jpeg": ".jpg",
  "image/webp": ".webp",
  "image/bmp": ".bmp",
};

// Reserve slots across successive drops and session switches.
const waiting: Array<() => void> = [];
let readers = 0;
async function readFileAsDataUrl(file: File): Promise<string> {
  if (readers >= 2) await new Promise<void>((resume) => waiting.push(resume));
  else readers++;
  try {
    return await encodeFile(file);
  } finally {
    const resume = waiting.shift();
    if (resume) resume();
    else readers--;
  }
}

function encodeFile(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onloadend = () => {
      if (typeof reader.result === "string") resolve(reader.result);
      else reject(new Error("读取图片失败"));
    };
    reader.readAsDataURL(file);
  });
}

function normalizeImageFile(file: File): File {
  if (/\.(png|jpe?g|webp|bmp)$/i.test(file.name)) return file;
  const ext = EXT_BY_MIME[file.type] ?? ".png";
  const base = file.name.trim() ? file.name.replace(/\.[^.]+$/, "") : "pasted-image";
  return new File([file], `${base}${ext}`, { type: file.type || "image/png" });
}

export function extractClipboardImages(clipboardData: DataTransfer | null): File[] {
  if (!clipboardData) return [];
  const fromFiles = Array.from(clipboardData.files ?? []).filter((f) => f.type.startsWith("image/"));
  if (fromFiles.length > 0) return fromFiles;
  const fromItems: File[] = [];
  for (const item of Array.from(clipboardData.items ?? [])) {
    if (item.kind === "file" && item.type.startsWith("image/")) {
      const f = item.getAsFile();
      if (f) fromItems.push(f);
    }
  }
  return fromItems;
}

/** 管理对话输入框中的粘贴/拖拽/上传图片与自动 OCR 识图。 */
export function usePastedImages(maxImages = MAX_PASTED_IMAGES, draftKey = "") {
  const toast = useToast();
  const [drafts, setDrafts] = useState<ReadonlyMap<string, PastedImageItem[]>>(() => new Map());
  const draftsRef = useRef(new Map<string, PastedImageItem[]>());
  const images = drafts.get(draftKey) ?? NO_IMAGES;
  const setImages = useCallback((update: (old: PastedImageItem[]) => PastedImageItem[]) => {
    const next = new Map(draftsRef.current);
    next.set(draftKey, update(next.get(draftKey) ?? []));
    draftsRef.current = next;
    setDrafts(next);
  }, [draftKey]);
  const urlsRef = useRef<Set<string>>(new Set());

  useEffect(() => {
    const urls = urlsRef.current;
    return () => {
      urls.forEach((url) => URL.revokeObjectURL(url));
      urls.clear();
    };
  }, []);

  const encodeOne = useCallback(async (id: string, file: File) => {
    try {
      const dataUrl = await readFileAsDataUrl(file);
      setImages((prev) =>
        prev.map((item) =>
          item.id === id
            ? { ...item, status: dataUrl ? "ready" : "error", dataUrl, error: dataUrl ? undefined : "读取图片失败" }
            : item,
        ),
      );
    } catch (error) {
      const msg = error instanceof Error ? error.message : "读取图片失败";
      setImages((prev) =>
        prev.map((item) => (item.id === id ? { ...item, status: "error", error: msg } : item)),
      );
    }
  }, [setImages]);

  const addFiles = useCallback(
    (rawFiles: File[]) => {
      if (!rawFiles.length) return;
      const valid: File[] = [];
      for (const raw of rawFiles) {
        const err = imageFileError(raw);
        if (err) {
          toast(err);
          continue;
        }
        valid.push(normalizeImageFile(raw));
      }
      if (!valid.length) return;

      const remaining = maxImages - (draftsRef.current.get(draftKey)?.length ?? 0);
      if (remaining <= 0) {
        toast(`单次最多附加 ${maxImages} 张图片`);
        return;
      }
      const accepted = valid.slice(0, remaining);
      if (valid.length > remaining) toast(`单次最多附加 ${maxImages} 张图片，已截取前 ${remaining} 张`);

      const attached = draftsRef.current.get(draftKey) ?? [];
      const bytes = [...attached.map((item) => item.file), ...accepted].reduce((sum, file) => sum + file.size, 0);
      if (bytes > MAX_CHAT_IMAGE_BYTES) {
        toast("单次图片合计不能超过 20 MiB，请减少图片后重试");
        return;
      }
      const created: PastedImageItem[] = accepted.map((file) => {
        const previewUrl = URL.createObjectURL(file);
        urlsRef.current.add(previewUrl);
        return {
          id: `img-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
          file,
          previewUrl,
          status: "reading",
          dataUrl: "",
        };
      });

      setImages((prev) => [...prev, ...created]);
      for (const item of created) {
        void encodeOne(item.id, item.file);
      }
    },
    [draftKey, encodeOne, maxImages, setImages, toast],
  );

  const handlePaste = useCallback(
    (event: ClipboardEvent<HTMLElement>) => {
      const pasted = extractClipboardImages(event.clipboardData);
      if (!pasted.length) return;
      event.preventDefault();
      addFiles(pasted);
    },
    [addFiles],
  );

  const removeImage = useCallback((id: string) => {
    setImages((prev) => {
      const target = prev.find((item) => item.id === id);
      if (target) {
        URL.revokeObjectURL(target.previewUrl);
        urlsRef.current.delete(target.previewUrl);
      }
      return prev.filter((item) => item.id !== id);
    });
  }, [setImages]);

  const clearImages = useCallback((sent: string[]) => {
    setImages((prev) => {
      for (const item of prev) {
        if (!sent.includes(item.id)) continue;
        URL.revokeObjectURL(item.previewUrl);
        urlsRef.current.delete(item.previewUrl);
      }
      return prev.filter((item) => !sent.includes(item.id));
    });
  }, [setImages]);

  const hasReading = images.some((item) => item.status === "reading");
  const hasReadyImages = images.some((item) => item.status === "ready" && item.dataUrl.length > 0);

  const buildImageDataUrls = useCallback(() => {
    return images.filter((item) => item.status === "ready" && item.dataUrl.length > 0).map((item) => item.dataUrl);
  }, [images]);

  return {
    images,
    addFiles,
    handlePaste,
    removeImage,
    clearImages,
    hasReading,
    hasReadyImages,
    buildImageDataUrls,
  };
}
