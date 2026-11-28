import { ApiError, id, json, request } from "./core";

type DownloadFile = { blob: Blob; filename: string };

async function fileError(response: Response): Promise<ApiError> {
  const { detail } = await response.json().catch(() => ({})) ?? {};
  const message = typeof detail === "string" ? detail : detail?.message ?? detail?.code;
  return new ApiError(typeof message === "string" ? message : `下载失败（${response.status}）`, response.status);
}

function downloadFilename(header: string, fallback: string): string {
  const encoded = /(?:^|;)\s*filename\*=UTF-8'[^']*'([^;]+)/i.exec(header)?.[1];
  if (encoded) {
    try {
      return decodeURIComponent(encoded.trim()) || fallback;
    } catch {
      // 继续尝试普通文件名。
    }
  }
  const plain = /(?:^|;)\s*filename=(?:"([^"]+)"|([^;]+))/i.exec(header);
  return (plain?.[1] ?? plain?.[2])?.trim() || fallback;
}

export async function requestFile(path: string, fallback: string): Promise<DownloadFile> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, { credentials: "same-origin" });
  } catch (cause) {
    throw new ApiError("无法连接后端，请检查服务是否已启动。", 0, { cause });
  }
  if (!response.ok) throw await fileError(response);
  const filename = downloadFilename(response.headers.get("Content-Disposition") ?? "", fallback);
  return { blob: await response.blob(), filename };
}

export function downloadBlob({ blob, filename }: DownloadFile): void {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export const workspaceApi = {
  workspaceFiles: (subdir = "") =>
    request<{ files: string[] }>(`/workspace/files${subdir ? `?subdir=${encodeURIComponent(subdir)}` : ""}`),
  workspaceRead: (path: string) =>
    request<{ path: string; content: string }>(`/workspace/file?path=${encodeURIComponent(path)}`),
  workspaceDownload: (path: string): Promise<DownloadFile> =>
    requestFile(`/workspace/download?path=${id(path)}`, path.split(/[\\/]/).pop() || "工作区文件"),
  workspaceWrite: (path: string, content: string) =>
    request<{ path: string; ok: boolean }>("/workspace/file", json("PUT", { path, content })),
  workspaceDelete: (path: string) =>
    request<{ path: string; ok: boolean }>(`/workspace/file?path=${encodeURIComponent(path)}`, { method: "DELETE" }),
};
