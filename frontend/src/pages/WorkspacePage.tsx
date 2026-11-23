import { useCallback, useEffect, useState } from "react";
import { Download, Eye, FileText, FolderLock, Pencil, Plus, Printer, Save, Trash2 } from "lucide-react";
import { api } from "../api/client";
import { Button } from "../components/Button";
import { ConfirmActionDialog } from "../components/ConfirmActionDialog";
import { MarkdownAnswer } from "../components/MarkdownAnswer";
import { PageHeader } from "../components/PageHeader";
import { useToast } from "../components/Toast";

export function WorkspacePage() {
  const toast = useToast();
  const [files, setFiles] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [selected, setSelected] = useState<string | null>(null);
  const [content, setContent] = useState("");
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [mode, setMode] = useState<"preview" | "edit">("preview");
  const [newPath, setNewPath] = useState("");
  const [deleting, setDeleting] = useState<string | null>(null);

  const loadFiles = useCallback(async (selectPath?: string) => {
    setLoading(true);
    try {
      const res = await api.workspaceFiles();
      setFiles(res.files);
      const target = selectPath ?? (selected && res.files.includes(selected) ? selected : res.files[0] ?? null);
      if (target) {
        const doc = await api.workspaceRead(target);
        setSelected(doc.path);
        setContent(doc.content);
        setDirty(false);
      } else {
        setSelected(null);
        setContent("");
        setDirty(false);
      }
    } catch (err) {
      toast(err);
    } finally {
      setLoading(false);
    }
  }, [selected, toast]);

  useEffect(() => {
    void loadFiles();
    // 仅在首次挂载拉取工作区文件列表。
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function openFile(path: string) {
    try {
      const doc = await api.workspaceRead(path);
      setSelected(doc.path);
      setContent(doc.content);
      setDirty(false);
    } catch (err) {
      toast(err);
    }
  }

  async function saveCurrent() {
    if (!selected || saving) return;
    setSaving(true);
    try {
      await api.workspaceWrite(selected, content);
      setDirty(false);
      toast("已保存至受控学习工作区。", "success");
    } catch (err) {
      toast(err);
    } finally {
      setSaving(false);
    }
  }

  async function createNewFile() {
    const raw = newPath.trim();
    if (!raw) return;
    const target = /\.(md|txt|json|html)$/i.test(raw) ? raw : `${raw}.md`;
    const initial = `# ${target.replace(/\.(md|txt|json|html)$/i, "")}\n\n`;
    try {
      await api.workspaceWrite(target, initial);
      setNewPath("");
      setMode("edit");
      await loadFiles(target);
      toast(`已创建 ${target}`, "success");
    } catch (err) {
      toast(err);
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
    const url = URL.createObjectURL(new Blob([content], { type: "text/markdown;charset=utf-8" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  return (
    <div className="mx-auto max-w-6xl space-y-5 px-4 py-6 sm:px-6 print:max-w-none print:p-0">
      <div className="print:hidden">
        <PageHeader
          title="学习工作区"
          description="仅限专属工作区目录内安全读写学习笔记（支持 A4 打印排版与公式渲染）"
        />
      </div>

      <div className="grid gap-4 lg:grid-cols-[270px_1fr] print:block">
        <aside className="space-y-3 rounded-card border border-line bg-card p-3.5 print:hidden">
          <div className="flex items-center gap-1.5 rounded-row bg-ground/70 px-2.5 py-1.5 text-xs text-muted">
            <FolderLock size={14} className="shrink-0 text-accent" />
            <span>单根目录沙箱保护中</span>
          </div>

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
                  onClick={() => void openFile(file)}
                  className="flex min-w-0 flex-1 items-center gap-2 px-2.5 py-2 text-left text-xs"
                  title={file}
                >
                  <FileText size={13} className="shrink-0 opacity-75" />
                  <span className="truncate">{file}</span>
                </button>
                <button
                  type="button"
                  aria-label={`删除 ${file}`}
                  onClick={() => setDeleting(file)}
                  className="flex h-6 w-6 shrink-0 items-center justify-center rounded text-muted opacity-0 transition-opacity hover:text-negative group-hover:opacity-100"
                >
                  <Trash2 size={12} />
                </button>
              </div>
            ))}
          </div>
        </aside>

        <section className="min-h-[520px] rounded-card border border-line bg-card p-5 print:border-0 print:bg-white print:p-0 print:shadow-none">
          {!selected ? (
            <div className="flex h-full min-h-[420px] flex-col items-center justify-center text-center text-sm text-muted">
              <p>选择左侧笔记查看或编辑，支持直接排版打印。</p>
            </div>
          ) : (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-3 print:hidden">
                <div className="min-w-0">
                  <h2 className="truncate text-sm font-semibold text-text">
                    {selected}
                    {dirty && <span className="ml-2 text-xs font-normal text-warning">（未保存）</span>}
                  </h2>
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
                <textarea
                  value={content}
                  onChange={(e) => {
                    setContent(e.target.value);
                    setDirty(true);
                  }}
                  className="min-h-[440px] w-full resize-y rounded-control border border-line bg-surface p-3.5 font-mono text-sm leading-6 text-text focus:border-accent focus:outline-none print:hidden"
                />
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
