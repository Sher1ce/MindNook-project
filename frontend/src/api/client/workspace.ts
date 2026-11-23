import { json, request } from "./core";

export const workspaceApi = {
  workspaceFiles: (subdir = "") =>
    request<{ files: string[] }>(`/workspace/files${subdir ? `?subdir=${encodeURIComponent(subdir)}` : ""}`),
  workspaceRead: (path: string) =>
    request<{ path: string; content: string }>(`/workspace/file?path=${encodeURIComponent(path)}`),
  workspaceWrite: (path: string, content: string) =>
    request<{ path: string; ok: boolean }>("/workspace/file", json("PUT", { path, content })),
  workspaceDelete: (path: string) =>
    request<{ path: string; ok: boolean }>(`/workspace/file?path=${encodeURIComponent(path)}`, { method: "DELETE" }),
};
