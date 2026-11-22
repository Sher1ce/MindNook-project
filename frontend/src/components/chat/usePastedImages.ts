import { useCallback, useEffect, useRef, useState, type ClipboardEvent } from "react";
import { ocrCapabilities, ocrPreview } from "../../api/client";
import { imageFileError } from "../../utils/imageFiles";
import { useToast } from "../Toast";

export interface PastedImageItem {
  id: string;
  file: File;
  previewUrl: string;
  status: "recognizing" | "ready" | "error";
  text: string;
  error?: string;
}

const MAX_PASTED_IMAGES = 3;
const EXT_BY_MIME: Record<string, string> = {
  "image/png": ".png",
  "image/jpeg": ".jpg",
  "image/webp": ".webp",
  "image/bmp": ".bmp",
};

let cachedVisionAvailable: boolean | null = null;

async function detectVisionAvailable(): Promise<boolean> {
  if (cachedVisionAvailable !== null) return cachedVisionAvailable;
  try {
    const caps = await ocrCapabilities();
    cachedVisionAvailable = Boolean(caps.vision_available);
  } catch {
    cachedVisionAvailable = false;
  }
  return cachedVisionAvailable;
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
export function usePastedImages() {
  const toast = useToast();
  const [images, setImages] = useState<PastedImageItem[]>([]);
  const imagesRef = useRef<PastedImageItem[]>([]);
  imagesRef.current = images;
  const urlsRef = useRef<Set<string>>(new Set());

  useEffect(() => {
    const urls = urlsRef.current;
    return () => {
      urls.forEach((url) => URL.revokeObjectURL(url));
      urls.clear();
    };
  }, []);

  const recognizeOne = useCallback(async (id: string, file: File) => {
    try {
      const useVision = await detectVisionAvailable();
      let result;
      if (useVision) {
        try {
          result = await ocrPreview(file, "vision");
        } catch {
          result = await ocrPreview(file, "fast");
        }
      } else {
        result = await ocrPreview(file, "fast");
      }
      const text = (result.text || "").trim();
      setImages((prev) =>
        prev.map((item) =>
          item.id === id
            ? { ...item, status: text ? "ready" : "error", text, error: text ? undefined : "未识别到文字" }
            : item,
        ),
      );
    } catch (error) {
      const msg = error instanceof Error ? error.message : "识图失败";
      setImages((prev) =>
        prev.map((item) => (item.id === id ? { ...item, status: "error", error: msg } : item)),
      );
    }
  }, []);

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

      const remaining = MAX_PASTED_IMAGES - imagesRef.current.length;
      if (remaining <= 0) {
        toast(`单次最多附加 ${MAX_PASTED_IMAGES} 张图片`);
        return;
      }
      const accepted = valid.slice(0, remaining);
      if (valid.length > remaining) toast(`单次最多附加 ${MAX_PASTED_IMAGES} 张图片，已截取前 ${remaining} 张`);

      const created: PastedImageItem[] = accepted.map((file) => {
        const previewUrl = URL.createObjectURL(file);
        urlsRef.current.add(previewUrl);
        return {
          id: `img-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
          file,
          previewUrl,
          status: "recognizing",
          text: "",
        };
      });

      setImages((prev) => [...prev, ...created].slice(0, MAX_PASTED_IMAGES));
      for (const item of created) {
        void recognizeOne(item.id, item.file);
      }
    },
    [recognizeOne, toast],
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
  }, []);

  const clearImages = useCallback(() => {
    setImages((prev) => {
      for (const item of prev) {
        URL.revokeObjectURL(item.previewUrl);
        urlsRef.current.delete(item.previewUrl);
      }
      return [];
    });
  }, []);

  const hasRecognizing = images.some((item) => item.status === "recognizing");
  const hasReadyImages = images.some((item) => item.status === "ready" && item.text.trim().length > 0);

  const buildImageContext = useCallback(() => {
    const ready = images.filter((item) => item.status === "ready" && item.text.trim().length > 0);
    if (!ready.length) return "";
    if (ready.length === 1) return ready[0].text.trim();
    return ready.map((item, idx) => `【图片 ${idx + 1}】\n${item.text.trim()}`).join("\n\n");
  }, [images]);

  return {
    images,
    addFiles,
    handlePaste,
    removeImage,
    clearImages,
    hasRecognizing,
    hasReadyImages,
    buildImageContext,
  };
}
