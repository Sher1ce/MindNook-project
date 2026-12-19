import { CreateChapter } from "../components/ChapterControls";
import { ClassificationFlow } from "../components/ClassificationFlow";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { Search, Plus, ChevronRight, ListOrdered, SlidersHorizontal, UploadCloud } from "lucide-react";
import { api } from "../api/client";
import type { Document, Chapter, Course, DocumentScope, KnowledgePoint } from "../api/types";
import type { CategorizedSubject } from "../api/categories";
import { documentsForSubjects } from "../api/categories";
import { Button } from "../components/Button";
import { LibraryEmptyState } from "../components/library/LibraryEmptyState";
import { DocumentUploadAiToggle, documentFileAccept } from "../components/library/LibraryUploadZone";
import { withAiEnhancedUploads } from "../api/client/documents";
import { DocumentPreviewDrawer } from "../components/library/DocumentPreviewDrawer";
import { DocumentDeleteDialog } from "../components/library/DocumentDeleteDialog";
import { DocumentMoveDialog } from "../components/library/DocumentMoveDialog";
import { DocumentAssistantModal } from "../components/library/DocumentAssistantModal";
import { DuplicateMergeModal } from "../components/library/DuplicateMergeModal";
import { LargeUploadDialog } from "../components/library/LargeUploadDialog";
import { ParseQueueModal } from "../components/library/ParseQueueModal";
import { AutoOrganizeModal } from "../components/library/AutoOrganizeModal";
import { PageHeader } from "../components/PageHeader";
import { DomainSubNav, MATERIALS_NAV } from "../components/DomainSubNav";
import { Skeleton } from "../components/Skeleton";
import { Spinner } from "../components/Spinner";
import { EmptyState } from "../components/EmptyState";
import { ImportModal, type ImportMode } from "../components/ImportModal";
import { useToast } from "../components/Toast";
import { SubjectModal } from "../components/SubjectModal";
import { LibraryCategoryLayout } from "../components/category/LibraryCategoryLayout";
import { useCategoryTree } from "../hooks/useCategoryTree";
import { useDocumentGrouping } from "../hooks/useDocumentGrouping";
import { categorySubjectIds, findCategory } from "../utils/categories";
import { categoryMasteryPercents } from "../utils/mastery";
import { DocumentGroupList } from "../components/library/DocumentGroupList";
import { DocumentFilterBar } from "../components/library/DocumentFilterBar";
import { BulkActionBar } from "../components/library/BulkActionBar";
import { BulkMoveDialog } from "../components/library/BulkMoveDialog";
import { subjectStyle } from "../utils/colors";
import { useQuickAskRegister } from "../components/quickAsk/QuickAskContext";
import { CategoryEditDialog } from "../components/category/CategoryDialogs";
import { useLibraryActions } from "../components/library/useLibraryActions";
import { useLibraryFilters } from "../components/library/useLibraryFilters";
import { CourseDraftBanner } from "../components/courses/CourseDraftBanner";

export function LibraryPage() {
  const toast = useToast();
  const location = useLocation();
  const navigate = useNavigate();
  const [creatingCategory, setCreatingCategory] = useState(false);
  const subjectFilters = useRef<HTMLDivElement>(null);
  const [moreSubjects, setMoreSubjects] = useState(false);
  const [creatingChapter, setCreatingChapter] = useState(false);
  const {
    q, tag, subjectId, categoryId, chapterId, requestedDocument,
    statusFilter, typeFilter, anomalies, sort, activeFilterCount,
    filter, setSort, applyFilters, resetFilters, clearSearchFilters,
  } = useLibraryFilters(setCreatingChapter);
  const { categories, loading: categoriesLoading, loaded: categoriesLoaded, error: categoriesError, reload: reloadCategories } = useCategoryTree();
  const activeCategory = findCategory(categories, categoryId);
  const uploadSubjectId = subjectId === "none" ? undefined : subjectId;
  const [chapters, setChapters] = useState<Chapter[]>([]);
  const [chapterError, setChapterError] = useState("");
  const [chapterRetry, setChapterRetry] = useState(0);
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
  const [assisting, setAssisting] = useState<Document | null>(null);
  const [previewing, setPreviewing] = useState<Document | null>(null);
  const [deduping, setDeduping] = useState(false);
  const [autoOrganizing, setAutoOrganizing] = useState(false);
  const [queueOpen, setQueueOpen] = useState(false);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [dragOver, setDragOver] = useState(false);
  const [bulkMoving, setBulkMoving] = useState(false);
  // 课程/讲次归属由后端 /documents/scopes 反推；接口不可用时自动退回两层分组。
  const [scopes, setScopes] = useState<Map<string, DocumentScope>>(() => new Map());
  const activeSubject = subjects.find((subject) => subject.id === subjectId);
  const [documents, setDocuments] = useState<Document[]>([]);
  const [loadSeq, setLoadSeq] = useState(0);
  const hasProcessing = documents.some((d) => d.status === "processing");
  const [courses, setCourses] = useState<Course[]>([]);
  const [knowledgePoints, setKnowledgePoints] = useState<KnowledgePoint[]>([]);
  useEffect(() => {
    let live = true;
    void api.listKnowledgePoints().then((points) => {
      if (live) setKnowledgePoints(Array.isArray(points) ? points : []);
    }).catch(() => {});
    return () => { live = false; };
  }, [documents]);
  useEffect(() => {
    let live = true;
    api.courses().then((data) => { if (live) setCourses(data); }).catch(() => { if (live) setCourses([]); });
    return () => { live = false; };
  }, []);
  const [allTags, setAllTags] = useState<string[]>([]);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const [refreshVersion, setRefreshVersion] = useState(0);
  // 上传 / 删除 / 移动资料都会改变分类聚合计数，刷新列表时一并刷新分类树。
  const refresh = useCallback(() => {
    setRefreshVersion((version) => version + 1); reloadCategories();
  }, [reloadCategories]);
  // 课程归属：接口 404/失败时保持空表，分组自动退回两层。
  useEffect(() => {
    let live = true;
    void api.documentScopes({ limit: 50 })
      .then((list) => {
        if (!live) return;
        setScopes(new Map(list.map((scope) => [scope.document_id, scope])));
      })
      .catch(() => { if (live) setScopes(new Map()); }); // 404/失败：退回「学科 → 讲次」两层
    return () => { live = false; };
  }, [refreshVersion]);

  const [mode, setMode] = useState<ImportMode | null>(null);
  useEffect(() => {
    if (location.state?.onboardingImport !== true) return;
    setMode("text");
    // Consume the navigation intent so refresh/back never reopens the modal.
    const state = { ...location.state };
    delete state.onboardingImport;
    navigate({ pathname: location.pathname, search: location.search, hash: location.hash }, { replace: true, state });
  }, [location, navigate]);
  // 旧深链 ?document=<id> 仍可能来自笔记来源、今日任务等页面：统一跳到详情路由，不再开弹窗。
  useEffect(() => {
    if (requestedDocument) navigate(`/library/document/${encodeURIComponent(requestedDocument)}`, { replace: true });
  }, [requestedDocument, navigate]);

  useQuickAskRegister(
    activeSubject ? { subject_id: activeSubject.id, label: `学科「${activeSubject.name}」` } : null,
    1,
  );
  const fileRef = useRef<HTMLInputElement>(null);
  const generation = useRef({ value: 0 });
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
  const onDetailResolved = useCallback(() => {
    refresh();
    void loadSubjects();
    setChapterRetry((n) => n + 1);
  }, [refresh, loadSubjects]);
  const {
    busy, uploadState, uploadFailures, upload, operate, repairWeakPages,
    uploadItems, pendingClassification, setResolvedClassifications,
    received, markManualSelection, dismissUploadItem, largeUploadPrompt,
    selected, setSelected, toggleSelect, selectMany, runBulk, runBulkDelete,
  } = useLibraryActions({
    uploadSubjectId,
    chapterId,
    documents,
    loadSeq,
    hasProcessing,
    toast,
    refresh,
    loadSubjects,
    onDetailResolved,
  });
  const [aiEnhance, setAiEnhance] = useState(false);
  const uploading = useRef(false);
  async function uploadFiles(files: FileList | File[]) {
    if (busy || uploading.current) return;
    uploading.current = true;
    try {
      if (aiEnhance) await withAiEnhancedUploads(Array.from(files), upload);
      else await upload(files);
    } finally {
      uploading.current = false;
    }
  }
  const reloadAll = useCallback(async () => { reloadCategories(); await loadSubjects(); }, [reloadCategories, loadSubjects]);
  const load = useCallback(async (silent = false) => {
    // 分类筛选依赖分类树与学科归属，两者就绪前不发起半截请求。
    if (categoryId && (!categoriesLoaded || !subjectsLoaded)) return;
    const current = ++generation.current.value;
    if (!silent) setLoading(true);
    try {
      const docs = categoryId
        ? await documentsForSubjects(categoryScopeKey, q, tag)
        : await api.listDocuments({ q, tag, subjectId });
      if (current !== generation.current.value) return;
      setDocuments([...docs].sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at)));
      setLoadSeq((seq) => seq + 1);
      setAllTags((old) => Array.from(new Set([...old, ...docs.flatMap((d) => d.tags)])));
      setFailed(false);
    } catch (error) {
      if (current === generation.current.value && !silent) { toast(error); setFailed(true); }
    } finally {
      if (current === generation.current.value && !silent) setLoading(false);
    }
  }, [q, tag, subjectId, categoryId, categoryScopeKey, categoriesLoaded, subjectsLoaded, toast]);
  useEffect(() => {
    const current = generation.current;
    const timer = setTimeout(() => void load(), 250);
    return () => {
      clearTimeout(timer);
      current.value++;
    };
  }, [load, refreshVersion]);
  const wasProcessing = useRef(false);
  useEffect(() => {
    if (wasProcessing.current && !hasProcessing) { reloadCategories(); void loadSubjects(); }
    wasProcessing.current = hasProcessing;
    if (!hasProcessing) return;
    const timer = setInterval(() => void load(true), 2500);
    return () => clearInterval(timer);
  }, [hasProcessing, load, reloadCategories, loadSubjects]);
  // 分类被删除或深链接失效时回到「全部资料」，避免主区一直空着。
  useEffect(() => {
    if (!categoryId || !categoriesLoaded) return;
    if (!findCategory(categories, categoryId)) filter("category", "");
  }, [categoryId, categoriesLoaded, categories, filter]);
  // 分类树进度徽章：分类节点取子树下学科知识点的掌握度；没有数据（或 0%）的节点不显示。
  const categoryProgress = useMemo(
    () => categoryMasteryPercents(categories, subjects, knowledgePoints),
    [categories, subjects, knowledgePoints],
  );
  // 选中空分类时不要误导成「资料库还空着」：0 学科和 0 资料是两种不同的空态。
  const categoryEmpty = Boolean(activeCategory && subjectsLoaded && !subjectsFailed && categoryScope && categoryScope.size === 0);

  /* ---------------- 分组列表：学科 → 讲次 → 资料 ---------------- */
  // 异常判定要靠「被知识点引用的资料」与「标题主干重复」，两者都从现有接口推导，不新增后端字段。
  // 章节筛选是前端做的（服务端只知道 q/tag/学科），分组必须基于同一份可见集合。
  const visibleDocs = useMemo(() => documents.filter((doc) => !chapterId || doc.chapter_id === chapterId), [documents, chapterId]);
  const { filters, groups, docCounts, types, defaultSubject, shownCount } = useDocumentGrouping({
    documents, visibleDocs, knowledgePoints, courses, scopes, statusFilter, typeFilter, anomalies, sort,
  });
  const detailState = useMemo(() => ({ from: `${location.pathname}${location.search}` }), [location.pathname, location.search]);

  const scopeLabel = subjectId === "none" ? "未分类资料" : activeSubject?.name ?? activeCategory?.name ?? "全部资料";

  return (
    <>
      <input ref={fileRef} type="file" multiple accept={documentFileAccept} className="hidden" onChange={(event) => {
        const files = Array.from(event.currentTarget.files ?? []);
        event.currentTarget.value = "";
        if (files.length) void uploadFiles(files);
      }} />
      {requestedDocument && <p role="status" className="mb-4 text-sm text-muted">正在打开资料详情…</p>}
      <DomainSubNav label="资料与课程导航" items={MATERIALS_NAV} />
      <PageHeader
        title="资料库"
        description={`${scopeLabel} · ${visibleDocs.length} 份`}
        primaryAction={
          <div className="flex flex-wrap items-center gap-2">
            <Button variant="secondary" disabled={busy} onClick={() => setQueueOpen(true)}>
              <ListOrdered size={15} aria-hidden="true" />解析队列
            </Button>
            <Button disabled={busy} onClick={() => fileRef.current?.click()}><Plus size={15} /> 上传资料</Button>
          </div>
        }
        overflowActions={<>
          <button disabled={busy} onClick={() => setAutoOrganizing(true)}>一键智能整理</button>
          <button disabled={busy} onClick={() => setDeduping(true)}>智能去重</button>
          <button disabled={busy} onClick={() => setMode("text")}>导入文本</button>
          <button disabled={busy} onClick={() => setMode("url")}>导入网页链接</button>
          <button disabled={busy} onClick={() => setMode("arxiv")}>arXiv 检索</button>
          <button onClick={() => setCreatingCategory(true)}>新建分类</button>
        </>}
      />
      <LibraryCategoryLayout
        categories={categories} loading={categoriesLoading} error={categoriesError}
        selectedId={activeCategory?.id ?? null} subjects={subjects} progress={categoryProgress}
        onSelect={(id) => filter("category", id ?? "")} onRetry={reloadCategories} onChanged={reloadAll}
      >
      <div
        className="relative min-h-[360px]"
        onDragOver={(event) => {
          if (event.dataTransfer?.types.includes("Files")) {
            event.preventDefault();
            setDragOver(true);
          }
        }}
        onDragLeave={(event) => {
          if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setDragOver(false);
        }}
        onDrop={(event) => {
          event.preventDefault();
          setDragOver(false);
          if (event.dataTransfer?.files?.length) void uploadFiles(event.dataTransfer.files);
        }}
      >
      {dragOver && (
        <div
          role="status"
          className="pointer-events-none absolute inset-0 z-20 flex flex-col items-center justify-center rounded-panel border-2 border-dashed border-accent bg-ground/92 px-6 text-center shadow-float backdrop-blur-[2px]"
        >
          <span className="flex h-12 w-12 items-center justify-center rounded-full bg-accent-soft text-accent">
            <UploadCloud size={24} aria-hidden="true" />
          </span>
          <p className="mt-3 text-sm font-semibold text-text">松开即可导入到「{scopeLabel}」</p>
          <p className="mt-1 text-xs text-muted">支持 PDF · Word · PPT · Markdown · 文本与图片资料</p>
        </div>
      )}
      {uploadState !== null && (
        <div role="status" className="num mb-3 truncate rounded-row border border-line bg-ground px-3.5 py-2 text-xs tabular-nums text-muted">
          {uploadState.label}（{uploadState.pct}%）
        </div>
      )}
      <CourseDraftBanner subjectId={subjectId || null} className="mb-3" />
      {uploadItems.map((item) => {
        const doc = item.document;
        if (item.phase === "processing" || item.phase === "loading_detail") {
          return (
            <div key={doc.id} role="status" className="mb-3 flex flex-wrap items-center gap-2 rounded-row border border-line bg-ground px-3.5 py-2.5 text-sm text-muted">
              <Spinner />
              <span className="min-w-0 flex-1 break-words">
                <strong className="font-medium text-text">{doc.title}</strong> · 后台解析与智能归类中…
              </span>
            </div>
          );
        }
        if (item.phase === "failed") {
          return (
            <div key={doc.id} role="alert" className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-row border border-cinnabar/40 bg-cinnabar-soft px-3.5 py-2.5 text-sm text-cinnabar">
              <span className="min-w-0 flex-1 break-words">
                <strong className="font-medium">{doc.title}</strong>：{item.error || "后台解析失败，请重试"}
              </span>
              <Button variant="secondary" className="!min-h-8 shrink-0 !px-2.5 text-xs" onClick={() => dismissUploadItem(doc.id)}>知道了</Button>
            </div>
          );
        }
        if (!item.manualLocked && !doc.classification && !doc.needs_confirmation) {
          return (
            <div key={doc.id} role="status" className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-row border border-line bg-ground px-3.5 py-2.5 text-sm text-muted">
              <span className="min-w-0 flex-1 break-words">
                <strong className="font-medium text-text">{doc.title}</strong> · 已解析完成{doc.subject_name ? `（${doc.subject_name}，暂无自动归类建议）` : "（暂无自动归类建议）"}
              </span>
              <div className="flex shrink-0 items-center gap-2">
                <Button variant="secondary" className="!min-h-8 !px-2.5 text-xs" onClick={() => setMoving(doc)}>选择学科</Button>
                <Button variant="ghost" className="!min-h-8 !px-2 text-xs" onClick={() => dismissUploadItem(doc.id)}>收起</Button>
              </div>
            </div>
          );
        }
        return (
          <div key={doc.id}>
            <div className="mb-1 flex flex-wrap items-center justify-between gap-2">
              <p className="min-w-0 flex-1 break-words text-[13px] text-muted">{doc.title}</p>
              <button type="button" className="shrink-0 text-xs text-muted hover:text-text" onClick={() => dismissUploadItem(doc.id)}>收起</button>
            </div>
            <ClassificationFlow
              response={doc}
              recordId={doc.id}
              kind="document"
              automatic
              manualLocked={item.manualLocked}
              canConfirm={!mode && !busy && (!pendingClassification || pendingClassification.id === doc.id)}
              onManualApplied={(sel) => markManualSelection(doc.id, { subjectId: sel.subject_id, chapterId: sel.chapter_id })}
              onResolved={() => setResolvedClassifications((old) => (old.includes(doc.id) ? old : [...old, doc.id]))}
              onUpdated={async () => { refresh(); await loadSubjects(); setChapterRetry((n) => n + 1); }}
            />
          </div>
        );
      })}
        <div className="mb-3 flex min-w-0 items-center gap-2 xl:hidden">
        <div ref={subjectFilters} onScroll={updateSubjectScroll} className="flex min-w-0 flex-1 items-center gap-2 overflow-x-auto pb-2" aria-label="按学科筛选">
          <Button variant="secondary" className="filter-pill shrink-0" aria-pressed={!subjectId && !categoryId} onClick={() => filter("subject", "")}>全部资料</Button>
          {subjects.map((subject) => <Button key={subject.id} variant="secondary" style={subjectStyle(subject.id)} className="filter-pill num shrink-0" aria-pressed={subjectId === subject.id} onClick={() => filter("subject", subject.id)}><span aria-hidden="true" className="subject-dot" />{subject.name}（{subject.document_count}）</Button>)}
          <Button variant="secondary" className="filter-pill shrink-0" aria-pressed={subjectId === "none"} onClick={() => filter("subject", "none")}>未分类</Button>
          <Button variant="secondary" className="shrink-0 rounded-full" onClick={() => setCreatingSubject(true)}><Plus size={14} />新建</Button>
        </div>
        {moreSubjects && <Button variant="secondary" className="mb-2 h-11 w-11 shrink-0 !px-0" aria-label="向右查看更多学科" onClick={() => subjectFilters.current?.scrollBy({ left: 240, behavior: "smooth" })}><ChevronRight size={18} /></Button>}
        </div>
      {uploadSubjectId && chapters.length > 0 && <div className="mb-3 flex flex-wrap gap-1.5" aria-label="按章节筛选">
        <Button variant="secondary" aria-pressed={!chapterId} className="filter-pill !min-h-8 !py-1 text-xs" onClick={() => filter("chapter", "")}>全部章节</Button>
        {chapters.map((chapter) => <Button key={chapter.id} variant="secondary" aria-pressed={chapterId === chapter.id} className="filter-pill !min-h-8 !py-1 text-xs" onClick={() => filter("chapter", chapter.id)}>{chapter.name}</Button>)}
        <Button variant="secondary" className="!min-h-8 rounded-full !py-1 text-xs" onClick={() => setCreatingChapter(true)}>＋章节</Button>
        {chapterError && <p role="alert" className="text-sm text-negative">{chapterError} <button className="underline" onClick={() => setChapterRetry((n) => n + 1)}>重试</button></p>}
      </div>}
      {creatingChapter && uploadSubjectId && <CreateChapter key={uploadSubjectId} subjectId={uploadSubjectId} onClose={() => setCreatingChapter(false)} onCreated={() => { setCreatingChapter(false); setChapterRetry((n) => n + 1); }} />}
      {subjectsFailed && <p className="mb-4 text-sm text-negative">学科加载失败，<button className="underline" onClick={() => void loadSubjects()}>重试</button></p>}
      {uploadFailures.length > 0 && <section aria-label="上传失败的文件" className="mb-4 space-y-2">
        {uploadFailures.map((failure, index) => <div key={`${failure.file.name}-${index}`} className="flex flex-wrap items-center gap-3">
          <p role="alert" className="min-w-0 flex-1 break-words text-sm text-negative">{failure.file.name}：{failure.error}</p>
          <Button variant="secondary" disabled={busy} onClick={() => void uploadFiles([failure.file])}>重试上传</Button>
        </div>)}
      </section>}
      <div role="toolbar" aria-label="资料库工具栏" className="mb-3 flex flex-wrap items-center gap-2 rounded-panel border border-source-border bg-ground px-3 py-2">
        <label className="relative min-w-[180px] flex-1">
          <Search size={15} className="absolute left-3 top-2.5 text-muted" aria-hidden="true" />
          <input
            aria-label="搜索资料"
            className="h-9 w-full !pl-9 text-sm"
            placeholder="搜索标题或标签…（支持拖拽文件到此处上传）"
            value={q}
            onChange={(e) => filter("q", e.target.value)}
          />
        </label>
        {allTags.length > 0 && (
          <select aria-label="标签筛选" className="h-9 text-sm" value={tag} onChange={(e) => filter("tag", e.target.value)}>
            <option value="">全部标签</option>
            {allTags.map((t) => (
              <option key={t}>{t}</option>
            ))}
          </select>
        )}
        <DocumentUploadAiToggle checked={aiEnhance} disabled={busy} onChange={setAiEnhance} />
        <Button
          variant="secondary"
          className="num !min-h-9 !px-3 text-xs tabular-nums"
          aria-expanded={filtersOpen || activeFilterCount > 0}
          onClick={() => setFiltersOpen((v) => !v)}
        >
          <SlidersHorizontal size={14} />
          筛选{activeFilterCount > 0 ? ` (${activeFilterCount})` : ""}
        </Button>
      </div>
      {!loading && !failed && (filtersOpen || activeFilterCount > 0) && (
        <DocumentFilterBar
          filters={filters}
          onChange={applyFilters}
          sort={sort}
          onSort={setSort}
          types={types}
          counts={docCounts}
          total={visibleDocs.length}
          shown={shownCount}
          onReset={resetFilters}
        />
      )}
      <BulkActionBar
        count={selected.size}
        busy={busy}
        onReparse={() => void runBulk("reparse")}
        onReindex={() => void runBulk("reindex")}
        onMove={() => setBulkMoving(true)}
        onDelete={runBulkDelete}
        onClear={() => setSelected(new Set())}
      />
      {loading ? (
        <Skeleton variant="rows" rows={5} label="加载资料中…" />
      ) : failed ? (
        <EmptyState title="资料加载失败" action={<Button onClick={() => void load()}>重试</Button>} />
      ) : !visibleDocs.length ? (
        <LibraryEmptyState
          categoryName={activeCategory?.name} categoryEmpty={categoryEmpty} hasCategory={Boolean(activeCategory)}
          unassigned={subjectId === "none"}
          filtered={Boolean(q || tag)} onClearSearch={clearSearchFilters} onClearCategory={() => filter("category", "")}
          onUpload={() => fileRef.current?.click()} onCreateSubject={() => setCreatingSubject(true)}
        />
      ) : !groups.length ? (
        <EmptyState
          title="当前筛选没有资料"
          description="换一个状态/类型，或清空异常筛选再试。"
          action={<Button variant="secondary" onClick={resetFilters}>清空筛选</Button>}
        />
      ) : (
        <DocumentGroupList
          groups={groups}
          selection={selected}
          defaultSubject={defaultSubject ?? undefined}
          showSubjectTag={!subjectId}
          onPreview={setPreviewing}
          onToggleSelect={toggleSelect} onSelectMany={selectMany} busy={busy}
          onAssistant={setAssisting}
          onRepairWeakPages={(doc) => void repairWeakPages(doc)}
          onReparse={(doc) => void operate(() => api.reparse(doc.id))}
          onReindex={(doc) => void operate(() => api.reindex(doc.id))}
          onMove={setMoving} onDelete={setDeleting}
        />
      )}
      {busy && uploadState === null && (
        <p role="status" className="my-3 text-sm text-muted"><Spinner /> 操作中…</p>
      )}
      </div>
      </LibraryCategoryLayout>
      <DocumentPreviewDrawer
        document={previewing} subjects={subjects}
        detailHref={previewing ? `/library/document/${encodeURIComponent(previewing.id)}` : "/library"}
        detailState={detailState} onClose={() => setPreviewing(null)}
        onUpdated={async () => { refresh(); await loadSubjects(); }}
        onMove={setMoving} onAssistant={setAssisting}
        onReparse={(doc) => void operate(() => api.reparse(doc.id))}
        onReindex={(doc) => void operate(() => api.reindex(doc.id))}
        onDelete={(doc) => { setPreviewing(null); setDeleting(doc); }}
      />
      {mode && <ImportModal mode={mode} subjectId={uploadSubjectId} onClose={() => setMode(null)} onImported={async (document) => { received(document); refresh(); await loadSubjects(); setChapterRetry((n) => n + 1); }} />}
      {creatingCategory && <CategoryEditDialog mode="create" categories={categories} parent={activeCategory} onClose={() => setCreatingCategory(false)} onSaved={reloadAll} />}
      {creatingSubject && <SubjectModal onClose={() => setCreatingSubject(false)} onSaved={() => void loadSubjects()} />}
      {moving && <DocumentMoveDialog document={moving} subjects={subjects} categories={categories} onClose={() => setMoving(null)} onMoved={async () => { markManualSelection(moving.id); refresh(); await loadSubjects(); }} />}
      {deleting && <DocumentDeleteDialog document={deleting} onClose={() => setDeleting(null)} onDeleted={async () => { dismissUploadItem(deleting.id); refresh(); await loadSubjects(); }} />}
      {bulkMoving && <BulkMoveDialog documents={documents.filter((doc) => selected.has(doc.id))} subjects={subjects} onClose={() => setBulkMoving(false)} onMoved={async () => { selected.forEach((docId) => markManualSelection(docId)); setSelected(new Set()); refresh(); await loadSubjects(); }} />}
      {assisting && <DocumentAssistantModal document={assisting} onClose={() => setAssisting(null)} onApplied={async () => { refresh(); await loadSubjects(); }} />}
      {deduping && <DuplicateMergeModal subjectId={subjectId} documents={documents} onClose={() => setDeduping(false)} onMerged={async () => { refresh(); await loadSubjects(); }} />}
      {autoOrganizing && <AutoOrganizeModal subjectId={subjectId} subjectName={activeSubject?.name} documents={documents} onClose={() => setAutoOrganizing(false)} onApplied={async () => { setAutoOrganizing(false); refresh(); await loadSubjects(); }} />}
      {queueOpen && <ParseQueueModal onClose={() => setQueueOpen(false)} onChanged={async () => { refresh(); await loadSubjects(); }} />}
      {largeUploadPrompt && <LargeUploadDialog inspection={largeUploadPrompt.inspection} onChoose={largeUploadPrompt.resolve} />}
    </>
  );
}
