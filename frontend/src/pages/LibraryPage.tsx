import { CreateChapter } from "../components/ChapterControls";
import { ClassificationFlow } from "../components/ClassificationFlow";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { Search, Plus, ChevronRight, SlidersHorizontal, UploadCloud } from "lucide-react";
import { api } from "../api/client";
import { imageFileError, isSupportedImage } from "../utils/imageFiles";
import type { Document, Chapter, Course, DocumentScope, KnowledgePoint } from "../api/types";
import type { CategorizedSubject } from "../api/categories";
import { documentsForSubjects } from "../api/categories";
import { Button } from "../components/Button";
import { LibraryEmptyState } from "../components/library/LibraryEmptyState";
import { documentFileAccept, excludeLegacyPpt } from "../components/library/LibraryUploadZone";
import { DocumentPreviewDrawer } from "../components/library/DocumentPreviewDrawer";
import { DocumentDeleteDialog } from "../components/library/DocumentDeleteDialog";
import { DocumentMoveDialog } from "../components/library/DocumentMoveDialog";
import { DocumentAssistantModal } from "../components/library/DocumentAssistantModal";
import { DuplicateMergeModal } from "../components/library/DuplicateMergeModal";
import { AutoOrganizeModal } from "../components/library/AutoOrganizeModal";
import { PageHeader } from "../components/PageHeader";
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
import type { AnomalyKind, DocumentFilters, DocumentSort, StatusFilter } from "../utils/documentGroups";
import { DocumentGroupList } from "../components/library/DocumentGroupList";
import { DocumentFilterBar } from "../components/library/DocumentFilterBar";
import { BulkActionBar } from "../components/library/BulkActionBar";
import { BulkMoveDialog } from "../components/library/BulkMoveDialog";
import { subjectStyle } from "../utils/colors";
import { useQuickAskRegister } from "../components/quickAsk/QuickAskContext";
import { CategoryEditDialog } from "../components/category/CategoryDialogs";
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
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [dragOver, setDragOver] = useState(false);
  // 分组列表的筛选/排序进 URL：详情页返回时靠 from 原样复原，链接也可分享。
  const statusFilter = (params.get("status") ?? "") as StatusFilter;
  const typeFilter = params.get("type") ?? "";
  const anomalies = (params.get("anomaly") ?? "").split(",").filter(Boolean) as AnomalyKind[];
  const sort = (params.get("sort") ?? "recent") as DocumentSort;
  const [selected, setSelected] = useState<Set<string>>(() => new Set());
  const [bulkMoving, setBulkMoving] = useState(false);
  // 课程/讲次归属由后端 /documents/scopes 反推；接口不可用时自动退回两层分组。
  const [scopes, setScopes] = useState<Map<string, DocumentScope>>(() => new Map());
  const activeSubject = subjects.find((subject) => subject.id === subjectId);
  const [documents, setDocuments] = useState<Document[]>([]);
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
  const [busy, setBusy] = useState(false);
  const [uploadState, setUploadState] = useState<{ pct: number; label: string } | null>(null);
  const [uploadFailures, setUploadFailures] = useState<{ file: File; error: string }[]>([]);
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
  const requestedDocument = params.get("document");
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
  function received(document: Document) {
    if (document.classification || document.needs_confirmation) setClassifiedDocuments((old) => [document, ...old.filter((d) => d.id !== document.id)]);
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
  const hasProcessing = documents.some((d) => d.status === "processing");
  const wasProcessing = useRef(false);
  useEffect(() => {
    if (wasProcessing.current && !hasProcessing) { reloadCategories(); void loadSubjects(); }
    wasProcessing.current = hasProcessing;
    if (!hasProcessing) return;
    const timer = setInterval(() => void load(true), 2500);
    return () => clearInterval(timer);
  }, [hasProcessing, load, reloadCategories, loadSubjects]);
  const filter = useCallback((key: string, value: string) => {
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
  }, [setParams]);
  // 分类被删除或深链接失效时回到「全部资料」，避免主区一直空着。
  useEffect(() => {
    if (!categoryId || !categoriesLoaded) return;
    if (!findCategory(categories, categoryId)) filter("category", "");
  }, [categoryId, categoriesLoaded, categories, filter]);
  function setLibraryParam(key: string, value: string) {
    setParams((old) => {
      const next = new URLSearchParams(old);
      if (value) next.set(key, value);
      else next.delete(key);
      return next;
    }, { replace: true });
  }
  // 默认排序不写进 URL，保持链接干净。
  const setSort = (value: DocumentSort) => setLibraryParam("sort", value === "recent" ? "" : value);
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
    const list = excludeLegacyPpt(files, toast);
    if (!list.length) return;
    if (list.some((f) => !/\.(pdf|docx|pptx|md|txt|html?)$/i.test(f.name) && !isSupportedImage(f))) {
      toast("仅支持 PDF、Word（DOCX）、PPTX、Markdown、TXT、HTML 和 PNG / JPEG / WebP / BMP 图片");
      return;
    }
    for (const file of list.filter(isSupportedImage)) {
      const error = imageFileError(file);
      if (error) { toast(`${file.name}：${error}`); return; }
    }
    setBusy(true);
    setUploadFailures((old) => old.filter((failure) => !list.includes(failure.file)));
    let queued = 0;
    try {
      for (let i = 0; i < list.length; i++) {
        setUploadState({ pct: Math.round((i / list.length) * 100), label: `正在上传第 ${i + 1}/${list.length} 份：${list[i].name}` });
        try {
          const uploaded = await api.upload(list[i], "", uploadSubjectId, {
            auto_classify: true, background: true, ...(chapterId ? { chapter_id: chapterId } : {}),
          });
          received(uploaded);
          if (uploaded.status === "processing") queued += 1;
        } catch (error) {
          const message = error instanceof Error ? error.message : "上传失败，请重试。";
          setUploadFailures((old) => [...old, { file: list[i], error: message }]);
          toast(`${list[i].name}：${message}`);
        }
        setUploadState({ pct: Math.round(((i + 1) / list.length) * 100), label: `已提交 ${i + 1}/${list.length} 份` });
      }
      if (queued > 0) toast(`已将 ${queued} 份资料加入后台解析队列，完成后将自动刷新`, "success");
      refresh();
      await loadSubjects();
    } finally {
      setBusy(false); setUploadState(null);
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
  function repairWeakPages(doc: Document) {
    return operate(async () => {
      const { repaired_pages, remaining_weak_pages, warnings } = await api.repairWeakPages(doc.id);
      const remaining = remaining_weak_pages.length;
      const result = repaired_pages.length
        ? `已补识 ${repaired_pages.length} 页（第 ${repaired_pages.join("、")} 页）`
        : remaining ? "本次补识未修复任何页面" : "未发现需补识的缺字或空白弱页";
      const cleared = !warnings.length && doc.warnings?.length ? "，解析警告已消除" : "";
      toast(`${result}，剩余 ${remaining} 页弱页${cleared}`, "success");
    });
  }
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

  // 三个筛选项必须一次性写进 URL：分三次 setParams 会各自从旧参数重建，互相覆盖。
  function applyFilters(next: DocumentFilters) {
    setParams((old) => {
      const params = new URLSearchParams(old);
      const put = (key: string, value: string) => { if (value) params.set(key, value); else params.delete(key); };
      put("status", next.status);
      put("type", next.type);
      put("anomaly", next.anomalies.join(","));
      return params;
    }, { replace: true });
  }
  function toggleSelect(id: string, checked: boolean) {
    setSelected((old) => {
      const next = new Set(old);
      if (checked) next.add(id); else next.delete(id);
      return next;
    });
  }
  function selectMany(ids: string[], checked: boolean) {
    setSelected((old) => {
      const next = new Set(old);
      for (const id of ids) { if (checked) next.add(id); else next.delete(id); }
      return next;
    });
  }
  async function runBulk(kind: "reparse" | "reindex") {
    const ids = [...selected];
    if (!ids.length || busy) return;
    setBusy(true);
    try {
      const results = await Promise.allSettled(ids.map((id) => kind === "reparse" ? api.reparse(id) : api.reindex(id)));
      const ok = results.filter((result) => result.status === "fulfilled").length;
      toast(`${ok} / ${ids.length} 份${kind === "reparse" ? "已重新解析" : "已重建索引"}`, ok === ids.length ? "success" : "error");
      setSelected(new Set());
      refresh();
      await loadSubjects();
    } finally { setBusy(false); }
  }
  async function runBulkDelete() {
    const ids = [...selected];
    if (!ids.length) return;
    setBusy(true);
    try {
      const results = await Promise.allSettled(ids.map((id) => api.deleteDocument(id)));
      const ok = results.filter((result) => result.status === "fulfilled").length;
      toast(ok === ids.length ? `已删除 ${ok} 份资料` : `${ok} / ${ids.length} 份已删除，其余失败`, ok === ids.length ? "success" : "error");
      setSelected(new Set());
      refresh();
      await loadSubjects();
    } finally { setBusy(false); }
  }
  const resetFilters = () => {
    setParams((old) => {
      const next = new URLSearchParams(old);
      ["status", "type", "anomaly"].forEach((key) => next.delete(key));
      return next;
    }, { replace: true });
  };
  const activeFilterCount = (statusFilter ? 1 : 0) + (typeFilter ? 1 : 0) + anomalies.length;
  const scopeLabel = subjectId === "none" ? "未分类资料" : activeSubject?.name ?? activeCategory?.name ?? "全部资料";

  return (
    <>
      <input ref={fileRef} type="file" multiple accept={documentFileAccept} className="hidden" onChange={(event) => {
        const files = Array.from(event.currentTarget.files ?? []);
        event.currentTarget.value = "";
        if (files.length) void upload(files);
      }} />
      {requestedDocument && <p role="status" className="mb-4 text-sm text-muted">正在打开资料详情…</p>}
      <PageHeader
        title="资料库"
        description={`${scopeLabel} · ${visibleDocs.length} 份`}
        secondaryActions={<>
          <Button disabled={busy} onClick={() => fileRef.current?.click()}><Plus size={15} /> 上传资料</Button>
          <Button variant="secondary" disabled={busy} onClick={() => setAutoOrganizing(true)}>一键智能整理</Button>
        </>}
        overflowActions={<>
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
          if (event.currentTarget === event.target) setDragOver(false);
        }}
        onDrop={(event) => {
          event.preventDefault();
          setDragOver(false);
          if (event.dataTransfer?.files?.length) void upload(event.dataTransfer.files);
        }}
      >
      {dragOver && (
        <div className="pointer-events-none absolute inset-0 z-20 flex flex-col items-center justify-center rounded-panel border-2 border-dashed border-accent bg-ground/90 backdrop-blur-[1px]">
          <UploadCloud size={28} className="text-accent" />
          <p className="mt-2 text-sm font-medium text-text">松开即可上传到「{scopeLabel}」</p>
        </div>
      )}
      {uploadState !== null && (
        <div role="status" className="mb-3 truncate rounded-row border border-line bg-ground px-3.5 py-2 text-xs text-muted">
          {uploadState.label}（{uploadState.pct}%）
        </div>
      )}
      {classifiedDocuments.map((document) => <div key={document.id}><p className="mb-1 text-[13px] text-muted">{document.title}</p><ClassificationFlow response={document} recordId={document.id} kind="document" automatic canConfirm={!mode && !busy && (!pendingClassification || pendingClassification.id === document.id)} onResolved={() => setResolvedClassifications((old) => [...old, document.id])} onUpdated={async () => { refresh(); await loadSubjects(); setChapterRetry((n) => n + 1); }} /></div>)}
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
          <Button variant="secondary" disabled={busy} onClick={() => void upload([failure.file])}>重试上传</Button>
        </div>)}
      </section>}
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <label className="relative min-w-0 flex-1">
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
        <Button
          variant="secondary"
          className="!min-h-9 !px-3 text-xs"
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
        <Skeleton rowClassName="h-48" label="加载资料中…" />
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
      {moving && <DocumentMoveDialog document={moving} subjects={subjects} categories={categories} onClose={() => setMoving(null)} onMoved={async () => { refresh(); await loadSubjects(); }} />}
      {deleting && <DocumentDeleteDialog document={deleting} onClose={() => setDeleting(null)} onDeleted={async () => { refresh(); await loadSubjects(); }} />}
      {bulkMoving && <BulkMoveDialog documents={documents.filter((doc) => selected.has(doc.id))} subjects={subjects} onClose={() => setBulkMoving(false)} onMoved={async () => { setSelected(new Set()); refresh(); await loadSubjects(); }} />}
      {assisting && <DocumentAssistantModal document={assisting} onClose={() => setAssisting(null)} onApplied={async () => { refresh(); await loadSubjects(); }} />}
      {deduping && <DuplicateMergeModal subjectId={subjectId} documents={documents} onClose={() => setDeduping(false)} onMerged={async () => { refresh(); await loadSubjects(); }} />}
      {autoOrganizing && <AutoOrganizeModal subjectId={subjectId} subjectName={activeSubject?.name} documents={documents} onClose={() => setAutoOrganizing(false)} onApplied={async () => { setAutoOrganizing(false); refresh(); await loadSubjects(); }} />}
    </>
  );
}
