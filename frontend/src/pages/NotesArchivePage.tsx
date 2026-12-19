import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { BookOpen, ChevronDown, ChevronRight, Plus, Search } from "lucide-react";
import clsx from "clsx";
import { api } from "../api/client";
import type { Course, Note, Subject } from "../api/types";
import { Badge } from "../components/Badge";
import { Button } from "../components/Button";
import { EmptyState } from "../components/EmptyState";
import { Modal } from "../components/Modal";
import { PageHeader } from "../components/PageHeader";
import { DomainSubNav, MATERIALS_NAV } from "../components/DomainSubNav";
import { Skeleton } from "../components/Skeleton";
import { SubjectMergeDialog } from "../components/SubjectMergeDialog";
import { AutoDraftBadgeActions } from "../components/notes/AutoDraftBadgeActions";
import { useToast } from "../components/Toast";
import { filterNotes, groupNotes, mistakeLinkCount, noteStatusMeta, relativeDay, type NoteStatusFilter } from "../utils/notesView";

const WorkspacePage = lazy(() => import("./WorkspacePage").then(({ WorkspacePage }) => ({ default: WorkspacePage })));
const ARCHIVE_TABS = [
  { key: "notes", label: "课程笔记" },
  { key: "workspace", label: "工作区文件" },
] as const;

const STATUS_TABS: { key: NoteStatusFilter; label: string }[] = [
  { key: "", label: "全部" },
  { key: "draft", label: "草稿" },
  { key: "ai_draft", label: "AI 自动提炼草稿" },
  { key: "confirmed", label: "定稿" },
];

/** 生成笔记：选课程 → 选讲次 → 生成；该讲次已有草稿时按钮变「继续编辑」。 */
function GenerateDialog({ courses, notesByLesson, onClose, onDone }: {
  courses: Course[];
  notesByLesson: Map<string, Note>;
  onClose: () => void;
  onDone: (note: Note) => void;
}) {
  const toast = useToast();
  const [courseId, setCourseId] = useState("");
  const [lessons, setLessons] = useState<{ id: string; title: string }[]>([]);
  const [lessonId, setLessonId] = useState("");
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!courseId) { setLessons([]); setLessonId(""); return; }
    let live = true;
    setLoading(true);
    void api.course(courseId)
      .then((course) => { if (live) setLessons((course.lessons ?? []).map((lesson) => ({ id: lesson.id, title: lesson.title }))); })
      .catch((cause: unknown) => { if (live) setError(cause instanceof Error ? cause.message : "讲次加载失败"); })
      .finally(() => { if (live) setLoading(false); });
    return () => { live = false; };
  }, [courseId]);

  const existing = lessonId ? notesByLesson.get(lessonId) : undefined;

  async function submit() {
    if (!lessonId || busy) return;
    if (existing) { onDone(existing); return; }
    setBusy(true);
    setError("");
    try {
      const note = await api.generateNote({ lesson_id: lessonId });
      toast("笔记已生成", "success");
      onDone(note);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "生成失败，请稍后重试。");
    } finally { setBusy(false); }
  }

  return (
    <Modal title="生成笔记" onClose={onClose}>
      <div className="space-y-3">
        <label className="block text-[13px] text-muted">
          课程
          <select className="mt-1 w-full" aria-label="选择课程" value={courseId} onChange={(event) => setCourseId(event.target.value)}>
            <option value="">选择课程…</option>
            {courses.map((course) => <option key={course.id} value={course.id}>{course.title}</option>)}
          </select>
        </label>
        <label className="block text-[13px] text-muted">
          讲次
          <select className="mt-1 w-full" aria-label="选择讲次" value={lessonId} disabled={!courseId || loading}
            onChange={(event) => setLessonId(event.target.value)}>
            <option value="">{loading ? "加载讲次…" : courseId ? "选择讲次…" : "先选课程"}</option>
            {lessons.map((lesson) => <option key={lesson.id} value={lesson.id}>{lesson.title}</option>)}
          </select>
        </label>
        <p className="text-[13px] leading-6 text-muted">
          每节讲次对应一份笔记，将自动整理核心结论、要点、易错点与例题为草稿，确认后即可定稿。
        </p>
        {existing && <p className="text-[13px] text-accent">该讲次已有草稿，可直接继续编辑。</p>}
        {error && <p role="alert" className="text-[13px] text-negative">{error}</p>}
      </div>
      <div className="mt-5 flex flex-wrap justify-end gap-2 border-t border-line pt-4">
        <Button variant="secondary" onClick={onClose} disabled={busy}>取消</Button>
        <Button disabled={!lessonId || busy} onClick={() => void submit()}>
          {busy ? "生成中…" : existing ? "继续编辑" : "生成笔记"}
        </Button>
      </div>
    </Modal>
  );
}

export function NotesArchivePage() {
  const toast = useToast();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const tab = searchParams.get("tab") === "workspace" ? "workspace" : "notes";
  const [workspaceMounted, setWorkspaceMounted] = useState(tab === "workspace");
  useEffect(() => { if (tab === "workspace") setWorkspaceMounted(true); }, [tab]);
  const [notes, setNotes] = useState<Note[]>([]);
  const [notesTotal, setNotesTotal] = useState<number | null>(null);
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [courses, setCourses] = useState<Course[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const [q, setQ] = useState("");
  const [status, setStatus] = useState<NoteStatusFilter>(() => {
    const initial = searchParams.get("filter");
    return initial === "ai_draft" || initial === "draft" || initial === "confirmed" ? initial : "";
  });
  useEffect(() => {
    const param = searchParams.get("filter");
    if (param === "ai_draft" || param === "draft" || param === "confirmed") {
      setStatus(param);
    }
  }, [searchParams]);
  const [collapsed, setCollapsed] = useState<string[]>([]);
  const [generating, setGenerating] = useState(false);
  const [merging, setMerging] = useState(false);
  const [selecting, setSelecting] = useState(false);
  const [selectedIds, setSelectedIds] = useState<Set<string>>(() => new Set());
  const [batchDeleting, setBatchDeleting] = useState(false);

  useEffect(() => {
    if (tab !== "notes") return;
    let live = true;
    setLoading(true);
    setError("");
    void Promise.all([api.listNotes({ limit: 100, ...(status === "ai_draft" ? { origin: status, status: "draft" } : {}) }), api.listSubjects(), api.courses()])
      .then(([page, nextSubjects, nextCourses]) => {
        if (!live) return;
        setNotes(page.items);
        setNotesTotal(typeof page.total === "number" ? page.total : null);
        setSubjects(nextSubjects);
        setCourses(nextCourses);
      })
      .catch((cause: unknown) => { if (live) setError(cause instanceof Error ? cause.message : "笔记加载失败，请重试。"); })
      .finally(() => { if (live) setLoading(false); });
    return () => { live = false; };
  }, [retry, tab, status]);

  const filtered = useMemo(() => filterNotes(notes, { q, status }), [notes, q, status]);
  const groups = useMemo(() => groupNotes(filtered, subjects, courses), [filtered, subjects, courses]);
  const notesByLesson = useMemo(
    () => new Map(notes.filter((note) => note.lesson_id).map((note) => [note.lesson_id as string, note])),
    [notes],
  );
  const toggle = useCallback((key: string) => {
    setCollapsed((old) => (old.includes(key) ? old.filter((item) => item !== key) : [...old, key]));
  }, []);

  const archiveHeader = (
    <div className={tab === "workspace" ? "print:hidden" : undefined}>
      <DomainSubNav label="资料与课程导航" items={MATERIALS_NAV} />
      <PageHeader
        title="学习档案"
        description={tab === "notes" ? "按课程整理的 AI 笔记草稿和定稿。" : "查看导出的试卷 Word/PDF、交互演示和本地暂存文件。"}
        primaryAction={tab === "notes" && (
          <Button onClick={() => setGenerating(true)}>
            <Plus size={15} aria-hidden="true" />生成笔记
          </Button>
        )}
      />
      <nav aria-label="学习档案分栏" className="segmented-track mb-4">
        {ARCHIVE_TABS.map(({ key, label }) => {
          const params = new URLSearchParams(searchParams);
          params.set("tab", key);
          return (
            <Link key={key} to={{ search: `?${params.toString()}` }} aria-current={tab === key ? "page" : undefined}
              className={clsx("inline-flex h-8 items-center justify-center rounded-[7px] px-3.5 text-[13px] transition-colors",
                tab === key ? "bg-canvas font-semibold text-accent shadow-card" : "font-medium text-muted hover:text-text")}>
              {label}
            </Link>
          );
        })}
      </nav>
    </div>
  );

  return (
    <>
      {archiveHeader}

      {workspaceMounted && (
        <div className={tab === "workspace" ? undefined : "hidden"} aria-hidden={tab !== "workspace"}>
          <Suspense fallback={<Skeleton rows={4} />}>
            <WorkspacePage embedded />
          </Suspense>
        </div>
      )}

      <div className={tab === "notes" ? undefined : "hidden"} aria-hidden={tab !== "notes"}>
      <div className="mb-4 flex flex-wrap items-center gap-2">
        <label className="relative min-w-0 basis-full sm:basis-0 sm:flex-1">
          <Search size={16} className="absolute left-3 top-3 text-muted" aria-hidden="true" />
          <input aria-label="搜索笔记" className="w-full !pl-9" placeholder="搜索标题 / 摘要 / 要点…"
            value={q} onChange={(event) => setQ(event.target.value)} />
        </label>
        <div className="segmented-track min-w-0" role="group" aria-label="按状态筛选">
          {STATUS_TABS.map((item) => (
            <button key={item.key || "all"} type="button" aria-pressed={status === item.key} onClick={() => setStatus(item.key)}
              className={clsx("inline-flex h-8 items-center rounded-[7px] px-3 text-[13px] transition-colors",
                status === item.key ? "bg-canvas font-semibold text-accent shadow-card" : "font-medium text-muted hover:text-text")}>
              {item.label}
            </button>
          ))}
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {filtered.length > 0 && (
            <Button
              variant="secondary"
              className="!min-h-9 !py-1.5 text-[13px]"
              onClick={() => {
                setSelecting((prev) => !prev);
                setSelectedIds(new Set());
              }}
            >
              {selecting ? "完成" : "多选"}
            </Button>
          )}
          {notes.length > 0 && subjects.length > 0 && (
            <Button variant="secondary" className="!min-h-9 !py-1.5 text-[13px]" onClick={() => setMerging(true)}>
              合成学科大笔记
            </Button>
          )}
        </div>
      </div>

      {selecting && filtered.length > 0 && (
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-row border border-line bg-surface/60 px-3 py-2 text-xs">
          <div className="flex items-center gap-3">
            <button type="button" onClick={() => setSelectedIds(new Set(filtered.map((n) => n.id)))} className="num tabular-nums text-muted hover:text-text">全选当前（{filtered.length}）</button>
            <button type="button" onClick={() => setSelectedIds(new Set())} className="text-muted hover:text-text">清空</button>
          </div>
          <Button
            variant="danger"
            className="num !min-h-8 !py-1 text-xs tabular-nums"
            busy={batchDeleting}
            disabled={selectedIds.size === 0}
            onClick={() => {
              const targets = Array.from(selectedIds);
              if (!targets.length || !window.confirm(`确定删除选中的 ${targets.length} 份笔记吗？`)) return;
              setBatchDeleting(true);
              void Promise.allSettled(targets.map((id) => api.deleteNote(id)))
                .then((results) => {
                  const okCount = results.filter((r) => r.status === "fulfilled").length;
                  const failCount = results.length - okCount;
                  if (failCount > 0) {
                    toast(`已删除 ${okCount} 份，${failCount} 份删除失败，请重试。`, "error");
                  } else {
                    toast(`已删除 ${okCount} 份笔记`, "success");
                  }
                  setSelectedIds(new Set());
                  setSelecting(false);
                  setRetry((value) => value + 1);
                })
                .finally(() => setBatchDeleting(false));
            }}
          >
            删除所选（{selectedIds.size}）
          </Button>
        </div>
      )}

      {!loading && !error && (notes.length >= 100 || (notesTotal !== null && notesTotal > notes.length)) && (
        <p role="status" className="num mb-3 rounded-row border border-line bg-surface px-3 py-2 text-xs tabular-nums text-muted">
          当前仅显示最近 {notes.length} 份笔记{notesTotal !== null ? `（共 ${notesTotal} 份）` : "（已达单次加载上限 100 条）"}，可使用搜索与筛选查看特定记录。
        </p>
      )}
      {loading ? (
        <Skeleton rows={4} />
      ) : error ? (
        <div role="alert" className="flex flex-wrap items-center gap-3 rounded-panel border border-cinnabar/40 bg-cinnabar-soft px-4 py-3 text-sm text-cinnabar">
          <p className="min-w-0 flex-1 break-words">{error}</p>
          <Button variant="secondary" onClick={() => setRetry((value) => value + 1)}>重试</Button>
        </div>
      ) : !notes.length ? (
        <EmptyState
          title="还没有笔记"
          description="课后归纳的重点与错题复盘都会保存在这里，确认后可加入复习计划。"
        />
      ) : !groups.length ? (
        <EmptyState title="没有匹配的笔记" description="换一个关键词，或把状态筛选切回「全部」。" />
      ) : (
        <ul className="min-w-0 space-y-2" aria-label="笔记分组列表">
          {groups.map((subject) => {
            const open = !collapsed.includes(subject.key);
            return (
              <li key={subject.key} className="min-w-0 overflow-hidden rounded-panel border border-line bg-ground">
                <button type="button" aria-expanded={open} aria-label={`${open ? "收起" : "展开"}学科「${subject.label}」`}
                  onClick={() => toggle(subject.key)}
                  className="flex min-h-12 w-full items-center gap-2 px-3 py-2 text-left hover:bg-surface">
                  {open ? <ChevronDown size={16} aria-hidden="true" className="shrink-0 text-muted" /> : <ChevronRight size={16} aria-hidden="true" className="shrink-0 text-muted" />}
                  <span className="min-w-0 flex-1 truncate text-sm font-medium text-text">{subject.label}</span>
                  <span className="num shrink-0 text-[13px] text-muted">{subject.count} 份</span>
                </button>
                {open && (
                  <div className="min-w-0 border-t border-line px-2 pb-2">
                    {subject.courses.map((course) => (
                      <div key={`${subject.key}:${course.key}`} className="mt-1 min-w-0">
                        <div className="flex min-w-0 items-center gap-1.5 px-1 py-1 text-[13px] text-muted">
                          <BookOpen size={13} aria-hidden="true" />
                          <span className="min-w-0 truncate">{course.label}</span>
                        </div>
                        <ul className="min-w-0">
                          {course.lectures.flatMap((lecture) => lecture.notes).map((note) => {
                            const meta = noteStatusMeta[note.status];
                            const mistakes = mistakeLinkCount(note);
                            return (
                              <li key={note.id} className="flex min-w-0 items-center gap-2">
                                {selecting && (
                                  <input
                                    type="checkbox"
                                    checked={selectedIds.has(note.id)}
                                    onChange={() => setSelectedIds((prev) => {
                                      const next = new Set(prev);
                                      if (next.has(note.id)) next.delete(note.id);
                                      else next.add(note.id);
                                      return next;
                                    })}
                                    aria-label={`选择笔记 ${note.title}`}
                                    className="ml-2 h-4 w-4 shrink-0 accent-accent"
                                  />
                                )}
                                {/* 行：标题 | 状态徽章 | AI 草稿操作 | 错题关联数 | 更新时间 */}
                                <Link to={`/notes/${encodeURIComponent(note.id)}`}
                                  className="flex min-h-12 min-w-0 flex-1 flex-wrap items-center gap-x-3 gap-y-1 rounded-row px-2 py-1.5 text-[13px] hover:bg-surface">
                                  <span className="min-w-0 flex-1 break-words text-sm text-text">{note.title}</span>
                                  <Badge tone={meta.tone}>{meta.label}</Badge>
                                  {note.degraded && <Badge tone="warning">骨架笔记</Badge>}
                                  <AutoDraftBadgeActions
                                    note={note}
                                    compact
                                    onConfirmed={(saved) => setNotes((old) => old.map((item) => (item.id === saved.id ? saved : item)))}
                                    onDeleted={(deletedId) => setNotes((old) => old.filter((item) => item.id !== deletedId))}
                                  />
                                  <span className="num w-16 shrink-0 text-right text-muted">{mistakes > 0 ? `错题 ${mistakes}` : "—"}</span>
                                  <span className="num w-16 shrink-0 text-right text-muted">{relativeDay(note.updated_at)}</span>
                                </Link>
                              </li>
                            );
                          })}
                        </ul>
                      </div>
                    ))}
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      )}

      {generating && (
        <GenerateDialog
          courses={courses}
          notesByLesson={notesByLesson}
          onClose={() => setGenerating(false)}
          onDone={(note) => { setGenerating(false); navigate(`/notes/${encodeURIComponent(note.id)}`); }}
        />
      )}
      {merging && (
        <SubjectMergeDialog subjects={subjects} onClose={() => setMerging(false)} />
      )}
      </div>
    </>
  );
}
