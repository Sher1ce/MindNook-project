import { useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ArrowLeft, UploadCloud } from "lucide-react";
import { api, documentRawUrl } from "../api/client";
import type { ArchiveJob, DocumentDetail } from "../api/types";
import { ArchiveDialog, startOrResumeArchive } from "../components/ArchiveDialog";
import { Button } from "../components/Button";
import { CourseWizardModal } from "../components/CourseWizardModal";
import { EmptyState } from "../components/EmptyState";
import { ImportModal } from "../components/ImportModal";
import { KnowledgeDetails } from "../components/KnowledgeDetails";
import { MarkdownAnswer } from "../components/MarkdownAnswer";
import { Modal } from "../components/Modal";
import { Skeleton } from "../components/Skeleton";
import { useToast } from "../components/Toast";
import { LearningReportPanel } from "../components/learning/LearningReportPanel";
import { AiEnhanceCheckbox, documentFileAccept, documentFileFormats, excludeLegacyPpt } from "../components/library/LibraryUploadZone";
import { useQuickAskRegister } from "../components/quickAsk/QuickAskContext";
import { useSubjectData } from "./subject/useSubjectData";
import { ResourceState } from "./subject/ResourceState";
import { SubjectTabs, useSubjectTab } from "./subject/SubjectTabs";
import { SubjectHeader } from "./subject/SubjectHeader";
import { SubjectDocumentsTab } from "./subject/SubjectDocumentsTab";
import { SubjectKnowledgeTab } from "./subject/SubjectKnowledgeTab";
import { SubjectCoursesTab } from "./subject/SubjectCoursesTab";
import { SubjectLearningTab } from "./subject/SubjectLearningTab";
import { SubjectRecordsTab } from "./subject/SubjectRecordsTab";
import { SubjectArchivesTab } from "./subject/SubjectArchivesTab";

export function SubjectDetailPage() {
  const { subjectId = "" } = useParams();
  const navigate = useNavigate();
  const toast = useToast();
  const { tab, setTab } = useSubjectTab();
  const { subject, documents, knowledge, courses, events, dailyInsight, weeklyInsight, due, archives, eventRange, setEventRange, eventKinds, setEventKinds, eventQuery, setEventQuery } = useSubjectData(subjectId);
  const [busy, setBusy] = useState("");
  const [aiEnhance, setAiEnhance] = useState(false);
  const lock = useRef(false);
  const [actionError, setActionError] = useState("");
  const [importing, setImporting] = useState(false);
  const [wizard, setWizard] = useState(false);
  const [preview, setPreview] = useState<DocumentDetail | null>(null);
  const [pointId, setPointId] = useState<string | null>(null);
  const [archiveJob, setArchiveJob] = useState<ArchiveJob | null>(null);
  const [reportOpen, setReportOpen] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);
  const usable = (documents.data ?? []).filter(
    (document) =>
      document.status === "ready" &&
      document.chunk_count > 0 &&
      document.source_type !== "archive",
  );
  const refresh = async () => {
    await Promise.all([
      subject.reload(),
      documents.reload(),
      knowledge.reload(),
      courses.reload(),
      events.reload(),
      due.reload(),
      archives.reload(),
    ]);
    dailyInsight.reload();
    weeklyInsight.reload();
  };
  useQuickAskRegister(
    subject.data ? { subject_id: subjectId, label: subject.data.name } : null,
  );

  async function perform(label: string, action: () => Promise<void>) {
    if (lock.current) return;
    lock.current = true;
    setBusy(label);
    setActionError("");
    try {
      await action();
    } catch (cause) {
      const message =
        cause instanceof Error ? cause.message : "操作失败，请重试。";
      setActionError(message);
      toast(message);
    } finally {
      try {
        await refresh();
      } finally {
        lock.current = false;
        setBusy("");
      }
    }
  }

  async function uploadFiles(files: File[]) {
    await perform("正在准备上传资料…", async () => {
      let completed = 0;
      const failures: string[] = [];
      for (const [index, file] of files.entries()) {
        setBusy(`正在上传并解析第 ${index + 1}/${files.length} 份资料 · ${file.name}`);
        try {
          await api.uploadDocument(file, "", subjectId, { auto_classify: false, aiEnhance });
          completed++;
        } catch (cause) {
          const message = cause instanceof Error ? cause.message : "上传失败，请重试。";
          failures.push(`${file.name}（${message}）`);
        }
      }
      setBusy("正在刷新学科资料…");
      const summary = `成功导入 ${completed} 份资料，${failures.length} 份失败。`;
      if (failures.length) throw new Error(`${summary}${failures.join("；")}`);
      toast(summary, "success");
    });
  }

  function requireDocuments(action: () => void) {
    if (documents.loading) return;
    if (documents.error) {
      toast("资料加载失败，请先在资料分区重试。");
      setTab("documents");
      return;
    }
    if (!usable.length) {
      toast("请先导入资料，并等待解析完成后再生成。");
      setTab("documents");
      return;
    }
    action();
  }

  function generateKnowledge() {
    requireDocuments(
      () =>
        void perform("正在从资料生成知识点…", async () => {
          let completed = 0;
          const failures: string[] = [];
          // Each document is independent. Keep successful results if a later request fails.
          for (const document of usable) {
            try {
              await api.summarizeDocument(document.id);
              completed++;
            } catch (cause) {
              failures.push(
                `${document.title}（${cause instanceof Error ? cause.message : "生成失败"}）`,
              );
            }
          }
          setTab("knowledge");
          if (failures.length)
            throw new Error(
              `已处理 ${completed} 份资料，${failures.length} 份失败，可重试。${failures.join("；")}`,
            );
          toast(`已从 ${completed} 份资料生成知识点`, "success");
        }),
    );
  }

  function generateQuiz() {
    requireDocuments(
      () =>
        void perform("正在生成自测…", async () => {
          const quiz = await api.generateQuiz(
            usable.map((document) => document.id),
            10,
            ["single_choice", "short_answer"],
            "medium",
          );
          toast("自测已生成", "success");
          navigate(`/quiz?quiz=${encodeURIComponent(quiz.id)}`);
        }),
    );
  }

  function generateArchive() {
    requireDocuments(
      () =>
        void perform("正在创建归档任务…", async () => {
          const job = await startOrResumeArchive(subjectId, toast);
          setArchiveJob(job);
          toast("已打开学科归档任务", "success");
        }),
    );
  }

  const back = (
    <Link
      to="/subjects"
      className="mb-4 inline-flex min-h-11 items-center gap-2 text-sm text-accent"
    >
      <ArrowLeft size={16} aria-hidden="true" />
      学科档案
    </Link>
  );
  if (subject.loading && !subject.data)
    return (
      <>
        {back}
        <Skeleton label="正在加载学科详情…" rowClassName="h-32" />
      </>
    );
  if (!subject.data || subject.error)
    return (
      <>
        {back}
        <ResourceState {...subject}>
          <EmptyState title="学科不存在" />
        </ResourceState>
      </>
    );

  const uploadButton = (
    <Button
      className="min-h-12"
      disabled={!!busy}
      aria-describedby="subject-upload-formats"
      onClick={() => fileInput.current?.click()}
    >
      <UploadCloud size={16} aria-hidden="true" />
      上传资料
    </Button>
  );

  return (
    <>
      <SubjectHeader subject={subject.data} documents={documents} knowledge={knowledge} courses={courses} due={due}
        uploadButton={uploadButton} busy={busy} generateKnowledge={generateKnowledge} generateQuiz={generateQuiz}
        requireDocuments={requireDocuments} setWizard={setWizard} setImporting={setImporting} setTab={setTab}>
      <input
        ref={fileInput}
        type="file"
        className="hidden"
        aria-label="上传学科资料"
        accept={documentFileAccept}
        multiple
        disabled={!!busy}
        onChange={(event) => {
          const files = excludeLegacyPpt(event.currentTarget.files ?? [], toast);
          event.currentTarget.value = "";
          if (files.length) void uploadFiles(files);
        }}
      />
      <p id="subject-upload-formats" className="mb-2 text-sm text-muted">
        可一次选择多份资料，支持 {documentFileFormats}。
      </p>
      <div className="mb-4">
        <AiEnhanceCheckbox checked={aiEnhance} disabled={!!busy} onChange={setAiEnhance} />
      </div>
      </SubjectHeader>
      {busy && (
        <p role="status" className="mb-4 break-words text-sm text-accent">
          {busy}
        </p>
      )}
      {actionError && (
        <p
          role="alert"
          className="mb-4 break-words rounded-control bg-surface p-4 text-sm text-negative"
        >
          {actionError}
        </p>
      )}
      <SubjectTabs tab={tab} setTab={setTab} />
      {tab === "documents" && <SubjectDocumentsTab documents={documents} busy={busy} setImporting={setImporting} fileInput={fileInput} perform={perform} setPreview={setPreview} />}
      {tab === "knowledge" && <SubjectKnowledgeTab knowledge={knowledge} documents={documents} busy={busy} generateKnowledge={generateKnowledge} setPointId={setPointId} />}
      {tab === "courses" && <SubjectCoursesTab courses={courses} documents={documents} busy={busy} subjectId={subjectId} requireDocuments={requireDocuments} setWizard={setWizard} />}
      {tab === "learning" && <SubjectLearningTab courses={courses} subjectId={subjectId} setTab={setTab} />}
      {tab === "records" && <SubjectRecordsTab events={events} dailyInsight={dailyInsight} weeklyInsight={weeklyInsight} eventRange={eventRange} setEventRange={setEventRange} eventKinds={eventKinds} setEventKinds={setEventKinds} eventQuery={eventQuery} setEventQuery={setEventQuery} subjectId={subjectId} setReportOpen={setReportOpen} />}
      {tab === "archives" && <SubjectArchivesTab archives={archives} documents={documents} busy={busy} generateArchive={generateArchive} setArchiveJob={setArchiveJob} />}
      {reportOpen && (
        <LearningReportPanel key={subjectId} subjectId={subjectId} onClose={() => setReportOpen(false)} />
      )}
      {importing && (
        <ImportModal
          mode="text"
          subjectId={subjectId}
          onClose={() => setImporting(false)}
          onImported={async () => {
            toast("资料已导入当前学科", "success");
            await refresh();
          }}
        />
      )}
      {wizard && (
        <CourseWizardModal
          subjectId={subjectId}
          onClose={() => setWizard(false)}
          onCreated={(course) => {
            setWizard(false);
            toast("课程已生成", "success");
            navigate(`/courses/${encodeURIComponent(course.id)}`);
          }}
        />
      )}
      {pointId && (
        <KnowledgeDetails id={pointId} onClose={() => setPointId(null)} />
      )}
      {preview && (
        <Modal title={preview.title} onClose={() => setPreview(null)}>
          <p className="num mb-4 text-sm text-muted">
            预览 · {preview.char_count.toLocaleString()} 字
          </p>
          {preview.raw_available && (
            <a
              className="mb-4 inline-flex min-h-11 items-center text-sm text-accent underline"
              href={documentRawUrl(preview.id)}
              target="_blank"
              rel="noreferrer"
            >
              查看原文件
            </a>
          )}
          {preview.source_type === "archive" ? (
            <MarkdownAnswer content={preview.preview || "暂无可预览内容"} />
          ) : (
            <div className="whitespace-pre-wrap break-words text-sm leading-7">
              {preview.preview || "暂无可预览内容"}
            </div>
          )}
        </Modal>
      )}
      {archiveJob && (
        <ArchiveDialog
          key={archiveJob.id}
          initialJob={archiveJob}
          onClose={() => {
            setArchiveJob(null);
            void refresh();
          }}
          onChanged={() => {
            void archives.reload();
          }}
        />
      )}
    </>
  );
}
