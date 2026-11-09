import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import {
  ArrowLeft,
  Archive,
  BookOpen,
  Clock3,
  Download,
  FileText,
  GraduationCap,
  History,
  PlayCircle,
  UploadCloud,
} from "lucide-react";
import {
  api,
  ApiError,
  archiveMarkdownUrl,
  documentRawUrl,
} from "../api/client";
import type { ArchiveJob, DocumentDetail } from "../api/types";
import {
  ArchiveDialog,
  archiveStatus,
  startOrResumeArchive,
} from "../components/ArchiveDialog";
import { Badge } from "../components/Badge";
import { Button } from "../components/Button";
import { CourseCard } from "../components/CourseCard";
import { CourseWizardModal } from "../components/CourseWizardModal";
import { EmptyState } from "../components/EmptyState";
import { ImportModal } from "../components/ImportModal";
import { KnowledgeDetails } from "../components/KnowledgeDetails";
import {
  DailyInsightCard,
  useDailyInsight,
  useWeeklyInsight,
  WeeklyInsightCard,
} from "../components/learning/InsightsCards";
import { MarkdownAnswer } from "../components/MarkdownAnswer";
import { Modal } from "../components/Modal";
import { PageHeader } from "../components/PageHeader";
import { Skeleton } from "../components/Skeleton";
import { useToast } from "../components/Toast";
import { UnderstandingState } from "../components/UnderstandingState";
import { LearningNoteSources } from "../components/LearningNoteSources";
import { LearningReportPanel } from "../components/learning/LearningReportPanel";
import { useQuickAskRegister } from "../components/quickAsk/QuickAskContext";
import {
  formatLearningTime,
  learningEventLabel,
  learningEventSummary,
  learningEventTone,
  LEARNING_EVENT_LABELS,
} from "../utils/learning";

const fetchSubject = async (id: string) => {
  const subject = (await api.listSubjects()).find((item) => item.id === id);
  if (!subject)
    throw new ApiError("学科不存在或已被删除，请返回学科档案。", 404);
  return subject;
};
const fetchDocuments = (id: string) => api.listDocuments({ subjectId: id });
const fetchKnowledge = (id: string) =>
  api.listKnowledgePoints({ subject_id: id });
const fetchCourses = async (id: string) =>
  (await api.courses()).filter((course) => course.subject_id === id);
const fetchDue = async (id: string) =>
  (await api.reviewSubjects()).find((item) => item.id === id)?.due_today ?? 0;

function useSubjectResource<T>(
  id: string,
  fetchData: (id: string) => Promise<T>,
) {
  const [data, setData] = useState<T | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const generation = useRef(0);
  const reload = useCallback(async () => {
    const current = ++generation.current;
    setLoading(true);
    setError("");
    try {
      const result = await fetchData(id);
      if (current === generation.current) setData(result);
    } catch (cause) {
      if (current === generation.current)
        setError(cause instanceof Error ? cause.message : "加载失败，请重试。");
    } finally {
      if (current === generation.current) setLoading(false);
    }
  }, [id, fetchData]);
  useEffect(() => {
    setData(null);
    void reload();
    return () => {
      generation.current++;
    };
  }, [reload]);
  return { data, loading, error, reload };
}

function ResourceState({
  loading,
  error,
  reload,
  children,
}: {
  loading: boolean;
  error: string;
  reload: () => Promise<void>;
  children: ReactNode;
}) {
  if (loading) return <Skeleton label="正在加载学科内容…" />;
  if (error)
    return (
      <div role="alert">
        <EmptyState
          title="内容加载失败"
          description={error}
          action={
            <Button
              className="min-h-11"
              variant="secondary"
              onClick={() => void reload()}
            >
              重试
            </Button>
          }
        />
      </div>
    );
  return <>{children}</>;
}

const tabs = [
  { id: "documents", label: "资料", icon: FileText },
  { id: "knowledge", label: "知识点", icon: BookOpen },
  { id: "courses", label: "课程", icon: GraduationCap },
  { id: "learning", label: "学习", icon: PlayCircle },
  { id: "records", label: "记录", icon: History },
  { id: "archives", label: "归档", icon: Archive },
] as const;

export function SubjectDetailPage() {
  const { subjectId = "" } = useParams();
  const navigate = useNavigate();
  const toast = useToast();
  const [params, setParams] = useSearchParams();
  const tab = tabs.find(item => item.id === params.get("tab"))?.id ?? "documents";
  function setTab(value: (typeof tabs)[number]["id"]) {
    setParams(previous => { const next = new URLSearchParams(previous); next.set("tab", value); return next; });
  }
  const [eventRange, setEventRange] = useState("all");
  const [eventKinds, setEventKinds] = useState<string[]>([]);
  const [eventQuery, setEventQuery] = useState("");
  const [debouncedEventQuery, setDebouncedEventQuery] = useState("");
  useEffect(() => {
    const timer = setTimeout(() => setDebouncedEventQuery(eventQuery.trim()), 300);
    return () => clearTimeout(timer);
  }, [eventQuery]);
  const since = eventRange === "all" ? undefined : new Date(
    Date.now() + 8 * 60 * 60 * 1000 - (Number(eventRange) - 1) * 24 * 60 * 60 * 1000,
  ).toISOString().slice(0, 10);
  const fetchLearningEvents = useCallback((id: string) => api.learningEvents(id, 50, {
    since, kind: eventKinds, q: debouncedEventQuery,
  }), [since, eventKinds, debouncedEventQuery]);
  const subject = useSubjectResource(subjectId, fetchSubject);
  const documents = useSubjectResource(subjectId, fetchDocuments);
  const knowledge = useSubjectResource(subjectId, fetchKnowledge);
  const courses = useSubjectResource(subjectId, fetchCourses);
  const events = useSubjectResource(subjectId, fetchLearningEvents);
  const dailyInsight = useDailyInsight(subjectId);
  const weeklyInsight = useWeeklyInsight(subjectId);
  const due = useSubjectResource(subjectId, fetchDue);
  const archives = useSubjectResource(subjectId, api.listSubjectArchives);
  const [busy, setBusy] = useState("");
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
  const learningCourse = courses.data?.[0] ?? null;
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
      await refresh();
      lock.current = false;
      setBusy("");
    }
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
      className="min-h-11"
      disabled={!!busy}
      onClick={() => fileInput.current?.click()}
    >
      <UploadCloud size={16} aria-hidden="true" />
      导入资料
    </Button>
  );
  const stats = [
    {
      label: "资料数",
      value: documents.data?.length ?? subject.data.document_count,
      error: documents.error,
      loading: documents.loading,
      reload: documents.reload,
    },
    {
      label: "知识点数",
      value: knowledge.data?.length,
      error: knowledge.error,
      loading: knowledge.loading,
      reload: knowledge.reload,
    },
    {
      label: "课程数",
      value: courses.data?.length,
      error: courses.error,
      loading: courses.loading,
      reload: courses.reload,
    },
    {
      label: "到期复习数",
      value: due.data,
      error: due.error,
      loading: due.loading,
      reload: due.reload,
    },
  ];

  return (
    <>
      {back}
      <PageHeader
        title={subject.data.name}
        description={
          subject.data.description ||
          "导入这门学科的资料，逐步建立知识点与课程。"
        }
        actions={
          <>
            <Button
              className="min-h-11"
              disabled={!!busy}
              onClick={() => fileInput.current?.click()}
            >
              <UploadCloud size={16} aria-hidden="true" />
              上传资料
            </Button>
            <Button
              className="min-h-11"
              variant="secondary"
              disabled={!!busy || documents.loading}
              onClick={generateKnowledge}
            >
              生成知识点
            </Button>
            <Button
              className="min-h-11"
              variant="secondary"
              disabled={!!busy || documents.loading}
              onClick={() => requireDocuments(() => setWizard(true))}
            >
              生成课程
            </Button>
            <Button
              className="min-h-11"
              variant="secondary"
              disabled={!!busy || documents.loading}
              onClick={generateQuiz}
            >
              生成自测
            </Button>
          </>
        }
      />
      <input
        ref={fileInput}
        type="file"
        className="hidden"
        aria-label="上传学科资料"
        accept=".pdf,.docx,.md,.txt,.png,.jpg,.jpeg,.webp,.bmp"
        onChange={(event) => {
          const file = event.target.files?.[0];
          event.target.value = "";
          if (file)
            void perform("正在上传并解析资料…", async () => {
              await api.upload(file, "", subjectId, { auto_classify: false });
              toast("资料已导入当前学科", "success");
            });
        }}
      />
      <dl className="mb-6 grid grid-cols-2 gap-4 rounded-panel border border-line bg-ground p-4 sm:grid-cols-4 sm:p-6">
        {stats.map((stat) => (
          <div key={stat.label} className="min-w-0">
            <dt className="text-sm text-muted">{stat.label}</dt>
            <dd className="num mt-2 text-2xl text-text">
              {stat.loading ? (
                <span className="text-sm text-muted">加载中…</span>
              ) : stat.error ? (
                <button
                  className="min-h-11 text-sm text-negative underline"
                  title={stat.error}
                  onClick={() => void stat.reload()}
                >
                  加载失败，重试
                </button>
              ) : (
                (stat.value ?? "—")
              )}
            </dd>
          </div>
        ))}
      </dl>
      {busy && (
        <p role="status" className="mb-4 text-sm text-accent">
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
      <nav
        aria-label="学科内容分区"
        className="mb-6 flex gap-1 overflow-x-auto border-b border-line pb-2 sm:grid sm:grid-cols-6 sm:gap-2"
      >
        {tabs.map(({ id, label, icon: Icon }) => (
          <Button
            key={id}
            variant={tab === id ? "primary" : "ghost"}
            className="min-h-11 shrink-0 !gap-1 !px-3 sm:!px-2"
            aria-current={tab === id ? "true" : undefined}
            aria-controls={`subject-${id}`}
            onClick={() => setTab(id)}
          >
            <Icon
              size={16}
              className="hidden shrink-0 sm:block"
              aria-hidden="true"
            />
            {label}
          </Button>
        ))}
      </nav>
      {tab === "documents" && (
        <section id="subject-documents" aria-label="资料">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-lg font-medium">学科资料</h2>
            <Button
              className="min-h-11"
              variant="ghost"
              disabled={!!busy}
              onClick={() => setImporting(true)}
            >
              粘贴文本导入
            </Button>
          </div>
          <ResourceState {...documents}>
            {!documents.data?.length ? (
              <EmptyState
                title="还没有学习资料"
                description="导入讲义、教材或笔记，再从资料中生成知识点与课程。"
                action={uploadButton}
              />
            ) : (
              <ul className="divide-y divide-line rounded-panel border border-line bg-ground">
                {documents.data.map((document) => (
                  <li
                    key={document.id}
                    className="flex min-w-0 flex-col gap-4 p-4 sm:flex-row sm:items-center sm:justify-between"
                  >
                    <div className="min-w-0">
                      <h3 className="break-words text-base font-medium">
                        {document.title}
                      </h3>
                      <div className="mt-2 flex flex-wrap items-center gap-2 text-sm text-muted">
                        <Badge
                          tone={
                            document.status === "failed"
                              ? "negative"
                              : document.status === "ready"
                                ? "positive"
                                : "warning"
                          }
                        >
                          {document.status === "ready"
                            ? "已就绪"
                            : document.status === "failed"
                              ? "解析失败"
                              : "解析中"}
                        </Badge>
                        <span>
                          {document.source_type.toUpperCase()} ·{" "}
                          {document.chunk_count} 个片段
                        </span>
                      </div>
                      {document.error && (
                        <p className="mt-2 break-words text-sm text-negative">
                          {document.error}
                        </p>
                      )}
                    </div>
                    <div className="flex shrink-0 flex-wrap gap-2">
                      <Button
                        className="min-h-11 !px-3"
                        variant="secondary"
                        disabled={!!busy}
                        onClick={() =>
                          void perform("正在加载资料…", async () =>
                            setPreview(await api.document(document.id)),
                          )
                        }
                      >
                        查看
                      </Button>
                      <Button
                        className="min-h-11 !px-3"
                        variant="ghost"
                        disabled={!!busy || document.status === "processing"}
                        onClick={() =>
                          void perform("正在重建索引…", async () => {
                            await api.reindex(document.id);
                            toast("资料索引已重建", "success");
                          })
                        }
                      >
                        重建索引
                      </Button>
                      <Button
                        className="min-h-11 !px-3"
                        variant="ghost"
                        disabled={!!busy || document.status === "processing"}
                        onClick={() =>
                          void perform("正在重新解析…", async () => {
                            await api.reparse(document.id);
                            toast("资料已重新解析", "success");
                          })
                        }
                      >
                        重新解析
                      </Button>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </ResourceState>
        </section>
      )}
      {tab === "knowledge" && (
        <section id="subject-knowledge" aria-label="知识点">
          <h2 className="mb-4 text-lg font-medium">知识点与理解状态</h2>
          <ResourceState {...knowledge}>
            {!knowledge.data?.length ? (
              <EmptyState
                title="还没有知识点"
                description="从已解析的资料提炼知识点，记录从未接触到熟练掌握的五级理解状态。"
                action={
                  <Button
                    className="min-h-11"
                    disabled={!!busy || documents.loading}
                    onClick={generateKnowledge}
                  >
                    从资料生成
                  </Button>
                }
              />
            ) : (
              <ul className="divide-y divide-line rounded-panel border border-line bg-ground">
                {knowledge.data.map((point) => (
                  <li
                    key={point.id}
                    className="flex min-w-0 flex-wrap items-center justify-between gap-4 p-4"
                  >
                    <div className="min-w-0 flex-1">
                      <button
                        className="min-h-11 break-words text-left text-base font-medium text-accent hover:underline"
                        onClick={() => setPointId(point.id)}
                      >
                        {point.name}
                      </button>
                      <p className="break-words text-sm text-muted">
                        {point.summary || "点击查看解析与来源资料"}
                      </p>
                    </div>
                    <UnderstandingState
                      status={point.understanding_status}
                      mastery={point.mastery}
                    />
                  </li>
                ))}
              </ul>
            )}
          </ResourceState>
        </section>
      )}
      {tab === "courses" && (
        <section id="subject-courses" aria-label="课程">
          <h2 className="mb-4 text-lg font-medium">课程与学习进度</h2>
          <ResourceState {...courses}>
            {!courses.data?.length ? (
              <EmptyState
                title="还没有课程"
                description="选择本学科资料，设置学习目标和学时，生成可逐课学习的课程。"
                action={
                  <Button
                    className="min-h-11"
                    disabled={!!busy || documents.loading}
                    onClick={() => requireDocuments(() => setWizard(true))}
                  >
                    生成课程
                  </Button>
                }
              />
            ) : (
              <div className="grid gap-4 sm:grid-cols-2">
                {courses.data.map((course) => (
                  <CourseCard key={course.id} course={course} />
                ))}
              </div>
            )}
          </ResourceState>
        </section>
      )}
      {tab === "learning" && (
        <section id="subject-learning" aria-label="学习">
          <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_300px]">
            <div className="min-w-0 rounded-panel border border-line bg-ground p-5 sm:p-6">
              <p className="flex items-center gap-2 text-[13px] text-muted">
                <PlayCircle size={16} aria-hidden="true" className="text-accent" />
                逐块学习
              </p>
              <h2 className="mt-2 max-w-[28ch] break-words text-2xl font-normal text-text">
                从一块讲义开始
              </h2>
              <p className="mt-2 max-w-[52ch] text-[13px] leading-6 text-muted">
                助教先讲一块，再配几道题。提交后看判分、错因和易错点，
                答错可以再试一次，也可以请助教换个讲法。学完一块，继续下一块。
              </p>
              <div className="mt-5 flex flex-wrap gap-2">
                <Button
                  className="min-h-11"
                  onClick={() => navigate(`/learning/${encodeURIComponent(subjectId)}`)}
                >
                  <PlayCircle size={16} aria-hidden="true" />
                  开始学习
                </Button>
                <Button
                  className="min-h-11"
                  variant="secondary"
                  onClick={() => setTab("courses")}
                >
                  课程与进度
                </Button>
              </div>
              <div className="mt-5 border-t border-line pt-4">
                {courses.loading ? (
                  <p role="status" className="text-[13px] text-muted">正在读取课程…</p>
                ) : learningCourse ? (
                  <p className="break-words text-[13px] leading-6 text-muted">
                    当前课程：<span className="text-text">{learningCourse.title}</span>
                    <span className="num ml-2">
                      {learningCourse.completed_lessons} / {learningCourse.total_lessons} 课时完成
                    </span>
                  </p>
                ) : (
                  <p className="break-words text-[13px] leading-6 text-muted">
                    还没有课程。先到课程页生成课程，再回来逐块学习。
                  </p>
                )}
              </div>
            </div>
            <aside className="min-w-0 rounded-panel border border-line bg-surface p-5">
              <h3 className="text-sm font-semibold text-text">学习方式</h3>
              <ol className="mt-3 space-y-3">
                {[
                  "讲义：按小节切块，跟着助教的节奏读。",
                  "练习：每块配 1–3 题，提交后立刻反馈。",
                  "记录：作答、对错与用时自动写进学科档案。",
                ].map((item, index) => (
                  <li key={item} className="flex min-w-0 items-start gap-2.5 text-[13px] leading-6 text-muted">
                    <span
                      aria-hidden="true"
                      className="num mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full border border-control text-[11px] text-text"
                    >
                      {index + 1}
                    </span>
                    <span className="min-w-0 break-words">{item}</span>
                  </li>
                ))}
              </ol>
            </aside>
          </div>
        </section>
      )}
      {tab === "records" && (
        <section id="subject-records" aria-label="学习记录">
          <div className="mb-4 flex flex-wrap items-end justify-between gap-2">
            <div className="min-w-0">
              <h2 className="text-lg font-medium">学习档案</h2>
              <p className="mt-1 text-[13px] text-muted">
                今日学情、本周节奏与可筛选的学习事件。
              </p>
            </div>
            <div className="flex flex-wrap gap-2">
              <Button
                className="min-h-11"
                variant="ghost"
                disabled={events.loading}
                onClick={() => {
                  void events.reload();
                  dailyInsight.reload();
                  weeklyInsight.reload();
                }}
              >
                刷新记录
              </Button>
              <Button className="min-h-11" variant="secondary" onClick={() => setReportOpen(true)}>
                <Download size={16} aria-hidden="true" />
                导出学习报告
              </Button>
            </div>
          </div>

          <div className="mb-6 grid items-stretch gap-4 sm:grid-cols-2">
            <DailyInsightCard
              data={dailyInsight.data}
              loading={dailyInsight.loading}
              error={dailyInsight.error}
              onRetry={dailyInsight.reload}
              onStart={() => navigate(`/learning/${encodeURIComponent(subjectId)}`)}
            />
            <WeeklyInsightCard
              data={weeklyInsight.data}
              loading={weeklyInsight.loading}
              error={weeklyInsight.error}
              onRetry={weeklyInsight.reload}
            />
          </div>

          <div className="mb-4 min-w-0">
            <h3 className="text-base font-medium text-text">学习事件</h3>
            <p className="mt-1 text-[13px] text-muted">
              按时间倒序排列，保留讲义、练习、笔记与小结的原始记录。
            </p>
          </div>

          <div className="mb-4 space-y-4 rounded-panel border border-line bg-ground p-4" role="search" aria-label="筛选学习记录">
            <div className="flex flex-wrap items-end gap-4">
              <label className="flex flex-col gap-2 text-sm text-muted">
                时间范围（北京时间）
                <select aria-label="记录时间范围" value={eventRange} onChange={event => setEventRange(event.target.value)} className="min-h-11 rounded-control border border-control bg-ground px-3 text-base text-text">
                  <option value="1">今天</option><option value="7">近 7 天</option><option value="30">近 30 天</option><option value="all">全部</option>
                </select>
              </label>
              <label className="flex min-w-0 flex-1 basis-48 flex-col gap-2 text-sm text-muted">
                关键词
                <input type="search" aria-label="记录关键词" value={eventQuery} onChange={event => setEventQuery(event.target.value)} placeholder="搜索笔记、小结或作答内容" className="min-h-11 w-full min-w-0 rounded-control border border-control bg-ground px-3 text-base text-text" />
              </label>
            </div>
            <fieldset>
              <legend className="mb-2 text-sm text-muted">记录类型（可多选，未选时显示全部）</legend>
              <div className="flex flex-wrap gap-x-4 gap-y-2">
                {Object.entries(LEARNING_EVENT_LABELS).map(([kind, label]) => <label key={kind} className="flex min-h-11 cursor-pointer items-center gap-2 text-sm text-text">
                  <input type="checkbox" checked={eventKinds.includes(kind)} className="h-4 w-4 accent-accent"
                    onChange={event => setEventKinds(previous => event.target.checked ? [...previous, kind] : previous.filter(value => value !== kind))} />{label}
                </label>)}
              </div>
            </fieldset>
            <p role="status" className="text-sm text-muted">{events.loading ? "正在筛选…" : events.error ? "筛选失败，请重试" : `共 ${events.data?.total ?? 0} 条记录，显示最近 ${events.data?.items.length ?? 0} 条`}</p>
          </div>

          <ResourceState {...events}>
            {!events.data?.items.length ? (
              <EmptyState
                title="没有符合条件的学习记录"
                description="可调整时间、类型或关键词，开始学习后的新记录也会出现在这里。"
                action={
                  <Link
                    to={`/learning/${encodeURIComponent(subjectId)}`}
                    className="button-primary inline-flex min-h-11 items-center justify-center gap-2 rounded-control px-4 text-sm font-medium"
                  >
                    <PlayCircle size={16} aria-hidden="true" />
                    开始学习
                  </Link>
                }
              />
            ) : (
              <ol className="relative ml-2 border-l border-line">
                {events.data.items.map((event) => {
                  const tone = learningEventTone(event);
                  return (
                    <li key={event.id} className="relative pb-6 pl-5 last:pb-0">
                      <span
                        aria-hidden="true"
                        className={`absolute -left-[5px] top-1.5 h-2 w-2 rounded-full ${
                          tone === "positive"
                            ? "bg-positive"
                            : tone === "negative"
                              ? "bg-negative"
                              : tone === "warning"
                                ? "bg-warning"
                                : "bg-accent"
                        }`}
                      />
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge tone={tone}>{learningEventLabel(event.kind)}</Badge>
                        <time className="num text-[12px] text-muted" dateTime={event.created_at}>
                          {formatLearningTime(event.created_at)}
                        </time>
                        {typeof event.duration_ms === "number" && event.duration_ms > 0 && (
                          <span className="flex items-center gap-1 text-[12px] text-muted">
                            <Clock3 size={12} aria-hidden="true" />
                            {Math.max(1, Math.round(event.duration_ms / 1000))} 秒
                          </span>
                        )}
                        {typeof event.score === "number" && (
                          <span className="num text-[12px] text-muted">得分 {event.score}</span>
                        )}
                      </div>
                      <p className="mt-1.5 break-words text-sm leading-6 text-text">
                        {learningEventSummary(event)}
                      </p>
                      <LearningNoteSources event={event} />
                    </li>
                  );
                })}
              </ol>
            )}
          </ResourceState>
        </section>
      )}
      {tab === "archives" && (
        <section id="subject-archives" aria-label="归档历史">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-lg font-medium">归档历史</h2>
            <Button
              className="min-h-11"
              variant="secondary"
              disabled={!!busy || documents.loading}
              onClick={generateArchive}
            >
              生成学科归档
            </Button>
          </div>
          <ResourceState {...archives}>
            {!archives.data?.length ? (
              <EmptyState
                title="还没有学科归档"
                description="将这门学科的资料汇总成归档，保留每次生成的历史记录。"
                action={
                  <Button
                    className="min-h-11"
                    disabled={!!busy || documents.loading}
                    onClick={generateArchive}
                  >
                    生成归档
                  </Button>
                }
              />
            ) : (
              <>
                <p className="mb-3 text-sm text-muted">
                  显示最近最多 20 条归档任务，可查看内容与生成进度。
                </p>
                <ul className="divide-y divide-line rounded-panel border border-line bg-ground">
                  {archives.data.map((job) => (
                    <li
                      key={job.id}
                      className="flex flex-wrap items-center justify-between gap-4 p-4"
                    >
                      <div>
                        <p className="num text-sm">
                          {new Date(job.created_at).toLocaleString("zh-CN")}
                        </p>
                        <p className="mt-1 text-sm text-muted">
                          {archiveStatus[job.status]} · {job.doc_count} 份资料
                        </p>
                        {job.error && (
                          <p className="mt-1 break-words text-sm text-negative">
                            {job.error}
                          </p>
                        )}
                      </div>
                      <div className="flex gap-2">
                        <Button
                          className="min-h-11"
                          variant="secondary"
                          onClick={() => setArchiveJob(job)}
                        >
                          查看归档
                        </Button>
                        {job.status === "ready" && (
                          <a
                            className="inline-flex min-h-11 items-center px-3 text-sm text-accent hover:underline"
                            href={archiveMarkdownUrl(job.id)}
                            download
                          >
                            下载
                          </a>
                        )}
                      </div>
                    </li>
                  ))}
                </ul>
              </>
            )}
          </ResourceState>
        </section>
      )}
      {reportOpen && (
        <LearningReportPanel key={subjectId} subjectId={subjectId} onClose={() => setReportOpen(false)} />
      )}
      {importing && (
        <ImportModal
          mode="text"
          subjectId={subjectId}
          onClose={() => setImporting(false)}
          onImported={async () => {
            toast("文本已导入当前学科", "success");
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
