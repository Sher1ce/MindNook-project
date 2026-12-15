import { useCallback, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, FolderOpen, Plus } from "lucide-react";
import { api } from "../api/client";
import type { ArchiveJob, Subject } from "../api/types";
import { ArchiveDialog, startOrResumeArchive } from "../components/ArchiveDialog";
import { ArchiveHistory } from "../components/ArchiveHistory";
import { Button } from "../components/Button";
import { ConfirmActionDialog } from "../components/ConfirmActionDialog";
import { EmptyState } from "../components/EmptyState";
import { PageHeader } from "../components/PageHeader";
import { Skeleton } from "../components/Skeleton";
import { SubjectModal } from "../components/SubjectModal";
import { useToast } from "../components/Toast";
import { useQuickAskRegister } from "../components/quickAsk/QuickAskContext";
import { SubjectArchiveList } from "../components/subject/SubjectArchiveList";
import { useSubjectsOverview } from "../components/subject/useSubjectsOverview";

function toggleValue(values: string[], value: string): string[] {
  return values.includes(value) ? values.filter((item) => item !== value) : [...values, value];
}

/** 学科档案：按大类浏览学科进度、资料和关联课程。 */
export function SubjectsPage() {
  const toast = useToast();
  const {
    groups, metrics, coursesBySubject, unclassified,
    loading, failed, reload, categoriesError, reloadCategories,
  } = useSubjectsOverview();
  const [editor, setEditor] = useState<Subject | "new" | null>(null);
  const [history, setHistory] = useState<Subject | null>(null);
  const [archiveJob, setArchiveJob] = useState<ArchiveJob | null>(null);
  const [confirmAction, setConfirmAction] = useState<
    | { kind: "archive" | "delete"; subject: Subject }
    | { kind: "batch-delete"; ids: string[]; count: number }
    | null
  >(null);
  const [busy, setBusy] = useState(false);
  const [selecting, setSelecting] = useState(false);
  const [selectedIds, setSelectedIds] = useState<Set<string>>(() => new Set());
  const [collapsedGroups, setCollapsedGroups] = useState<string[]>([]);
  const [expandedCourses, setExpandedCourses] = useState<string[]>([]);
  const selectedSubject = history ?? (editor === "new" ? null : editor);
  useQuickAskRegister(selectedSubject ? { subject_id: selectedSubject.id, label: selectedSubject.name } : null);
  const archiveChanged = useCallback((job: ArchiveJob) => {
    if (job.status === "ready") void reload();
  }, [reload]);
  // 归档历史回调是必填项，学科总览不依赖历史列表。
  const ignoreArchiveChange = useCallback(() => undefined, []);

  async function startArchive(subject: Subject) {
    if (!subject.document_count || busy) return;
    setBusy(true);
    try {
      const job = await startOrResumeArchive(subject.id, toast);
      setArchiveJob(job);
      archiveChanged(job);
    } catch (error) {
      toast(error);
      throw error;
    } finally {
      setBusy(false);
    }
  }

  async function remove(subject: Subject) {
    if (busy) return;
    setBusy(true);
    try {
      await api.deleteSubjectsWithDocuments([subject.id], subject.document_count);
      await reload();
    } catch (error) {
      toast(error);
      throw error;
    } finally {
      setBusy(false);
    }
  }

  async function removeBatch(ids: string[], count: number) {
    if (!ids.length || busy) return;
    setBusy(true);
    try {
      await api.deleteSubjectsWithDocuments(ids, count);
      toast(`已删除 ${ids.length} 个学科`, "success");
      setSelectedIds(new Set());
      setSelecting(false);
      await reload();
    } catch (error) {
      toast(error);
      throw error;
    } finally {
      setBusy(false);
    }
  }

  const allSubjectIds = groups.flatMap((group) => group.subjects.map((subject) => subject.id));

  return (
    <>
      <PageHeader
        title="学科档案"
        primaryAction={
          <div className="flex flex-wrap items-center gap-2">
            {allSubjectIds.length > 0 && (
              <Button
                variant="secondary"
                disabled={busy}
                onClick={() => {
                  setSelecting((prev) => {
                    if (prev) setSelectedIds(new Set());
                    return !prev;
                  });
                }}
              >
                {selecting ? "完成" : "批量管理"}
              </Button>
            )}
            <Button onClick={() => setEditor("new")}><Plus size={16} aria-hidden="true" />新建学科</Button>
          </div>
        }
        overflowActions={<>
          <button onClick={() => setCollapsedGroups([])}>展开全部大类</button>
          <button onClick={() => setCollapsedGroups(groups.map((group) => group.id))}>收起全部大类</button>
        </>}
      />
      {categoriesError && !loading && !failed && (
        <p role="status" className="mb-4 flex flex-wrap items-center gap-2 text-[13px] text-warning">
          分类加载失败，学科暂按「未分类学科」展示。
          <button type="button" className="underline underline-offset-4" onClick={reloadCategories}>重试</button>
        </p>
      )}
      {!loading && !failed && unclassified && unclassified.count > 0 && (
        <Link
          to="/library?subject=none"
          className="mb-4 flex min-h-11 items-center gap-3 rounded-panel border border-line bg-ground px-4 text-[13px] hover:border-control"
        >
          <FolderOpen size={16} aria-hidden="true" className="shrink-0 text-muted" />
          <span className="min-w-0 flex-1 break-words">未分类资料</span>
          <span className="num shrink-0 text-muted">{unclassified.count}{unclassified.capped ? "+" : ""} 份</span>
          <ArrowRight size={16} aria-hidden="true" className="shrink-0 text-muted" />
        </Link>
      )}
      {loading ? (
        <Skeleton rows={3} rowClassName="h-40 !rounded-panel" className="grid !space-y-0 gap-3 sm:grid-cols-2 xl:grid-cols-3" label="加载学科中…" />
      ) : failed ? (
        <EmptyState
          title="学科加载失败"
          description="网络或服务暂时不可用，重试一次即可。"
          action={<Button variant="secondary" onClick={reload}>重试</Button>}
        />
      ) : !groups.length ? (
        <EmptyState
          title="还没有学科"
          description="先建一个学科，把资料、知识点和课程收进来。"
          action={<Button variant="secondary" onClick={() => setEditor("new")}><Plus size={16} aria-hidden="true" />新建学科</Button>}
        />
      ) : (
        <>
          {selecting && (
            <div className="mb-4 flex flex-wrap items-center justify-between gap-2 rounded-panel border border-line bg-surface px-4 py-2.5 text-sm">
              <div className="flex flex-wrap items-center gap-3">
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => setSelectedIds(new Set(allSubjectIds))}
                  className="text-xs font-medium text-accent hover:underline"
                >
                  全选当前（{allSubjectIds.length}）
                </button>
                <button
                  type="button"
                  disabled={busy || selectedIds.size === 0}
                  onClick={() => setSelectedIds(new Set())}
                  className="text-xs text-muted hover:text-text disabled:opacity-40"
                >
                  清空
                </button>
                <span className="num text-xs text-muted">已选 {selectedIds.size} 项</span>
              </div>
              <Button
                variant="secondary"
                className="!min-h-8 !py-1 text-xs text-negative"
                disabled={busy || selectedIds.size === 0}
                onClick={() => setConfirmAction({ kind: "batch-delete", ids: Array.from(selectedIds),
                  count: groups.flatMap(g => g.subjects).reduce((sum, s) => sum + (selectedIds.has(s.id) ? s.document_count : 0), 0),
                })}
              >
                删除选中 ({selectedIds.size})
              </Button>
            </div>
          )}
          <SubjectArchiveList
            groups={groups}
            metrics={metrics}
            courses={coursesBySubject}
            collapsedGroups={collapsedGroups}
            onToggleGroup={(id) => setCollapsedGroups((old) => toggleValue(old, id))}
            expandedCourses={expandedCourses}
            onToggleCourses={(id) => setExpandedCourses((old) => toggleValue(old, id))}
            selection={{
              active: selecting,
              selectedIds,
              onToggle: (id) => {
                setSelectedIds((old) => {
                  const next = new Set(old);
                  if (next.has(id)) next.delete(id);
                  else next.add(id);
                  return next;
                });
              },
            }}
            actions={{
              busy,
              onEdit: setEditor,
              onHistory: setHistory,
              onArchive: (subject) => {
                if (subject.document_count && !busy) setConfirmAction({ kind: "archive", subject });
              },
              onDelete: (subject) => {
                if (!busy) setConfirmAction({ kind: "delete", subject });
              },
            }}
          />
        </>
      )}
      {editor && (
        <SubjectModal
          subject={editor === "new" ? undefined : editor}
          onClose={() => setEditor(null)}
          onSaved={() => void reload()}
        />
      )}
      {history && !archiveJob && (
        <ArchiveHistory subject={history} onClose={() => setHistory(null)} onView={setArchiveJob} onChanged={ignoreArchiveChange} />
      )}
      {archiveJob && (
        <ArchiveDialog key={archiveJob.id} initialJob={archiveJob} onClose={() => setArchiveJob(null)} onChanged={archiveChanged} />
      )}
      {confirmAction && (
        <ConfirmActionDialog
          title={
            confirmAction.kind === "archive"
              ? "生成学科归档"
              : confirmAction.kind === "batch-delete"
                ? `删除 ${confirmAction.ids.length} 个学科`
                : "删除学科"
          }
          confirmLabel={confirmAction.kind === "archive" ? "开始生成" : "确认删除"}
          danger={confirmAction.kind !== "archive"}
          description={
            confirmAction.kind === "archive"
              ? `为“${confirmAction.subject.name}”生成学科归档？预计耗时 1–3 分钟，可离开页面，任务会在后台继续。`
              : confirmAction.kind === "batch-delete"
                ? `确定删除选中的 ${confirmAction.ids.length} 个学科及其在资料库中的 ${confirmAction.count} 份资料？此操作无法撤销。`
                : `确定删除学科“${confirmAction.subject.name}”及其在资料库中的 ${confirmAction.subject.document_count} 份资料？此操作无法撤销。`
          }
          onClose={() => setConfirmAction(null)}
          onConfirm={() =>
            confirmAction.kind === "archive"
              ? startArchive(confirmAction.subject)
              : confirmAction.kind === "batch-delete"
                ? removeBatch(confirmAction.ids, confirmAction.count)
                : remove(confirmAction.subject)
          }
        />
      )}
    </>
  );
}
