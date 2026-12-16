export interface NativeSharePayload {
  kind: "text" | "url" | "image" | "file";
  mimeType?: string;
  subject?: string;
  text?: string;
  url?: string;
  fileName?: string;
  uri?: string;
  imageDataUrl?: string;
}

export interface ComposerPrefillPayload {
  text?: string;
  imageDataUrl?: string;
  fileName?: string;
}

export const NATIVE_SHARE_EVENT = "mindnook:native-share";
export const COMPOSER_PREFILL_EVENT = "mindnook:composer-prefill";

let pendingPrefill: ComposerPrefillPayload | null = null;

function isSharePayload(value: unknown): value is NativeSharePayload {
  if (!value || typeof value !== "object") return false;
  const kind = (value as { kind?: unknown }).kind;
  return kind === "text" || kind === "url" || kind === "image" || kind === "file";
}

/** 读取 Android 原生桥接中暂存的系统分享数据（应用冷启动时）。 */
export function consumePendingNativeShare(): NativeSharePayload | null {
  try {
    const raw = window.MindNookNative?.consumePendingShare?.();
    if (raw && raw.trim()) {
      const parsed: unknown = JSON.parse(raw);
      if (isSharePayload(parsed)) return parsed;
    }
  } catch {
    // 非 Android 壳或 JSON 解析失败时静默忽略
  }

  // 兼容 #share=<encoded-json> 轻量 Hash 通道
  try {
    if (window.location.hash.startsWith("#share=")) {
      const encoded = window.location.hash.slice(7);
      const parsed: unknown = JSON.parse(decodeURIComponent(encoded));
      window.history.replaceState(null, "", window.location.pathname + window.location.search);
      if (isSharePayload(parsed)) return parsed;
    }
  } catch {
    // 忽略无效 Hash
  }

  return null;
}

/** 投递分享内容到对话输入框（支持尚未挂载 ChatPage 时暂存）。 */
export function dispatchComposerPrefill(payload: ComposerPrefillPayload): void {
  pendingPrefill = payload;
  window.dispatchEvent(new CustomEvent<ComposerPrefillPayload>(COMPOSER_PREFILL_EVENT, { detail: payload }));
}

export function consumePendingComposerPrefill(): ComposerPrefillPayload | null {
  const next = pendingPrefill;
  pendingPrefill = null;
  return next;
}

/** 将原生桥传来的 data:image/... Base64 转为 File 对象，复用现有图片上传链路。 */
export function dataUrlToFile(dataUrl: string, fallbackName = "shared-image.jpg"): File | null {
  try {
    const [header, b64] = dataUrl.split(",", 2);
    if (!header || !b64) return null;
    const mimeMatch = header.match(/data:([^;]+);base64/i);
    const mime = mimeMatch?.[1] || "image/jpeg";
    const binary = atob(b64);
    const bytes = new Uint8Array(binary.length);
    for (let i = 0; i < binary.length; i += 1) {
      bytes[i] = binary.charCodeAt(i);
    }
    return new File([bytes], fallbackName, { type: mime });
  } catch {
    return null;
  }
}
