// API 客户端：数据管理域（导出 / 导入 / 备份恢复）。由 ../client（barrel）统一导出，勿从页面直接引用本文件。
import { ApiError, id, json, request } from "./core";
import type { BackupsResponse, DataImportResult, ExportInfo, ImportPrecheck } from "../types";

/** 与 core.request 相同的错误语义，但携带 multipart 表单体。 */
async function requestForm<T>(path: string, form: FormData): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api${path}`, { method: "POST", body: form });
  } catch (cause) {
    throw new ApiError("无法连接后端，请检查服务是否已启动。", 0, { cause });
  }
  let data: unknown;
  try {
    data = await response.json();
  } catch (cause) {
    throw new ApiError(
      response.ok ? "服务响应异常：无法解析 JSON 数据，请稍后重试。" : `请求失败（${response.status}）：服务未返回有效 JSON，请稍后重试。`,
      response.status,
      { cause },
    );
  }
  if (!response.ok) {
    let detail = `请求失败（${response.status}）`;
    if (data && typeof data === "object" && "detail" in data) {
      const raw = (data as { detail: unknown }).detail;
      if (typeof raw === "string" && raw.trim()) detail = raw;
      else if (raw && typeof raw === "object") {
        const record = raw as Record<string, unknown>;
        if (typeof record.message === "string" && record.message.trim()) detail = record.message;
      }
    }
    throw new ApiError(detail, response.status);
  }
  return data as T;
}

/** 从 Content-Disposition 提取文件名；导出包名为 ASCII（export-时间戳.zip），解析失败时回退。 */
function filenameFromDisposition(disposition: string | null, fallback: string): string {
  if (!disposition) return fallback;
  const star = /filename\*=(?:UTF-8'')?([^;]+)/i.exec(disposition);
  if (star?.[1]) {
    try {
      return decodeURIComponent(star[1].trim().replace(/^"|"$/g, ""));
    } catch {
      // 编码异常时继续尝试普通 filename。
    }
  }
  const plain = /filename="?([^";]+)"?/i.exec(disposition);
  return plain?.[1]?.trim() || fallback;
}

export const dataPortabilityApi = {
  exportInfo: () => request<ExportInfo>("/data/export/info"),

  /** 生成一致性 ZIP 并返回下载内容；导出包同时保留在本地备份目录。 */
  exportData: async (): Promise<{ blob: Blob; filename: string }> => {
    let response: Response;
    try {
      response = await fetch("/api/data/export", { method: "POST", credentials: "same-origin" });
    } catch (cause) {
      throw new ApiError("无法连接后端，请检查服务是否已启动。", 0, { cause });
    }
    if (!response.ok) {
      let detail = `导出失败（${response.status}），请重试。`;
      try {
        const data: unknown = await response.json();
        if (data && typeof data === "object" && "detail" in data && typeof (data as { detail: unknown }).detail === "string") {
          detail = (data as { detail: string }).detail;
        }
      } catch {
        // 保留状态码兜底文案。
      }
      throw new ApiError(detail, response.status);
    }
    const contentType = (response.headers.get("Content-Type") ?? "").toLowerCase();
    if (!contentType.includes("zip") && contentType !== "application/octet-stream") {
      throw new ApiError("导出失败：服务返回了未知文件格式。", response.status);
    }
    const blob = await response.blob();
    const filename = filenameFromDisposition(
      response.headers.get("Content-Disposition"),
      `study-agent-export-${new Date().toISOString().slice(0, 10)}.zip`,
    );
    return { blob, filename };
  },

  /** confirm=false 只做完整预检（dry-run）；confirm=true 执行导入（导入前自动备份当前数据）。 */
  importData: (file: File, confirm: boolean) => {
    const form = new FormData();
    form.append("file", file);
    form.append("confirm", String(confirm));
    return requestForm<ImportPrecheck | DataImportResult>("/data/import", form);
  },

  listBackups: () => request<BackupsResponse>("/data/backups"),

  /** confirm=true 按备份名恢复；恢复前自动备份当前数据，失败可回滚。 */
  restoreBackup: (name: string, confirm: boolean) =>
    request<DataImportResult>(`/data/backups/${id(name)}/restore?confirm=${confirm}`, json("POST")),
};
