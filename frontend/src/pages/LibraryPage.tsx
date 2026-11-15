import { ClassificationFlow } from "../components/ClassificationFlow";
import { CreateChapter, DocumentChapter } from "../components/ChapterControls";
import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { Search, Eye, Plus, Folder, BookOpen, ChevronRight } from "lucide-react";
import { api, documentRawUrl } from "../api/client";
import { imageFileError, isSupportedImage } from "../utils/imageFiles";
import type { Document, DocumentDetail, Chapter, Stats, WordbookStats, Course, KnowledgePoint } from "../api/types";
import type { CategorizedSubject } from "../api/categories";
import { documentsForSubjects } from "../api/categories";
import { Button } from "../components/Button";
import { LibraryUploadZone } from "../components/library/LibraryUploadZone";
import { LibraryEmptyState } from "../components/library/LibraryEmptyState";
import { DocumentDeleteDialog } from "../components/library/DocumentDeleteDialog";
import { DocumentMoveDialog } from "../components/library/DocumentMoveDialog";
import { Card } from "../components/Card";
import { PageHeader } from "../components/PageHeader";
import { QuoteStrip } from "../components/QuoteStrip";
import { TodayTasksCard } from "../components/TodayTasksCard";
import { WeekGoalCard } from "../components/WeekGoalCard";
import { ContinueLearningStrip } from "../components/home/ContinueLearningStrip";
import { PendingPanel } from "../components/home/PendingPanel";
import { StatTile } from "../components/StatTile";
import { Badge } from "../components/Badge";
import { Skeleton } from "../components/Skeleton";
import { Spinner } from "../components/Spinner";
import { EmptyState } from "../components/EmptyState";
import { Modal } from "../components/Modal";
import { ImportModal, type ImportMode } from "../components/ImportModal";
import { useToast } from "../components/Toast";
import { SubjectModal } from "../components/SubjectModal";
import { LibraryCategoryLayout } from "../components/category/LibraryCategoryLayout";
import { useCategoryTree } from "../hooks/useCategoryTree";
import { categorySubjectIds, findCategory } from "../utils/categories";
import { categoryMasteryPercents } from "../utils/mastery";
import { DocumentSummarySection } from "../components/DocumentSummarySection";
import { MarkdownAnswer } from "../components/MarkdownAnswer";
import { useInitialEntrance } from "../hooks/useInitialEntrance";
import { subjectStyle } from "../utils/colors";
import { useQuickAskRegister } from "../components/quickAsk/QuickAskContext";
import { ActionMenu } from "../components/ActionMenu";
import { CategoryEditDialog } from "../components/category/CategoryDialogs";
import { OnboardingGuide } from "../components/OnboardingGuide";
export function LibraryPage() {
  const toast = useToast();
  const location = useLocation();
  const navigate = useNavigate();
  const [creatingCategory, setCreatingCategory] = useState(false);
  const subjectFilters = useRef<HTMLDivElement>(null);
  const [moreSubjects, setMoreSubjects] = useState(false);
  const [params, setParams] = useSearchParams();
  const q = params.get("q") ?? "";
  const tag = params.get("tag") ?? "";
  const subjectId = params.get("subject") || undefined;
  const categoryId = params.get("category") || undefined;
  const { categories, loading: categoriesLoading, loaded: categoriesLoaded, error: categoriesError, reload: reloadCategories } = useCategoryTree();
  const activeCategory = findCategory(categories, categoryId);
  const uploadSubjectId = subjectId === "none" ? undefined : subjectId;
  const chapterId = params.get("chapter") ?? "";
  const [chapters, setChapters] = useState<Chapter[]>([]);
  const [chapterError, setChapterError] = useState("");
  const [chapterRetry, setChapterRetry] = useState(0);
  const [creatingChapter, setCreatingChapter] = useState(false);
  const [classifiedDocuments, setClassifiedDocuments] = useState<Document[]>([]);
  const [resolvedClassifications, setResolvedClassifications] = useState<string[]>([]);
  const pendingClassification = classifiedDocuments.find((d) => (d.needs_confirmation || d.classification?.needs_confirmation) && !resolvedClassifications.includes(d.id));
  const visibleDocuments = (docs: Document[]) => docs.filter((doc) => !chapterId || doc.chapter_id === chapterId);
  const [subjects, setSubjects] = useState<CategorizedSubject[]>([]);
  // 分类筛选：当前分类子树下的学科；资料/课程卡片都按它聚合。
  const categoryScope = activeCategory ? new Set(categorySubjectIds(activeCategory, subjects)) : null;
  const categoryScopeKey = categoryScope ? [...categoryScope].sort().join(",") : "";
  const [subjectsLoaded, setSubjectsLoaded] = useState(false);
  function updateSubjectScroll() {
    const strip = subjectFilters.current;
    setMoreSubjects(!!strip && strip.scrollWidth - strip.scrollLeft - strip.clientWidth > 2);
  }
  useEffect(() => {
    const strip = subjectFilters.current;
    if (!strip) return;
    const observer = new ResizeObserver(updateSubjectScroll);
    observer.observe(strip);
    updateSubjectScroll();
    return () => observer.disconnect();
  }, [subjects]);
  const [subjectsFailed, setSubjectsFailed] = useState(false);
  const [creatingSubject, setCreatingSubject] = useState(false);
  const [moving, setMoving] = useState<Document | null>(null);
  const [deleting, setDeleting] = useState<Document | null>(null);
  const activeSubject = subjects.find((subject) => subject.id === subjectId);
  const [documents, setDocuments] = useState<Document[]>([]);
  const [stats, setStats] = useState<Stats | null>(null);
  const [wordbookStats, setWordbookStats] = useState<WordbookStats | null>(null);
  const [knowledgeCount, setKnowledgeCount] = useState<number | null>(null);
  const [knowledgePoints, setKnowledgePoints] = useState<KnowledgePoint[]>([]);
  const [courses, setCourses] = useState<Course[]>([]);
  const [statsChecked, setStatsChecked] = useState(false);
  // 首页「待处理」要的是全库口径；只在不带任何筛选的那次加载里记账，避免把筛选结果当成全库。
  const [globalCounts, setGlobalCounts] = useState({ pendingConfirm: 0, failed: 0 });
  // Refresh global totals after uploads, imports and deletions as well as on entry.
  useEffect(() => {
    let live = true;
    void Promise.allSettled([api.stats(), api.wordbookStats(), api.listKnowledgePoints()]).then(([overview, words, points]) => {
      if (!live) return;
      setStats(overview.status === "fulfilled" ? overview.value : null);
      setWordbookStats(words.status === "fulfilled" ? words.value : null);
      const pointList = points.status === "fulfilled" && Array.isArray(points.value) ? points.value : [];
      setKnowledgeCount(pointList.length);
      setKnowledgePoints(pointList);
      setStatsChecked(true);
    });
    return () => { live = false; };
  }, [documents]);
  useEffect(() => {
    let live = true;
    api.courses().then((data) => { if (live) setCourses(data); }).catch(() => { if (live) setCourses([]); });
    return () => { live = false; };
  }, []);
  const [allTags, setAllTags] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const entrance = useInitialEntrance(visibleDocuments(documents).map(doc => doc.id), !loading);
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [progress, setProgress] = useState<number | null>(null);
  const [uploadFailures, setUploadFailures] = useState<{ file: File; error: string }[]>([]);
  const [refreshVersion, setRefreshVersion] = useState(0);
  // 上传 / 删除 / 移动资料都会改变分类聚合计数，刷新列表时一并刷新分类树。
  const refresh = useCallback(() => {
    setRefreshVersion((version) => version + 1); reloadCategories();
  }, [reloadCategories]);
  const [mode, setMode] = useState<ImportMode | null>(null);
  useEffect(() => {
    if (location.state?.onboardingImport !== true) return;
    setMode("text");
    // Consume the navigation intent so refresh/back never reopens the modal.
    const state = { ...location.state };
    delete state.onboardingImport;
    navigate({ pathname: location.pathname, search: location.search, hash: location.hash }, { replace: true, state });
  }, [location, navigate]);
  const [preview, setPreview] = useState<DocumentDetail | null>(null);
  const requestedDocument = params.get("document");
  const [documentError, setDocumentError] = useState("");
  const [documentRetry, setDocumentRetry] = useState(0);
  useEffect(() => {
    setPreview(null);
    setDocumentError("");
    if (!requestedDocument) return;
    let live = true;
    void api.document(requestedDocument)
      .then(document => { if (live) setPreview(document); })
      .catch(cause => { if (live) setDocumentError(cause instanceof Error ? cause.message : "资料加载失败，请重试。"); });
    return () => { live = false; };
  }, [requestedDocument, documentRetry]);
  function closePreview() {
    setPreview(null);
    setParams(previous => { const next = new URLSearchParams(previous); next.delete("document"); return next; }, { replace: true });
  }
  const [previewContent, setPreviewContent] = useState<{ text: string; char_count: number; chunk_count: number; truncated: boolean; source_type: string; filename: string | null } | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  // 资料库：选中资料优先带 subject_id，否则用当前学科筛选。
  useEffect(() => {
    if (!preview) { setPreviewContent(null); return; }
    let cancelled = false;
    setPreviewLoading(true);
    import("../api/client").then(({ documentContent }) => documentContent(preview.id))
      .then((data) => { if (!cancelled) setPreviewContent(data); })
      .catch(() => { if (!cancelled) setPreviewContent(null); })
      .finally(() => { if (!cancelled) setPreviewLoading(false); });
    return () => { cancelled = true; };
  }, [preview]);

  const quickAskSubjectId = preview
    ? (preview.subject_id ?? (subjectId === "none" ? undefined : subjectId))
    : activeSubject?.id;
  useQuickAskRegister(
    preview
      ? {
        ...(quickAskSubjectId ? { subject_id: quickAskSubjectId } : {}),
        label: `资料「${preview.title}」`,
      }
      : activeSubject
        ? { subject_id: activeSubject.id, label: `学科「${activeSubject.name}」` }
        : null,
    preview ? 2 : 1,
  );
  const fileRef = useRef<HTMLInputElement>(null);
  const generation = useRef(0);
  const loadSubjects = useCallback(async () => {
    try {
      setSubjects(await api.listSubjects());
      setSubjectsFailed(false);
      setSubjectsLoaded(true);
    } catch (error) {
      setSubjectsFailed(true);
      toast(error);
    }
  }, [toast]);
  useEffect(() => { void loadSubjects(); }, [loadSubjects]);
  useEffect(() => {
    let active = true;
    setChapters([]); setChapterError("");
    if (!uploadSubjectId) return;
    void api.listChapters(uploadSubjectId).then((data) => { if (active) setChapters(data); }).catch((error: unknown) => { if (active) setChapterError(error instanceof Error ? error.message : "章节加载失败"); });
    return () => { active = false; };
  }, [uploadSubjectId, chapterRetry]);
  function received(document: Document) {
    if (document.classification || document.needs_confirmation) setClassifiedDocuments((old) => [document, ...old.filter((d) => d.id !== document.id)]);
  }
  const reloadAll = useCallback(async () => { reloadCategories(); await loadSubjects(); }, [reloadCategories, loadSubjects]);
  const load = useCallback(async () => {
    // 分类筛选依赖分类树与学科归属，两者就绪前不发起半截请求。
    if (categoryId && (!categoriesLoaded || !subjectsLoaded)) return;
    const current = ++generation.current;
    setLoading(true);
    try {
      const docs = categoryId
        ? await documentsForSubjects(categoryScopeKey, q, tag)
        : await api.listDocuments({ q, tag, subjectId });
      if (current !== generation.current) return;
      setDocuments([...docs].sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at)));
      if (!q && !tag && !subjectId && !categoryId) {
        setGlobalCounts({
          pendingConfirm: docs.filter((doc) => doc.needs_confirmation || doc.classification?.needs_confirmation).length,
          failed: docs.filter((doc) => doc.status === "failed").length,
        });
      }
      setAllTags((old) => Array.from(new Set([...old, ...docs.flatMap((d) => d.tags)])));
      setFailed(false);
    } catch (error) {
      if (current === generation.current) {
        toast(error);
        setFailed(true);
      }
    } finally {
      if (current === generation.current) setLoading(false);
    }
  }, [q, tag, subjectId, categoryId, categoryScopeKey, categoriesLoaded, subjectsLoaded, toast]);
  useEffect(() => {
    const timer = setTimeout(() => void load(), 250);
    return () => {
      clearTimeout(timer);
      generation.current++;
    };
  }, [load, refreshVersion]);
  useEffect(() => {
    if (!documents.some((d) => d.status === "processing")) return;
    const timer = setInterval(() => void load(), 5000);
    return () => clearInterval(timer);
  }, [documents, load]);
  // 分类被删除或深链接失效时回到「全部资料」，避免主区一直空着。
  useEffect(() => {
    if (!categoryId || !categoriesLoaded) return;
    if (!findCategory(categories, categoryId)) filter("category", "");
  }, [categoryId, categoriesLoaded, categories]);
  function filter(key: string, value: string) {
    if (key === "subject") setCreatingChapter(false);
    setParams(
      (old) => {
        const next = new URLSearchParams(old);
        // 学科 / 分类是两个互斥的浏览维度：任一为空（「全部资料」）也回到全局。
        if (key === "subject") {
          next.delete("chapter");
          next.delete("category");
        }
        if (key === "category") {
          next.delete("subject");
          next.delete("chapter");
        }
        if (value) next.set(key, value);
        else next.delete(key);
        return next;
      },
      { replace: true },
    );
  }
  function clearSearchFilters() {
    setParams(
      (old) => {
        const next = new URLSearchParams(old);
        next.delete("q");
        next.delete("tag");
        return next;
      },
      { replace: true },
    );
  }
  async function upload(files: FileList | File[]) {
    if (busy) return;
    const list = Array.from(files);
    if (!list.length) return;
    if (list.some((f) => !/\.(pdf|docx|md|txt)$/i.test(f.name) && !isSupportedImage(f))) {
      toast("仅支持 PDF、Word（DOCX）、Markdown、TXT 和 PNG / JPEG / WebP / BMP 图片");
      return;
    }
    for (const file of list.filter(isSupportedImage)) {
      const error = imageFileError(file);
      if (error) { toast(`${file.name}：${error}`); return; }
    }
    setBusy(true);
    setProgress(0);
    setUploadFailures((old) => old.filter((failure) => !list.includes(failure.file)));
    try {
      for (let i = 0; i < list.length; i++) {
        try {
          received(await api.upload(list[i], "", uploadSubjectId, { auto_classify: true, ...(chapterId ? { chapter_id: chapterId } : {}) }));
        } catch (error) {
          const message = error instanceof Error ? error.message : "上传失败，请重试。";
          setUploadFailures((old) => [...old, { file: list[i], error: message }]);
          toast(`${list[i].name}：${message}`);
        }
        setProgress(Math.round(((i + 1) / list.length) * 100));
      }
      refresh();
      await loadSubjects();
    } finally {
      setBusy(false);
      setProgress(null);
      if (fileRef.current) fileRef.current.value = "";
    }
  }
  async function operate(action: () => Promise<unknown>) {
    setBusy(true);
    try {
      await action();
      refresh();
      await loadSubjects();
    } catch (error) {
      toast(error);
    } finally {
      setBusy(false);
    }
  }
  async function view(key: string) {
    setBusy(true);
    try {
      setPreview(await api.document(key));
    } catch (error) {
      toast(error);
    } finally {
      setBusy(false);
    }
  }
  const scopedCourses = categoryScope ? courses.filter((course) => Boolean(course.subject_id && categoryScope.has(course.subject_id))) : courses;
  // 分类树进度徽章：分类节点取子树下学科知识点的掌握度；没有数据（或 0%）的节点不显示。
  const categoryProgress = useMemo(
    () => categoryMasteryPercents(categories, subjects, knowledgePoints),
    [categories, subjects, knowledgePoints],
  );
  // 选中空分类时不要误导成「资料库还空着」：0 学科和 0 资料是两种不同的空态。
  const categoryEmpty = Boolean(activeCategory && subjectsLoaded && !subjectsFailed && categoryScope && categoryScope.size === 0);
  return (
    <>
      {requestedDocument && !preview && !documentError && <p role="status" className="mb-4 text-sm text-muted">正在打开资料预览…</p>}
      {documentError && <div role="alert" className="mb-4 flex flex-wrap items-center gap-3 text-sm text-negative">
        <p>{documentError}</p>
        <Button variant="secondary" onClick={() => setDocumentRetry(value => value + 1)}>重试预览</Button>
      </div>}
      <PageHeader title="首页" description="今天该学什么、从哪继续"
        primaryAction={<Link to="/subjects" className="button-primary rounded-control px-4 py-2 text-sm">开始学习</Link>}
        secondaryActions={<Button variant="secondary" disabled={busy} onClick={() => fileRef.current?.click()}>上传资料</Button>}
        overflowActions={<>
          <button disabled={busy} onClick={() => setMode("text")}>导入文本</button>
          <button disabled={busy} onClick={() => setMode("url")}>导入网页链接</button>
          <button disabled={busy} onClick={() => setMode("arxiv")}>arXiv 检索</button>
          <button onClick={() => setCreatingCategory(true)}>新建分类</button>
        </>}
      />
      <OnboardingGuide
        documentCount={stats?.documents ?? null}
        subjectCount={subjectsLoaded ? subjects.length : null}
        loading={loading || failed || subjectsFailed || !statsChecked}
        onCreateSubject={() => setCreatingSubject(true)}
        onImport={() => navigate("/library", { state: { onboardingImport: true } })}
      />
      <LibraryCategoryLayout
        categories={categories}
        loading={categoriesLoading}
        error={categoriesError}
        selectedId={activeCategory?.id ?? null}
        subjects={subjects}
        onSelect={(id) => filter("category", id ?? "")}
        onRetry={reloadCategories}
        onChanged={reloadAll}
        progress={categoryProgress}
      >
      {/* 首屏只放三块决策信息（DESIGN-SYSTEM §1）：今日任务 → 继续学习 → 待处理。 */}
      <TodayTasksCard />
      <ContinueLearningStrip courses={scopedCourses} />
      <PendingPanel
        reviewDue={stats?.review_due ?? 0}
        pendingConfirm={globalCounts.pendingConfirm}
        failedDocuments={globalCounts.failed}
      />
      {/* 总览类信息（统计 / 周目标 / 今日名言）折进 L3，默认收起。 */}
      <details className="group mb-6 rounded-panel border border-line bg-ground">
        <summary className="flex min-h-11 cursor-pointer list-none items-center gap-2 px-4 py-2 text-[13px] text-muted">
          <ChevronRight size={16} aria-hidden="true" className="shrink-0 transition-transform duration-150 group-open:rotate-90" />
          <span className="min-w-0 flex-1 truncate">学习总览 · 数量、周目标、今日名言</span>
        </summary>
        <div className="space-y-4 border-t border-line p-4">
          <QuoteStrip />
          <WeekGoalCard />
          {/* At desktop: 4 × ((available width - 3 × 16px) / 4) + 3 × 16px. */}
          <section aria-label="学习统计" aria-busy={!statsChecked} className="library-stats-grid grid grid-cols-2 gap-4 xl:grid-cols-4">
            {[
              { label: "资料数", value: stats?.documents },
              { label: "知识点数", value: typeof stats?.knowledge_points === "number" && Number.isFinite(stats.knowledge_points) ? stats.knowledge_points : knowledgeCount },
              { label: "今日待复习", value: stats?.review_due },
              { label: "生词数", value: wordbookStats?.total },
            ].map((tile, index) => <StatTile key={tile.label} {...tile} className="stagger-enter" style={{ "--enter-delay": `${180 + index * 60}ms` } as CSSProperties} />)}
          </section>
        </div>
      </details>
      {classifiedDocuments.map((document) => <div key={document.id}><p className="mb-1 text-[13px] text-muted">{document.title}</p><ClassificationFlow response={document} recordId={document.id} kind="document" automatic canConfirm={!mode && !busy && (!pendingClassification || pendingClassification.id === document.id)} onResolved={() => setResolvedClassifications((old) => [...old, document.id])} onUpdated={async () => { refresh(); await loadSubjects(); setChapterRetry((n) => n + 1); }} /></div>)}
      {subjectId ? (
        <div className="mb-6 flex flex-wrap items-center gap-4 rounded-panel border border-line bg-canvas p-5">
          <span className="text-muted">{subjectId === "none" ? <Folder size={24} /> : <BookOpen size={24} />}</span>
          <div className="min-w-0 flex-1">
            <h2 className="break-words font-semibold">{subjectId === "none" ? "未分类资料" : activeSubject?.name ?? "学科资料"}</h2>
            <p className="mt-1 break-words text-sm text-muted">{subjectId === "none" ? "尚未归入学科的资料" : activeSubject?.description}</p>
          </div>
          <Button variant="secondary" onClick={() => filter("subject", "")}>返回全部</Button>
        </div>
      ) : null}
        <div className="mb-6 flex min-w-0 items-center gap-2">
        <div ref={subjectFilters} onScroll={updateSubjectScroll} className="flex min-w-0 flex-1 items-center gap-2 overflow-x-auto pb-2" aria-label="按学科筛选">
          <Button variant="secondary" className="filter-pill shrink-0" aria-pressed={!subjectId && !categoryId} onClick={() => filter("subject", "")}>全部资料</Button>
          {subjects.map((subject) => <Button key={subject.id} variant="secondary" style={subjectStyle(subject.id)} className="filter-pill num shrink-0" aria-pressed={subjectId === subject.id} onClick={() => filter("subject", subject.id)}><span aria-hidden="true" className="subject-dot" />{subject.name}（{subject.document_count}）</Button>)}
          <Button variant="secondary" className="filter-pill shrink-0" aria-pressed={subjectId === "none"} onClick={() => filter("subject", "none")}>未分类</Button>
          <Button variant="secondary" className="shrink-0 rounded-full" onClick={() => setCreatingSubject(true)}><Plus size={14} />新建</Button>
        </div>
        {moreSubjects && <Button variant="secondary" className="mb-2 h-11 w-11 shrink-0 !px-0" aria-label="向右查看更多学科" onClick={() => subjectFilters.current?.scrollBy({ left: 240, behavior: "smooth" })}><ChevronRight size={18} /></Button>}
        </div>
      {uploadSubjectId && <div className="mb-5 flex flex-wrap gap-2" aria-label="按章节筛选">
        <Button variant="secondary" aria-pressed={!chapterId} className="filter-pill" onClick={() => filter("chapter", "")}>全部章节</Button>
        {chapters.map((chapter) => <Button key={chapter.id} variant="secondary" aria-pressed={chapterId === chapter.id} className="filter-pill" onClick={() => filter("chapter", chapter.id)}>{chapter.name}</Button>)}
        <Button variant="secondary" className="rounded-full" onClick={() => setCreatingChapter(true)}>＋新建章节</Button>
        {chapterError && <p role="alert" className="text-sm text-negative">{chapterError} <button className="transition-[transform,background-color,border-color,color,opacity] duration-150 ease-out active:scale-[0.98] disabled:active:scale-100 underline" onClick={() => setChapterRetry((n) => n + 1)}>重试</button></p>}
      </div>}
      {creatingChapter && uploadSubjectId && <CreateChapter key={uploadSubjectId} subjectId={uploadSubjectId} onClose={() => setCreatingChapter(false)} onCreated={() => { setCreatingChapter(false); setChapterRetry((n) => n + 1); }} />}
      {subjectsFailed && <p className="mb-4 text-sm text-negative">学科加载失败，<button className="transition-[transform,background-color,border-color,color,opacity] duration-150 ease-out active:scale-[0.98] disabled:active:scale-100 underline" onClick={() => void loadSubjects()}>重试</button></p>}
      <LibraryUploadZone busy={busy} progress={progress} inputRef={fileRef} onFiles={(files) => void upload(files)} />
      {uploadFailures.length > 0 && <section aria-label="上传失败的文件" className="mb-6 space-y-3">
        {uploadFailures.map((failure, index) => <div key={`${failure.file.name}-${index}`} className="flex flex-wrap items-center gap-3">
          <p role="alert" className="min-w-0 flex-1 break-words text-sm text-negative">{failure.file.name}：{failure.error}</p>
          <Button variant="secondary" disabled={busy} onClick={() => void upload([failure.file])}>重试上传</Button>
        </div>)}
      </section>}
      <div className="mb-6 flex flex-wrap items-center gap-2">
        <label className="relative min-w-0 basis-full lg:basis-0 lg:flex-1">
          <Search size={16} className="absolute left-3 top-3 text-muted" />
          <input
            aria-label="搜索资料"
            className="w-full !pl-9"
            placeholder="搜索资料…"
            value={q}
            onChange={(e) => filter("q", e.target.value)}
          />
        </label>
        <select aria-label="标签筛选" value={tag} onChange={(e) => filter("tag", e.target.value)}>
          <option value="">全部标签</option>
          {allTags.map((t) => (
            <option key={t}>{t}</option>
          ))}
        </select>
      </div>
      {loading ? (
        <Skeleton rowClassName="h-48" label="加载资料中…" />
      ) : failed ? (
        <EmptyState title="资料加载失败" action={<Button onClick={() => void load()}>重试</Button>} />
      ) : !visibleDocuments(documents).length ? (
        <LibraryEmptyState
          categoryName={activeCategory?.name} categoryEmpty={categoryEmpty} hasCategory={Boolean(activeCategory)}
          unassigned={subjectId === "none"}
          filtered={Boolean(q || tag)} onClearSearch={clearSearchFilters} onClearCategory={() => filter("category", "")}
          onUpload={() => fileRef.current?.click()} onCreateSubject={() => setCreatingSubject(true)}
        />
      ) : (
        <div className="library-doc-grid grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
          {visibleDocuments(documents).map((doc) => (
            <Card key={doc.id} {...entrance(doc.id)} interactive className={`flex min-w-0 flex-col ${entrance(doc.id).className ?? ""}`}>
              <div className="mb-3 flex items-start justify-between gap-2">
                <h2 className="min-w-0 flex-1 truncate text-sm font-medium" title={doc.title}>{doc.title}</h2>
                <div className="flex max-w-[60%] flex-wrap items-center justify-end gap-1">
                  <Badge>{doc.source_type === "archive" ? "归档" : doc.source_type === "image" ? "图片" : doc.source_type}</Badge>
                  {doc.chapter_name && <Badge>{doc.chapter_name}</Badge>}
                  {doc.subject_name && <Badge>{doc.subject_name}</Badge>}
                </div>
              </div>
              <div className="mb-3 flex items-center gap-2 text-[13px]">
                <Badge danger={doc.status === "failed"}>
                  {doc.status === "processing" ? (
                    <>
                      <Spinner />
                      处理中
                    </>
                  ) : doc.status === "failed" ? (
                    "处理失败"
                  ) : (
                    "已就绪"
                  )}
                </Badge>
                <span className="num text-muted">{doc.chunk_count} 个片段</span>
              </div>
              {doc.error && <p className="mb-2 text-[13px] text-negative">{doc.error}</p>}
              {!!doc.warnings?.length && <details className="mb-3 min-w-0 text-sm">
                <summary className="cursor-pointer text-warning focus-visible:outline focus-visible:outline-2">解析质量警告（{doc.warnings.length}）</summary>
                <ul className="mt-2 list-disc space-y-1 break-words pl-5 text-muted">
                  {doc.warnings.map((warning, index) => <li key={index}>{warning}</li>)}
                </ul>
              </details>}
              <div className="mb-3 flex flex-wrap gap-1">
                {doc.tags.map((t) => (
                  <Badge key={t}>{t}</Badge>
                ))}
              </div>
              <p className="num mb-4 text-[13px] text-muted">{new Date(doc.created_at).toLocaleString("zh-CN")}</p>
              <div className="mt-auto flex flex-wrap items-center gap-2 border-t border-line pt-3">
                <Button variant="ghost" disabled={busy} onClick={() => void view(doc.id)}><Eye size={14} />查看</Button>
                <ActionMenu label={`${doc.title} 的更多操作`}>
                  {["pdf", "arxiv", "url", "html"].includes(doc.source_type) && <Link to={`/papers?document_id=${encodeURIComponent(doc.id)}`}>论文分析</Link>}
                  <button disabled={busy || doc.status === "processing"} onClick={() => void operate(() => api.reparse(doc.id))}>重新解析</button>
                  <button disabled={busy || doc.status === "processing"} onClick={() => void operate(() => api.reindex(doc.id))}>重建索引</button>
                  <button disabled={busy || doc.status === "processing"} onClick={() => setMoving(doc)}>移动到分类</button>
                  <button disabled={busy} className="text-negative" onClick={() => setDeleting(doc)}>删除</button>
                </ActionMenu>
              </div>
            </Card>
          ))}
        </div>
      )}
      {busy && progress === null && (
        <p role="status" className="my-3 text-sm text-muted">
          <Spinner /> 操作中…
        </p>
      )}
      </LibraryCategoryLayout>
      {mode && <ImportModal mode={mode} subjectId={uploadSubjectId} onClose={() => setMode(null)} onImported={async (document) => { received(document); refresh(); await loadSubjects(); setChapterRetry((n) => n + 1); }} />}
      {creatingCategory && <CategoryEditDialog mode="create" categories={categories} parent={activeCategory} onClose={() => setCreatingCategory(false)} onSaved={reloadAll} />}
      {creatingSubject && <SubjectModal onClose={() => setCreatingSubject(false)} onSaved={() => void loadSubjects()} />}
      {moving && <DocumentMoveDialog document={moving} subjects={subjects} categories={categories} onClose={() => setMoving(null)} onMoved={async () => { refresh(); await loadSubjects(); }} />}
      {deleting && <DocumentDeleteDialog document={deleting} onClose={() => setDeleting(null)} onDeleted={async () => { refresh(); await loadSubjects(); }} />}
      {preview && (
        <Modal title={preview.title} onClose={closePreview}>
          <DocumentChapter key={preview.id} document={preview} onUpdated={(updated) => { setPreview(updated); refresh(); setChapterRetry((n) => n + 1); }} />
          <p className="num mb-3 text-[13px] text-muted">预览 · {preview.char_count.toLocaleString()} 字</p>
          {preview.source_type === "image" && preview.raw_available && (
            <img src={documentRawUrl(preview.id)} alt={preview.title} className="mb-4 max-h-96 max-w-full rounded object-contain" />
          )}
          {previewLoading ? (
            <div className="space-y-2 py-4"><Skeleton className="h-4 w-3/4" /><Skeleton className="h-4 w-full" /><Skeleton className="h-4 w-2/3" /></div>
          ) : previewContent ? (
            <>
              <div className="max-h-[62vh] overflow-y-auto rounded-row border border-line bg-canvas px-4 py-3">
                {(previewContent.filename || "").match(/\.(md|markdown|txt)$/i) || previewContent.source_type === "archive" || previewContent.source_type === "text"
                  ? <MarkdownAnswer content={previewContent.text || "暂无可预览内容"} />
                  : <div className="whitespace-pre-wrap break-words text-sm leading-7">{previewContent.text || "暂无可预览内容"}</div>}
              </div>
              <p className="num mt-2 mb-3 text-[12px] text-muted">
                全文 {previewContent.char_count.toLocaleString()} 字 · {previewContent.chunk_count} 个片段{previewContent.truncated ? "（已截断显示）" : ""}
              </p>
            </>
          ) : (
            <div className="max-h-[62vh] overflow-y-auto rounded-row border border-line bg-canvas px-4 py-3">
              <div className="whitespace-pre-wrap break-words text-sm leading-7">{preview.preview || "暂无可预览内容"}</div>
            </div>
          )}
          <DocumentSummarySection key={preview.id} document={preview} onStatus={(status) => {
            setDocuments((old) => old.map((doc) => doc.id === preview.id ? { ...doc, summary_status: status } : doc));
            setPreview((old) => old?.id === preview.id ? { ...old, summary_status: status } : old);
          }} />
        </Modal>
      )}
    </>
  );
}
