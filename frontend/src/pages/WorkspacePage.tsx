import { useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Check, Download, Eye, FileText, FolderLock, Pencil, Plus, Printer, Save, Trash2, X } from "lucide-react";
import { api, downloadBlob } from "../api/client";
import { Button } from "../components/Button";
import { ConfirmActionDialog } from "../components/ConfirmActionDialog";
import { InteractiveCanvasCard } from "../components/InteractiveCanvasCard";
import { MarkdownAnswer } from "../components/MarkdownAnswer";
import { PageHeader } from "../components/PageHeader";
import { useToast } from "../components/Toast";

const isBinaryDocument = (path: string) => /\.(docx|pdf)$/i.test(path);

export function WorkspacePage({ embedded = false }: { embedded?: boolean } = {}) {
  const toast = useToast();
  const [searchParams] = useSearchParams();
  const requestedFile = searchParams.get("file");
  const [files, setFiles] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [selected, setSelected] = useState<string | null>(null);
  const [content, setContent] = useState("");
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const [mode, setMode] = useState<"preview" | "edit">("preview");
  const [newPath, setNewPath] = useState("");
  const [deleting, setDeleting] = useState<string | null>(null);
  const [selecting, setSelecting] = useState(false);
  const [selectedPaths, setSelectedPaths] = useState<Set<string>>(() => new Set());
  const [batchDeleting, setBatchDeleting] = useState(false);
  const [renaming, setRenaming] = useState(false);
  const [renameTarget, setRenameTarget] = useState("");
  const editorRef = useRef<HTMLTextAreaElement>(null);
  const openRevision = useRef(0);
  const draftsRef = useRef<Record<string, string>>({});
  const selectedRef = useRef<string | null>(null);
  const contentRef = useRef("");
  const dirtyRef = useRef(false);
  selectedRef.current = selected;
  contentRef.current = content;
  dirtyRef.current = dirty;
  const binary = selected !== null && isBinaryDocument(selected);

  const openFile = useCallback(async (path: string | null, revision = ++openRevision.current) => {
    const prevPath = selectedRef.current;
    if (prevPath && prevPath !== path) {
      if (dirtyRef.current) draftsRef.current[prevPath] = contentRef.current;
      else delete draftsRef.current[prevPath];
    }
    try {
      const doc = path && !isBinaryDocument(path) ? await api.workspaceRead(path) : null;
      if (revision !== openRevision.current) return;
      const nextPath = doc?.path ?? path;
      const hasDraft = Boolean(nextPath && Object.prototype.hasOwnProperty.call(draftsRef.current, nextPath));
      setSelected(nextPath);
      setContent(hasDraft && nextPath ? draftsRef.current[nextPath] : (doc?.content ?? ""));
      setDirty(hasDraft);
      setRenaming(false);
      if (path && isBinaryDocument(path)) setMode("preview");
      if (hasDraft && nextPath) {
        toast(`已恢复「${nextPath}」的未保存草稿。`);
      }
    } catch (err) {
      if (revision === openRevision.current) toast(err);
    }
  }, [toast]);

  const loadFiles = useCallback(async (selectPath?: string) => {
    const revision = ++openRevision.current;
    setLoading(true);
    try {
      const res = await api.workspaceFiles();
      setFiles(res.files);
      const target = selectPath ?? (selected && res.files.includes(selected) ? selected : res.files[0] ?? null);
      if (revision === openRevision.current) await openFile(target, revision);
    } catch (err) {
      toast(err);
    } finally {
      setLoading(false);
    }
  }, [openFile, selected, toast]);

  useEffect(() => {
    void loadFiles(requestedFile || undefined);
    // 仅在首次挂载拉取工作区文件列表。
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (requestedFile && files.includes(requestedFile) && selected !== requestedFile) {
      void openFile(requestedFile);
    }
  }, [files, openFile, requestedFile, selected]);

  useEffect(() => {
    const onChanged = (event: Event) => {
      const detail = (event as CustomEvent<{ path?: string }>).detail;
      void loadFiles(detail?.path || undefined);
    };
    window.addEventListener("mindnook:workspace-changed", onChanged);
    return () => window.removeEventListener("mindnook:workspace-changed", onChanged);
  }, [loadFiles]);

  async function saveCurrent() {
    if (!selected || binary || saving) return;
    setSaving(true);
    try {
      await api.workspaceWrite(selected, content);
      delete draftsRef.current[selected];
      setDirty(false);
      toast("已保存至受控学习工作区。", "success");
    } catch (err) {
      toast(err);
    } finally {
      setSaving(false);
    }
  }

  function nextUntitledPath(): string {
    const d = new Date();
    const pad = (n: number) => String(n).padStart(2, "0");
    const stamp = `${pad(d.getMonth() + 1)}${pad(d.getDate())}-${pad(d.getHours())}${pad(d.getMinutes())}${pad(d.getSeconds())}`;
    return `笔记/新笔记-${stamp}.md`;
  }

  async function createNewFile(customPath?: string) {
    const raw = (customPath ?? newPath).trim();
    const target = raw
      ? (/\.(md|txt|json|html)$/i.test(raw) ? raw : `${raw}.md`)
      : nextUntitledPath();
    if (files.includes(target)) {
      toast(`工作区已存在「${target}」，未覆盖原文件。`, "error");
      return;
    }
    const heading = target.split("/").pop()?.replace(/\.(md|txt|json|html)$/i, "") || "新笔记";
    const initial = `# ${heading}\n\n`;
    try {
      await api.workspaceWrite(target, initial);
      delete draftsRef.current[target];
      setNewPath("");
      setRenaming(false);
      setMode("edit");
      await loadFiles(target);
      requestAnimationFrame(() => editorRef.current?.focus());
      toast(`已创建 ${target}`, "success");
    } catch (err) {
      toast(err);
    }
  }

  async function renameCurrent() {
    if (!selected || binary || saving) return;
    const raw = renameTarget.trim();
    if (!raw || raw === selected) {
      setRenaming(false);
      return;
    }
    const nextPath = /\.(md|txt|json|html)$/i.test(raw) ? raw : `${raw}.md`;
    if (nextPath !== selected && files.includes(nextPath)) {
      toast(`目标文件「${nextPath}」已存在，已取消重命名以免覆盖。`, "error");
      return;
    }
    setSaving(true);
    try {
      await api.workspaceWrite(nextPath, content);
      delete draftsRef.current[selected];
      delete draftsRef.current[nextPath];
      setDirty(false);
      if (nextPath !== selected) {
        await api.workspaceDelete(selected);
      }
      setRenaming(false);
      await loadFiles(nextPath);
      toast(`已重命名为 ${nextPath}`, "success");
    } catch (err) {
      toast(err);
    } finally {
      setSaving(false);
    }
  }

  async function confirmDelete() {
    if (!deleting) return;
    try {
      await api.workspaceDelete(deleting);
      toast("已移入工作区回收站（.trash）。", "success");
      const removed = deleting;
      setDeleting(null);
      await loadFiles(selected === removed ? undefined : selected ?? undefined);
    } catch (err) {
      toast(err);
    }
  }

  function toggleSelectPath(path: string) {
    setSelectedPaths((prev) => {
      const next = new Set(prev);
      if (next.has(path)) next.delete(path);
      else next.add(path);
      return next;
    });
  }

  async function handleBatchDelete() {
    if (selectedPaths.size === 0 || batchDeleting) return;
    const targets = Array.from(selectedPaths);
    if (!window.confirm(`确定将选中的 ${targets.length} 个工作区文件移入回收站（.trash）吗？`)) return;
    setBatchDeleting(true);
    try {
      const results = await Promise.allSettled(targets.map((p) => api.workspaceDelete(p)));
      const okCount = results.filter((r) => r.status === "fulfilled").length;
      const failCount = results.length - okCount;
      if (failCount > 0) {
        toast(`已移入回收站 ${okCount} 个，${failCount} 个删除失败，请重试。`, "error");
      } else {
        toast(`已将 ${okCount} 个文件移入回收站（.trash）。`, "success");
      }
      setSelectedPaths(new Set());
      setSelecting(false);
      await loadFiles(selected && !targets.includes(selected) ? selected : undefined);
    } catch (err) {
      toast(err);
    } finally {
      setBatchDeleting(false);
    }
  }

  function exportMarkdown() {
    if (!selected) return;
    const filename = selected.split("/").pop() || "学习笔记.md";
    const pyApi = (window as Window & {
      pywebview?: { api?: { save_markdown?: (name: string, text: string) => Promise<{ saved?: boolean; cancelled?: boolean; error?: string }> } };
    }).pywebview?.api;
    if (pyApi?.save_markdown) {
      void pyApi.save_markdown(filename, content).then((res) => {
        if (res?.saved) toast("已另存为 Markdown。", "success");
        else if (res && !res.cancelled) toast(res.error || "导出失败。");
      });
      return;
    }
    downloadBlob({ filename, blob: new Blob([content], { type: "text/markdown;charset=utf-8" }) });
  }

  async function downloadCurrent() {
    if (!selected || downloading) return;
    setDownloading(true);
    try {
      downloadBlob(await api.workspaceDownload(selected));
    } catch (err) {
      toast(err);
    } finally {
      setDownloading(false);
    }
  }

  return (
    <div className={embedded ? "min-w-0" : "mx-auto max-w-6xl space-y-5 px-4 py-6 sm:px-6 print:max-w-none print:p-0"}>
      {!embedded && (
        <div className="print:hidden">
          <PageHeader
            title="学习工作区"
            description="仅限专属工作区目录内安全读写学习笔记（支持 A4 打印排版与公式渲染）"
          />
        </div>
      )}

      <div className="grid gap-4 lg:grid-cols-[270px_1fr] print:block">
        <aside className="space-y-3 rounded-panel border border-line bg-ground p-3.5 print:hidden">
          <div className="flex items-center justify-between gap-2 rounded-row bg-ground/70 px-2.5 py-1.5 text-xs text-muted">
            <div className="flex items-center gap-1.5">
              <FolderLock size={14} className="shrink-0 text-accent" />
              <span>单根目录沙箱保护中</span>
            </div>
            {files.length > 0 && (
              <button
                type="button"
                onClick={() => {
                  setSelecting((prev) => !prev);
                  setSelectedPaths(new Set());
                }}
                className={`rounded-control px-2 py-0.5 text-[11px] transition-colors ${
                  selecting ? "bg-active font-medium text-text" : "text-muted hover:bg-surface hover:text-text"
                }`}
              >
                {selecting ? "完成" : "多选"}
              </button>
            )}
          </div>

          {selecting && files.length > 0 && (
            <div className="flex items-center justify-between gap-2 rounded-row border border-line/60 bg-surface/60 px-2.5 py-1.5 text-[11px]">
              <div className="flex items-center gap-2">
                <button type="button" onClick={() => setSelectedPaths(new Set(files))} className="text-muted hover:text-text">全选</button>
                <button type="button" onClick={() => setSelectedPaths(new Set())} className="text-muted hover:text-text">清空</button>
              </div>
              <button
                type="button"
                disabled={selectedPaths.size === 0 || batchDeleting}
                onClick={() => void handleBatchDelete()}
                className="rounded-control bg-negative/10 px-2 py-0.5 font-medium text-negative hover:bg-negative/15 disabled:opacity-40"
              >
                {batchDeleting ? "删除中…" : `删除所选 (${selectedPaths.size})`}
              </button>
            </div>
          )}

          <div className="flex gap-1.5">
            <input
              type="text"
              value={newPath}
              onChange={(e) => setNewPath(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter") void createNewFile(); }}
              placeholder="高数/泰勒笔记.md"
              className="min-w-0 flex-1 rounded-control border border-line bg-surface px-2.5 py-1.5 text-xs text-text focus:border-accent focus:outline-none"
            />
            <Button variant="secondary" className="!min-h-8 !px-2.5 text-xs" onClick={() => void createNewFile()}>
              <Plus size={14} />
              新建
            </Button>
          </div>

          <div className="max-h-[420px] space-y-1 overflow-y-auto">
            {loading ? (
              <p className="px-2 py-4 text-xs text-muted">正在读取工作区…</p>
            ) : files.length === 0 ? (
              <p className="px-2 py-4 text-xs text-muted">暂无工作区文件。可在上方新建，或在对话中让 AI 帮你生成可打印笔记。</p>
            ) : files.map((file) => (
              <div
                key={file}
                className={`group flex items-center rounded-row pr-1 transition-colors ${
                  selected === file ? "bg-ground font-medium text-text" : "text-muted hover:bg-ground/60 hover:text-text"
                }`}
              >
                <button
                  type="button"
                  onClick={() => (selecting ? toggleSelectPath(file) : void openFile(file))}
                  className="flex min-w-0 flex-1 items-center gap-2 px-2.5 py-2 text-left text-xs"
                  title={file}
                >
                  {selecting ? (
                    <input
                      type="checkbox"
                      checked={selectedPaths.has(file)}
                      onChange={() => toggleSelectPath(file)}
                      onClick={(e) => e.stopPropagation()}
                      aria-label={`选择文件 ${file}`}
                      className="h-3.5 w-3.5 shrink-0 accent-accent"
                    />
                  ) : (
                    <FileText size={13} className="shrink-0 opacity-75" />
                  )}
                  <span className="truncate">{file}</span>
                </button>
                <button
                  type="button"
                  aria-label={`删除 ${file}`}
                  onClick={() => setDeleting(file)}
                  className="flex h-6 w-6 shrink-0 items-center justify-center rounded text-muted opacity-0 transition-opacity hover:text-negative focus:opacity-100 focus-visible:opacity-100 group-hover:opacity-100 group-focus-within:opacity-100"
                >
                  <Trash2 size={12} />
                </button>
              </div>
            ))}
          </div>
        </aside>

        <section className="min-h-[520px] min-w-0 rounded-panel border border-line bg-ground p-5 print:border-0 print:bg-white print:p-0 print:shadow-none">
          {!selected ? (
            <div className="flex h-full min-h-[420px] flex-col items-center justify-center gap-3 text-center text-sm text-muted">
              <p>选择左侧笔记查看或编辑，支持直接排版打印。</p>
              <Button variant="secondary" className="!min-h-8 !px-3 text-xs" onClick={() => void createNewFile()}>
                <Plus size={14} />
                新建第一篇笔记
              </Button>
            </div>
          ) : binary ? (
            <div className="space-y-3">
              <h2 className="break-words font-semibold text-text">{selected.split(/[\\/]/).pop()}</h2>
              <p className="text-sm text-muted">{/\.docx$/i.test(selected) ? "Word 文档" : "PDF 文档"}</p>
              <p className="text-sm text-muted">二进制文档不支持在线编辑，可直接下载到本地查看或打印。</p>
              <Button busy={downloading} onClick={() => void downloadCurrent()}>
                <Download size={14} aria-hidden="true" />
                下载文件
              </Button>
            </div>
          ) : (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-3 print:hidden">
                <div className="flex min-w-0 flex-1 items-center gap-1.5">
                  {renaming ? (
                    <div className="flex min-w-0 flex-1 items-center gap-1.5">
                      <input
                        type="text"
                        aria-label="重命名笔记路径"
                        value={renameTarget}
                        onChange={(e) => setRenameTarget(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter") void renameCurrent();
                          else if (e.key === "Escape") setRenaming(false);
                        }}
                        className="h-7 min-w-0 max-w-xs flex-1 rounded border border-accent bg-surface px-2 text-xs text-text focus:outline-none"
                        autoFocus
                      />
                      <button
                        type="button"
                        aria-label="确认重命名"
                        disabled={saving}
                        onClick={() => void renameCurrent()}
                        className="flex h-7 w-7 items-center justify-center rounded border border-line bg-ground text-accent hover:border-accent"
                      >
                        <Check size={13} />
                      </button>
                      <button
                        type="button"
                        aria-label="取消重命名"
                        onClick={() => setRenaming(false)}
                        className="flex h-7 w-7 items-center justify-center rounded border border-line bg-ground text-muted hover:text-text"
                      >
                        <X size={13} />
                      </button>
                    </div>
                  ) : (
                    <>
                      <h2 className="truncate text-sm font-semibold text-text">
                        {selected}
                        {dirty && <span className="ml-2 text-xs font-normal text-warning">（未保存）</span>}
                      </h2>
                      <button
                        type="button"
                        aria-label="重命名当前笔记"
                        title="重命名笔记"
                        onClick={() => {
                          setRenameTarget(selected);
                          setRenaming(true);
                        }}
                        className="flex h-6 w-6 shrink-0 items-center justify-center rounded text-muted transition-colors hover:bg-surface hover:text-text"
                      >
                        <Pencil size={12} />
                      </button>
                    </>
                  )}
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <Button
                    variant="ghost"
                    className="!min-h-8 !px-2.5 text-xs"
                    onClick={() => setMode((m) => (m === "preview" ? "edit" : "preview"))}
                  >
                    {mode === "preview" ? <Pencil size={14} /> : <Eye size={14} />}
                    {mode === "preview" ? "编辑" : "预览"}
                  </Button>
                  <Button
                    variant="secondary"
                    className="!min-h-8 !px-2.5 text-xs"
                    disabled={!dirty || saving}
                    onClick={() => void saveCurrent()}
                  >
                    <Save size={14} />
                    {saving ? "保存中…" : "保存"}
                  </Button>
                  <Button
                    variant="secondary"
                    className="!min-h-8 !px-2.5 text-xs"
                    busy={downloading}
                    onClick={() => void downloadCurrent()}
                  >
                    <Download size={14} aria-hidden="true" />
                    下载
                  </Button>
                  <Button
                    variant="secondary"
                    className="!min-h-8 !px-2.5 text-xs"
                    onClick={exportMarkdown}
                  >
                    <Download size={14} />
                    另存为 .md
                  </Button>
                  <Button
                    variant="primary"
                    className="!min-h-8 !px-3 text-xs"
                    onClick={() => window.print()}
                  >
                    <Printer size={14} />
                    打印 / 导出 PDF
                  </Button>
                </div>
              </div>

              {mode === "edit" ? (
                <>
                  <textarea
                    ref={editorRef}
                    aria-label="编辑工作区笔记正文"
                    value={content}
                    onChange={(e) => {
                      const nextVal = e.target.value;
                      setContent(nextVal);
                      setDirty(true);
                      if (selected) draftsRef.current[selected] = nextVal;
                    }}
                    className="min-h-[440px] w-full resize-y rounded-control border border-line bg-surface p-3.5 font-mono text-sm leading-6 text-text focus:border-accent focus:outline-none print:hidden"
                  />
                  {/\.html$/i.test(selected) ? null : (
                    <article className="hidden print:block prose max-w-none leading-7 text-text">
                      <MarkdownAnswer content={content} />
                    </article>
                  )}
                </>
              ) : /\.html$/i.test(selected) ? (
                <InteractiveCanvasCard source={content} />
              ) : (
                <article className="prose max-w-none leading-7 text-text">
                  <MarkdownAnswer content={content} />
                </article>
              )}
            </div>
          )}
        </section>
      </div>

      {deleting && (
        <ConfirmActionDialog
          title="移入回收站"
          description={`确定将「${deleting}」移入工作区回收站（.trash）吗？`}
          confirmLabel="移入回收站"
          danger
          onClose={() => setDeleting(null)}
          onConfirm={() => confirmDelete()}
        />
      )}
    </div>
  );
}
