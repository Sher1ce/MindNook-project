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
  const [confirmAction, setConfirmAction] = useState<{ kind: "archive" | "delete"; subject: Subject } | null>(null);
  const [busy, setBusy] = useState(false);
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
      await api.deleteSubject(subject.id);
      await reload();
    } catch (error) {
      toast(error);
      throw error;
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader
        title="学科档案"
        primaryAction={<Button onClick={() => setEditor("new")}><Plus size={16} aria-hidden="true" />新建学科</Button>}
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
        <SubjectArchiveList
          groups={groups}
          metrics={metrics}
          courses={coursesBySubject}
          collapsedGroups={collapsedGroups}
          onToggleGroup={(id) => setCollapsedGroups((old) => toggleValue(old, id))}
          expandedCourses={expandedCourses}
          onToggleCourses={(id) => setExpandedCourses((old) => toggleValue(old, id))}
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
          title={confirmAction.kind === "archive" ? "生成学科归档" : "删除学科"}
          confirmLabel={confirmAction.kind === "archive" ? "开始生成" : "确认删除"}
          danger={confirmAction.kind === "delete"}
          description={confirmAction.kind === "archive"
            ? `为“${confirmAction.subject.name}”生成学科归档？预计耗时 1–3 分钟，可离开页面，任务会在后台继续。`
            : `确定删除学科“${confirmAction.subject.name}”？资料不会被删除，将移至未分类。`}
          onClose={() => setConfirmAction(null)}
          onConfirm={() => confirmAction.kind === "archive"
            ? startArchive(confirmAction.subject)
            : remove(confirmAction.subject)}
        />
      )}
    </>
  );
}
