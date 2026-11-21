import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import clsx from "clsx";
import { ChevronDown, ChevronRight, Layers } from "lucide-react";
import type { Document } from "../../api/types";
import { usesCourseGroups, type DocumentRow, type LectureGroup, type SubjectGroup } from "../../utils/documentGroups";
import { subjectStyle } from "../../utils/colors";
import { ActionMenu } from "../ActionMenu";
import { Badge } from "../Badge";

const statusLabel: Record<Document["status"], string> = { ready: "已就绪", processing: "处理中", failed: "解析失败" };
const statusTone: Record<Document["status"], "positive" | "neutral" | "negative" | "warning"> = {
  ready: "positive", processing: "warning", failed: "negative",
};
const typeLabel: Record<string, string> = {
  pdf: "PDF", docx: "Word", md: "Markdown", txt: "TXT", html: "网页", url: "网页",
  text: "文本", arxiv: "arXiv", image: "图片", archive: "资料包", pack: "知识包",
};

function shortTime(value: string): string {
  const time = Date.parse(value);
  if (!Number.isFinite(time)) return "—";
  const date = new Date(time);
  return `${date.getMonth() + 1}/${date.getDate()}`;
}

function normalizeStem(title: string): string {
  if (/习题.*答案/i.test(title)) {
    return "__answer_series_exercises__";
  }
  return title
    .replace(/\.(pdf|docx|md|txt|png|jpe?g|webp)$/i, "")
    .replace(/[（(][^）)]*(?:整理|纠错|转写|版本|副本|copy|v\d+)[^）)]*[）)]/gi, "")
    .replace(/(?:集|版)$/u, "")
    .replace(/[\s_-]+/g, "")
    .toLowerCase();
}

function clusterRows(rows: DocumentRow[]): { primary: DocumentRow; siblings: DocumentRow[] }[] {
  const groups = new Map<string, DocumentRow[]>();
  for (const row of rows) {
    const key = normalizeStem(row.doc.title) || row.doc.id;
    const list = groups.get(key) ?? [];
    list.push(row);
    groups.set(key, list);
  }
  return Array.from(groups.values()).map((bucket) => ({
    primary: bucket[0],
    siblings: bucket.slice(1),
  }));
}

/** 单份资料行：标题不截断，右侧列在窄屏收进第二行。 */
function Row({
  row, selected, detailHref, detailState, onToggle, onAssistant, onReparse, onReindex, onMove, onDelete, busy,
}: {
  row: DocumentRow;
  selected: boolean;
  detailHref: string;
  detailState?: unknown;
  onToggle: (id: string, checked: boolean) => void;
  onAssistant?: (doc: Document) => void;
  onReparse: (doc: Document) => void;
  onReindex: (doc: Document) => void;
  onMove: (doc: Document) => void;
  onDelete: (doc: Document) => void;
  busy: boolean;
}) {
  const { doc } = row;
  // 「未分讲次」不写在每一行里（学科组内重复且无信息量），有讲次才显示归属。
  const attribution = [row.course, row.lecture === "未分讲次" ? "" : row.lecture].filter(Boolean).join(" · ");
  // 系统归档/知识包不参与“未建索引”焦虑提示；行内只留值得处理的异常。
  const isSystemAsset = doc.source_type === "archive" || doc.source_type === "pack";
  const anomalyLabels = row.anomalies.filter((kind) => (
    (kind === "warning" || kind === "duplicate" || (kind === "unindexed" && !isSystemAsset))
  ));
  return (
    <li className={clsx("group flex min-w-0 items-start gap-3 border-t border-line px-3 py-2.5 transition-colors hover:bg-surface/40", selected && "bg-active")}>
      <input
        type="checkbox"
        className="mt-1 h-4 w-4 shrink-0 accent-accent"
        checked={selected}
        disabled={busy}
        aria-label={`选择「${doc.title}」`}
        onChange={(event) => onToggle(doc.id, event.target.checked)}
      />
      <div className="min-w-0 flex-1">
        <Link
          to={detailHref}
          state={detailState}
          className="block break-words text-sm font-medium text-text hover:text-accent focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent"
        >
          {doc.title}
        </Link>
        <p className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-[13px] leading-5 text-muted">
          {attribution && <span>{attribution}</span>}
          {attribution && <span aria-hidden="true">·</span>}
          <span className="num">{doc.chunk_count} 片段</span>
          <span aria-hidden="true" className="sm:hidden">·</span>
          <span className="num sm:hidden">{shortTime(doc.created_at)}</span>
          <span className="sm:hidden">{typeLabel[doc.source_type] ?? doc.source_type}</span>
          <span className="sm:hidden">{statusLabel[doc.status]}</span>
          {anomalyLabels.length > 0 && (
            <span className="inline-flex flex-wrap items-center gap-1">
              {anomalyLabels.map((kind) => (
                <span key={kind} className="rounded-control bg-surface px-1.5 text-[13px] leading-5 text-warning">
                  {kind === "warning" ? "解析警告" : kind === "unindexed" ? "未建索引" : "疑似重复"}
                </span>
              ))}
            </span>
          )}
        </p>
      </div>
      <span className="hidden shrink-0 items-center gap-2 text-xs text-muted sm:flex">
        <span>{typeLabel[doc.source_type] ?? doc.source_type}</span>
        {doc.status !== "ready" && (
          <Badge tone={statusTone[doc.status]}>{statusLabel[doc.status]}</Badge>
        )}
        <span className="num w-11 text-right">{shortTime(doc.created_at)}</span>
      </span>
      {onAssistant && (
        <button
          type="button"
          disabled={busy}
          onClick={() => onAssistant(doc)}
          className="hidden h-7 shrink-0 items-center rounded-control border border-line bg-ground px-2 text-xs font-medium text-text transition-[opacity,border-color] hover:border-accent sm:inline-flex sm:opacity-0 sm:group-hover:opacity-100 sm:focus-visible:opacity-100"
        >
          AI 整理
        </button>
      )}
      <ActionMenu label={`${doc.title} 的更多操作`}>
        <Link to={detailHref}>查看详情</Link>
        {onAssistant && <button disabled={busy} onClick={() => onAssistant(doc)}>AI 文档助手整理</button>}
        <button disabled={busy || doc.status === "processing"} onClick={() => onReparse(doc)}>重新解析</button>
        <button disabled={busy || doc.status === "processing"} onClick={() => onReindex(doc)}>重建索引</button>
        <button disabled={busy} onClick={() => onMove(doc)}>移动到分类</button>
        <button disabled={busy} className="text-negative" onClick={() => onDelete(doc)}>删除</button>
      </ActionMenu>
    </li>
  );
}

type RowHandlers = Omit<Parameters<typeof Row>[0], "row" | "selected" | "detailHref"> & {
  detailHref: (id: string) => string;
};

function ClusteredRowList({
  rows, selection, handlers,
}: {
  rows: DocumentRow[];
  selection: Set<string>;
  handlers: RowHandlers;
}) {
  const [openClusters, setOpenClusters] = useState<string[]>([]);
  const clusters = clusterRows(rows);
  return (
    <ul className="min-w-0">
      {clusters.map(({ primary, siblings }) => {
        const expanded = openClusters.includes(primary.doc.id);
        return (
          <li key={primary.doc.id} className="list-none">
            <Row
              row={primary}
              selected={selection.has(primary.doc.id)}
              {...handlers}
              detailHref={handlers.detailHref(primary.doc.id)}
            />
            {siblings.length > 0 && (
              <div className="border-t border-line/60 bg-surface/40 px-3 py-1.5 sm:pl-10">
                <button
                  type="button"
                  aria-expanded={expanded}
                  onClick={() => setOpenClusters((old) => (old.includes(primary.doc.id) ? old.filter((id) => id !== primary.doc.id) : [...old, primary.doc.id]))}
                  className="flex w-full items-center justify-between gap-2 rounded-row px-2.5 py-1.5 text-left text-xs transition-colors hover:bg-surface"
                >
                  <span className="inline-flex items-center gap-1.5 font-medium text-text">
                    {expanded ? <ChevronDown size={14} className="text-accent" aria-hidden="true" /> : <ChevronRight size={14} className="text-accent" aria-hidden="true" />}
                    <span>已自动折叠 {siblings.length} 个同类/多格式版本</span>
                  </span>
                  <span className="rounded-control border border-line bg-ground px-2 py-0.5 text-[11px] font-medium text-accent">
                    {expanded ? "收起" : `展开 ${siblings.length} 份`}
                  </span>
                </button>
                {expanded && (
                  <ul className="mt-2 overflow-hidden rounded-row border border-line/70 bg-ground">
                    {siblings.map((sibling) => (
                      <Row
                        key={sibling.doc.id}
                        row={sibling}
                        selected={selection.has(sibling.doc.id)}
                        {...handlers}
                        detailHref={handlers.detailHref(sibling.doc.id)}
                      />
                    ))}
                  </ul>
                )}
              </div>
            )}
          </li>
        );
      })}
    </ul>
  );
}

/** 讲次组：同讲多份资料折成一行组行，展开看明细。 */
function Lecture({
  group, expanded, onToggleOpen, selection, handlers,
}: {
  group: LectureGroup;
  expanded: boolean;
  onToggleOpen: () => void;
  selection: Set<string>;
  handlers: RowHandlers;
}) {
  // 单份资料的讲次不出组头：直接渲染成一条列表行，讲次名放在行的归属里。
  if (group.rows.length === 1) {
    const row = group.rows[0];
    return (
      <Row
        row={row}
        selected={selection.has(row.doc.id)}
        {...handlers}
        detailHref={handlers.detailHref(row.doc.id)}
      />
    );
  }
  const clustered = clusterRows(group.rows);
  // 若同讲内所有文档实际上归并成 1 个版本簇，直接按主行+折叠版本展示，减少一层嵌套。
  if (clustered.length === 1) {
    return <ClusteredRowList rows={group.rows} selection={selection} handlers={handlers} />;
  }
  const selectedCount = group.rows.filter((row) => selection.has(row.doc.id)).length;
  const allSelected = selectedCount === group.rows.length;
  return (
    <div className="min-w-0">
      <div className="flex min-w-0 items-center gap-2 rounded-row bg-surface/60 px-2 py-1.5 hover:bg-surface">
        <button
          type="button"
          aria-expanded={expanded}
          aria-label={`${expanded ? "收起" : "展开"}「${group.label}」`}
          onClick={onToggleOpen}
          className="flex h-9 w-7 shrink-0 items-center justify-center rounded text-muted hover:text-text"
        >
          {expanded ? <ChevronDown size={15} aria-hidden="true" /> : <ChevronRight size={15} aria-hidden="true" />}
        </button>
        <input
          type="checkbox"
          className="h-4 w-4 shrink-0 accent-accent"
          checked={allSelected}
          disabled={handlers.busy}
          aria-label={`选择讲次「${group.label}」下全部 ${group.rows.length} 份资料`}
          onChange={(event) => {
            for (const row of group.rows) handlers.onToggle(row.doc.id, event.target.checked);
          }}
        />
        <button type="button" onClick={onToggleOpen} className="flex min-w-0 flex-1 items-center gap-2 text-left">
          <span className="truncate text-[13px] font-medium text-text" title={group.label}>{group.label}</span>
          <span className="num shrink-0 rounded-control bg-ground px-1.5 text-[13px] leading-5 text-muted">
            同讲 {group.rows.length} 份
          </span>
        </button>
        <span className="num hidden w-16 shrink-0 text-right text-[13px] text-muted sm:block">{group.chunks} 片段</span>
        <span className="w-8 shrink-0" aria-hidden="true" />
      </div>
      {expanded && (
        <div className="ml-2 min-w-0 border-l border-line pl-1">
          <ClusteredRowList rows={group.rows} selection={selection} handlers={handlers} />
        </div>
      )}
    </div>
  );
}

/**
 * 资料库分组列表：学科 → 课程 → 讲次 → 资料。
 * 有可信的 /documents/scopes 归属时渲染课程层；接口不可用时课程层自动隐藏，退回「学科 → 讲次」。
 * 默认展开「最近使用」的学科；折叠状态记在组件内，筛选变化不会把用户已展开的组收起来。
 */
export function DocumentGroupList({
  groups, selection, defaultSubject, onToggleSelect, onSelectMany, busy,
  onAssistant, onReparse, onReindex, onMove, onDelete, detailHref, detailState,
}: {
  groups: SubjectGroup[];
  selection: Set<string>;
  defaultSubject: string | null;
  onToggleSelect: (id: string, checked: boolean) => void;
  onSelectMany: (ids: string[], checked: boolean) => void;
  busy: boolean;
  onAssistant?: (doc: Document) => void;
  onReparse: (doc: Document) => void;
  onReindex: (doc: Document) => void;
  onMove: (doc: Document) => void;
  onDelete: (doc: Document) => void;
  detailHref: (id: string) => string;
  detailState?: unknown;
}) {
  const showCourses = usesCourseGroups(groups);
  const [openSubjects, setOpenSubjects] = useState<string[]>(() => (defaultSubject ? [defaultSubject] : []));
  const [openCourses, setOpenCourses] = useState<string[]>([]);
  const [openLectures, setOpenLectures] = useState<string[]>([]);
  const [openSystemAssets, setOpenSystemAssets] = useState<string[]>([]);
  const seeded = useRef(false);

  useEffect(() => {
    if (seeded.current || !defaultSubject) return;
    seeded.current = true;
    setOpenSubjects((old) => (old.includes(defaultSubject) ? old : [...old, defaultSubject]));
    // 讲次默认收起：单份资料的讲次直接显示行，同讲多份的折成一行组等用户展开。
  }, [defaultSubject]);

  const toggle = (list: string[], value: string) => (list.includes(value) ? list.filter((item) => item !== value) : [...list, value]);
  const handlers = { busy, detailHref, detailState, onToggle: onToggleSelect, onAssistant, onReparse, onReindex, onMove, onDelete };

  function renderLectures(lectures: LectureGroup[], indent: string) {
    const isSystem = (row: DocumentRow) => row.doc.source_type === "pack" || row.doc.source_type === "archive";
    const userLectures = lectures
      .map((lecture) => ({ ...lecture, rows: lecture.rows.filter((row) => !isSystem(row)) }))
      .filter((lecture) => lecture.rows.length > 0);
    const namedLectures = userLectures.filter((lecture) => lecture.rows.length > 1 && lecture.label !== "未分讲次");
    const looseRows = userLectures
      .filter((lecture) => lecture.rows.length === 1 || lecture.label === "未分讲次")
      .flatMap((lecture) => lecture.rows);
    const systemRows = lectures.flatMap((lecture) => lecture.rows.filter(isSystem));
    const systemKey = lectures.map((l) => l.key).join("|") || "sys";
    const sysOpen = openSystemAssets.includes(systemKey);
    return (
      <>
        {namedLectures.map((lecture) => (
          <div key={lecture.key} className={indent}>
            <Lecture
              group={lecture}
              expanded={openLectures.includes(lecture.key)}
              onToggleOpen={() => setOpenLectures((old) => toggle(old, lecture.key))}
              selection={selection}
              handlers={handlers}
            />
          </div>
        ))}
        {looseRows.length > 0 && (
          <div className={indent}>
            <ClusteredRowList rows={looseRows} selection={selection} handlers={handlers} />
          </div>
        )}
        {systemRows.length > 0 && (
          <div className="mt-2 rounded-row border border-line bg-surface/50 px-3 py-2">
            <button
              type="button"
              onClick={() => setOpenSystemAssets((old) => toggle(old, systemKey))}
              className="flex w-full items-center gap-2 text-left text-xs font-medium text-muted hover:text-text"
            >
              {sysOpen ? <ChevronDown size={14} aria-hidden="true" /> : <ChevronRight size={14} aria-hidden="true" />}
              <span>内置知识包与学科归档（{systemRows.length} 份）</span>
            </button>
            {sysOpen && (
              <ul className="mt-1">
                {systemRows.map((row) => (
                  <Row
                    key={row.doc.id}
                    row={row}
                    selected={selection.has(row.doc.id)}
                    {...handlers}
                    detailHref={handlers.detailHref(row.doc.id)}
                  />
                ))}
              </ul>
            )}
          </div>
        )}
      </>
    );
  }

  return (
    <ul className="space-y-2" aria-label="资料分组列表">
      {groups.map((group) => {
        const open = openSubjects.includes(group.key);
        const ids = group.courses.flatMap((course) => course.lectures.flatMap((lecture) => lecture.rows.map((row) => row.doc.id)));
        const lectureCount = group.courses.reduce((sum, course) => sum + course.lectures.length, 0);
        const selectedCount = ids.filter((id) => selection.has(id)).length;
        return (
          <li key={group.key} className="min-w-0 overflow-hidden rounded-panel border border-line bg-ground">
            <div className="flex min-w-0 items-center gap-2 px-3 py-2">
              <button
                type="button"
                aria-expanded={open}
                aria-label={`${open ? "收起" : "展开"}学科「${group.label}」`}
                onClick={() => setOpenSubjects((old) => toggle(old, group.key))}
                className="flex h-9 w-7 shrink-0 items-center justify-center rounded text-muted hover:text-text"
              >
                {open ? <ChevronDown size={16} aria-hidden="true" /> : <ChevronRight size={16} aria-hidden="true" />}
              </button>
              <input
                type="checkbox"
                className="h-4 w-4 shrink-0 accent-accent"
                checked={selectedCount > 0 && selectedCount === ids.length}
                disabled={busy}
                aria-label={`选择学科「${group.label}」下全部 ${ids.length} 份资料`}
                onChange={(event) => onSelectMany(ids, event.target.checked)}
              />
              <span className="subject-dot shrink-0" style={subjectStyle(group.key)} aria-hidden="true" />
              <button
                type="button"
                onClick={() => setOpenSubjects((old) => toggle(old, group.key))}
                className="flex min-w-0 flex-1 items-center gap-2 text-left"
              >
                <span className="truncate text-sm font-medium text-text" title={group.label}>{group.label}</span>
                <span className="num shrink-0 rounded-control bg-surface px-1.5 text-[13px] leading-5 text-muted">{group.docCount} 份</span>
                {selectedCount > 0 && <span className="num shrink-0 text-[13px] text-accent">已选 {selectedCount}</span>}
              </button>
              <span className="num hidden shrink-0 text-[13px] text-muted sm:block">{group.chunks} 片段</span>
            </div>
            {open && (
              <div className="min-w-0 border-t border-line bg-ground px-2 pb-2">
                <div className="flex min-w-0 flex-wrap items-center gap-2 py-1 text-[13px] text-muted">
                  <Layers size={14} aria-hidden="true" />
                  <span>
                    {showCourses ? `${group.courses.filter((course) => course.trusted).length} 门课程 · ` : ""}
                    {lectureCount} 个讲次
                  </span>
                </div>
                {showCourses
                  ? group.courses.map((course) => {
                    const courseOpen = course.trusted && openCourses.includes(`${group.key}:${course.key}`);
                    if (!course.trusted) {
                      // 未归课程：不显示课程组头，直接列讲次（不猜）。
                      return <div key={`${group.key}:none`} className="min-w-0">{renderLectures(course.lectures, "")}</div>;
                    }
                    return (
                      <div key={`${group.key}:${course.key}`} className="mb-1 min-w-0 overflow-hidden rounded-row border border-line">
                        <div className="flex min-w-0 items-center gap-2 bg-surface px-2 py-1.5">
                          <button
                            type="button"
                            aria-expanded={courseOpen}
                            aria-label={`${courseOpen ? "收起" : "展开"}课程「${course.label}」`}
                            onClick={() => setOpenCourses((old) => toggle(old, `${group.key}:${course.key}`))}
                            className="flex h-8 w-6 shrink-0 items-center justify-center rounded text-muted hover:text-text"
                          >
                            {courseOpen ? <ChevronDown size={14} aria-hidden="true" /> : <ChevronRight size={14} aria-hidden="true" />}
                          </button>
                          <button
                            type="button"
                            onClick={() => setOpenCourses((old) => toggle(old, `${group.key}:${course.key}`))}
                            className="flex min-w-0 flex-1 items-center gap-2 text-left"
                          >
                            <span className="truncate text-[13px] font-medium text-text" title={course.label}>{course.label}</span>
                            <span className="num shrink-0 rounded-control bg-ground px-1.5 text-[13px] leading-5 text-muted">{course.docCount} 份</span>
                          </button>
                          <span className="num hidden shrink-0 text-[13px] text-muted sm:block">{course.lectures.length} 讲</span>
                        </div>
                        {courseOpen && <div className="min-w-0 px-1 pb-1">{renderLectures(course.lectures, "")}</div>}
                      </div>
                    );
                  })
                  : renderLectures(group.courses.flatMap((course) => course.lectures), "")}
              </div>
            )}
          </li>
        );
      })}
    </ul>
  );
}
