import clsx from "clsx";
import type { Document } from "../../api/types";
import { type DocumentRow, type SubjectGroup } from "../../utils/documentGroups";
import { subjectStyle } from "../../utils/colors";
import { ActionMenu } from "../ActionMenu";
import { Badge } from "../Badge";

/** 单份资料极简行：只展示标题、来源学科（可选）与异常提醒；正常资料零噪音。 */
function MinimalRow({
  row,
  subjectName,
  showSubjectTag,
  selected,
  batchActive,
  onPreview,
  onToggle,
  onAssistant,
  onRepairWeakPages,
  onReparse,
  onReindex,
  onMove,
  onDelete,
  busy,
}: {
  row: DocumentRow;
  subjectName?: string;
  showSubjectTag: boolean;
  selected: boolean;
  batchActive: boolean;
  onPreview: (doc: Document) => void;
  onToggle: (id: string, checked: boolean) => void;
  onAssistant?: (doc: Document) => void;
  onRepairWeakPages?: (doc: Document) => void;
  onReparse: (doc: Document) => void;
  onReindex: (doc: Document) => void;
  onMove: (doc: Document) => void;
  onDelete: (doc: Document) => void;
  busy: boolean;
}) {
  const { doc } = row;
  const isFailed = doc.status === "failed";
  const isProcessing = doc.status === "processing";
  const hasWarning = row.anomalies.includes("warning");
  const hasDuplicate = row.anomalies.includes("duplicate");

  return (
    <li
      className={clsx(
        "group/row flex min-w-0 items-center gap-3 px-4 py-3 transition-colors hover:bg-surface/50",
        selected && "bg-active",
      )}
    >
      <input
        type="checkbox"
        className={clsx(
          "h-4 w-4 shrink-0 accent-accent transition-opacity",
          batchActive || selected ? "opacity-100" : "opacity-0 group-hover/row:opacity-100 focus-visible:opacity-100",
        )}
        checked={selected}
        disabled={busy}
        aria-label={`选择「${doc.title}」`}
        onChange={(event) => onToggle(doc.id, event.target.checked)}
      />

      <button
        type="button"
        onClick={() => onPreview(doc)}
        className="min-w-0 flex-1 text-left focus-visible:outline-none"
      >
        <span className="block truncate text-sm font-medium text-text group-hover/row:text-accent">
          {doc.title}
        </span>
        {(showSubjectTag && subjectName) && (
          <span className="mt-0.5 inline-flex items-center gap-1.5 text-xs text-muted">
            {doc.subject_id && (
              <span className="subject-dot" style={subjectStyle(doc.subject_id)} aria-hidden="true" />
            )}
            <span>{subjectName}</span>
          </span>
        )}
      </button>

      <div className="flex shrink-0 items-center gap-2">
        {isFailed && <Badge tone="negative">解析失败</Badge>}
        {isProcessing && <Badge tone="warning">处理中</Badge>}
        {hasWarning && (
          <span title={doc.warnings?.slice(0, 2).join("；") || "存在可核对的解析异常"}>
            <Badge tone="warning">解析警告</Badge>
          </span>
        )}
        {!isFailed && !isProcessing && hasDuplicate && <Badge tone="warning">可合并</Badge>}

        <div className="opacity-70 transition-opacity group-hover/row:opacity-100">
          <ActionMenu label={`「${doc.title}」操作`}>
            {onRepairWeakPages && doc.source_type === "pdf" && !isProcessing && (
              <button type="button" disabled={busy} onClick={() => onRepairWeakPages(doc)}>智能补识弱页</button>
            )}
            <button type="button" disabled={busy} onClick={() => onPreview(doc)}>预览正文</button>
            {onAssistant && <button type="button" disabled={busy} onClick={() => onAssistant(doc)}>AI 整理与勘正</button>}
            <button type="button" disabled={busy} onClick={() => onMove(doc)}>移动到学科</button>
            <button type="button" disabled={busy} onClick={() => onReparse(doc)}>重新解析</button>
            <button type="button" disabled={busy} onClick={() => onReindex(doc)}>重建索引</button>
            <button type="button" disabled={busy} className="text-negative" onClick={() => onDelete(doc)}>删除</button>
          </ActionMenu>
        </div>
      </div>
    </li>
  );
}

/** 极简扁平资料列表：左侧选什么，右侧直接平铺展示，不再套一层学科折叠。 */
export function DocumentGroupList({
  groups,
  selection,
  showSubjectTag = true,
  onPreview,
  onToggleSelect,
  busy,
  onAssistant,
  onRepairWeakPages,
  onReparse,
  onReindex,
  onMove,
  onDelete,
}: {
  groups: SubjectGroup[];
  selection: Set<string>;
  defaultSubject?: string;
  flatSingleGroup?: boolean;
  showSubjectTag?: boolean;
  onPreview: (doc: Document) => void;
  onToggleSelect: (id: string, checked: boolean) => void;
  onSelectMany?: (ids: string[], checked: boolean) => void;
  busy: boolean;
  onAssistant?: (doc: Document) => void;
  onRepairWeakPages?: (doc: Document) => void;
  onReparse: (doc: Document) => void;
  onReindex: (doc: Document) => void;
  onMove: (doc: Document) => void;
  onDelete: (doc: Document) => void;
  detailHref?: (id: string) => string;
  detailState?: unknown;
}) {
  const flatItems = groups.flatMap((group) =>
    group.courses.flatMap((course) =>
      course.lectures.flatMap((lecture) =>
        lecture.rows.map((row) => ({ row, subjectName: group.label })),
      ),
    ),
  );
  const batchActive = selection.size > 0;

  return (
    <ul className="divide-y divide-line overflow-hidden rounded-panel border border-line bg-ground">
      {flatItems.map(({ row, subjectName }) => (
        <MinimalRow
          key={row.doc.id}
          row={row}
          subjectName={subjectName}
          showSubjectTag={showSubjectTag}
          selected={selection.has(row.doc.id)}
          batchActive={batchActive}
          onPreview={onPreview}
          onToggle={onToggleSelect}
          onAssistant={onAssistant}
          onRepairWeakPages={onRepairWeakPages}
          onReparse={onReparse}
          onReindex={onReindex}
          onMove={onMove}
          onDelete={onDelete}
          busy={busy}
        />
      ))}
    </ul>
  );
}
