import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { BookPlus, FileText, Image as ImageIcon, Link2, MessageSquarePlus, Share2, X } from "lucide-react";
import { api } from "../api/client";
import {
  consumePendingNativeShare,
  dispatchComposerPrefill,
  NATIVE_SHARE_EVENT,
  type NativeSharePayload,
} from "../utils/nativeShare";
import { Button } from "./Button";
import { useToast } from "./Toast";

/**
 * 接收 Android ACTION_SEND 系统分享内容（文本/链接/图片/文件）的轻量引导层：
 * 用户可一键「直接向 AI 提问」或「导入资料库」。
 */
export function NativeShareSheet() {
  const navigate = useNavigate();
  const toast = useToast();
  const [payload, setPayload] = useState<NativeSharePayload | null>(null);
  const [ingesting, setIngesting] = useState(false);

  useEffect(() => {
    const initial = consumePendingNativeShare();
    if (initial) setPayload(initial);

    const onShare = (event: Event) => {
      const detail = (event as CustomEvent<NativeSharePayload>).detail;
      if (detail && typeof detail === "object" && detail.kind) {
        setPayload(detail);
      }
    };
    window.addEventListener(NATIVE_SHARE_EVENT, onShare);
    return () => window.removeEventListener(NATIVE_SHARE_EVENT, onShare);
  }, []);

  if (!payload) return null;

  const title = payload.subject || payload.fileName || (payload.kind === "url" ? "收到分享链接" : payload.kind === "image" ? "收到分享图片" : "收到分享内容");
  const bodyPreview = payload.text || payload.url || payload.uri || "";

  function handleAskInChat() {
    if (!payload) return;
    const promptParts: string[] = [];
    if (payload.subject && (!payload.text || !payload.text.includes(payload.subject))) {
      promptParts.push(payload.subject);
    }
    if (payload.text) {
      promptParts.push(payload.text);
    } else if (payload.url) {
      promptParts.push(`请帮我解读并梳理这篇资料：${payload.url}`);
    } else if (payload.kind === "image") {
      promptParts.push("请帮我识别并详细解答这张图中的题目或知识点。");
    } else if (payload.fileName) {
      promptParts.push(`我分享了文件「${payload.fileName}」，请帮我梳理学习重点。`);
    }

    dispatchComposerPrefill({
      text: promptParts.join("\n"),
      imageDataUrl: payload.imageDataUrl,
      fileName: payload.fileName || "shared-image.jpg",
    });
    setPayload(null);
    navigate("/chat");
  }

  async function handleImportToLibrary() {
    if (!payload || ingesting) return;
    if (payload.url) {
      setIngesting(true);
      try {
        await api.researchIngest({ url: payload.url });
        toast("已提交网页入库，正在资料库解析", "success");
        setPayload(null);
        navigate("/library");
      } catch (cause) {
        toast(cause, "error");
      } finally {
        setIngesting(false);
      }
      return;
    }
    setPayload(null);
    navigate("/library", { state: { onboardingImport: true } });
    toast("请在资料库中选择对应文件完成入库", "success");
  }

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="收到系统分享内容"
      className="fixed inset-0 z-50 flex items-end justify-center bg-text/30 p-3 backdrop-blur-[1px] sm:items-center"
      onClick={() => setPayload(null)}
    >
      <div
        className="w-full max-w-md rounded-panel border border-source-border bg-canvas p-4 shadow-float"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-2 border-b border-rule pb-3">
          <div className="flex min-w-0 items-center gap-2">
            <span className="grid h-7 w-7 shrink-0 place-items-center rounded-control bg-accent-soft text-accent">
              {payload.kind === "image" ? (
                <ImageIcon size={14} aria-hidden="true" />
              ) : payload.kind === "url" ? (
                <Link2 size={14} aria-hidden="true" />
              ) : payload.kind === "file" ? (
                <FileText size={14} aria-hidden="true" />
              ) : (
                <Share2 size={14} aria-hidden="true" />
              )}
            </span>
            <div className="min-w-0">
              <h2 className="truncate text-sm font-semibold text-text">{title}</h2>
              <p className="text-[11px] text-muted">来自系统分享 · 选择下一步操作</p>
            </div>
          </div>
          <button
            type="button"
            aria-label="关闭分享提示"
            onClick={() => setPayload(null)}
            className="grid h-7 w-7 shrink-0 place-items-center rounded-control text-muted hover:bg-surface hover:text-text"
          >
            <X size={14} aria-hidden="true" />
          </button>
        </div>

        <div className="mt-3 space-y-2.5">
          {payload.imageDataUrl && (
            <div className="overflow-hidden rounded-row border border-rule bg-ground">
              <img
                src={payload.imageDataUrl}
                alt={payload.fileName || "分享图片预览"}
                className="max-h-48 w-full object-contain"
              />
            </div>
          )}
          {bodyPreview && (
            <p className="line-clamp-4 rounded-row border border-rule bg-ground px-3 py-2 text-xs leading-relaxed text-text [overflow-wrap:anywhere]">
              {bodyPreview}
            </p>
          )}
        </div>

        <div className="mt-4 flex flex-wrap justify-end gap-2">
          <Button variant="secondary" busy={ingesting} onClick={() => void handleImportToLibrary()}>
            <BookPlus size={14} aria-hidden="true" />
            {payload.url ? "网页一键入库" : "前往资料库入库"}
          </Button>
          <Button onClick={handleAskInChat}>
            <MessageSquarePlus size={14} aria-hidden="true" />
            直接向 AI 提问
          </Button>
        </div>
      </div>
    </div>
  );
}
