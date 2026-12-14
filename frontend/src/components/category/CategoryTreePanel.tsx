import { useEffect, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import clsx from "clsx";
import {
  ChevronDown, ChevronRight, FolderPlus, MoreHorizontal, PanelLeftClose, Pencil, Plus, Trash2, Move, X,
} from "lucide-react";
import { assignSubjectCategory, deleteCategory, type CategoryNode, type CategorizedSubject } from "../../api/categories";
import { api } from "../../api/client";
import { Button } from "../Button";
import { ConfirmActionDialog } from "../ConfirmActionDialog";
import { Skeleton } from "../Skeleton";
import { useToast } from "../Toast";
import { categoryCounts, categoryPath, rootCounts } from "../../utils/categories";
import { subjectStyle } from "../../utils/colors";
import { CategoryEditDialog, CategoryMoveDialog, SubjectAssignDialog } from "./CategoryDialogs";

type MenuState = { node: CategoryNode; anchor: HTMLElement } | null;
type EditState = { mode: "create"; parent: CategoryNode | null } | { mode: "rename"; node: CategoryNode } | null;

function menuPosition(anchor: HTMLElement) {
  const rect = anchor.getBoundingClientRect();
  const width = Math.min(232, window.innerWidth - 16);
  const left = Math.max(8, Math.min(rect.right - width, window.innerWidth - width - 8));
  const openUp = rect.bottom + 360 > window.innerHeight && rect.top > 360;
  const top = openUp ? Math.max(8, rect.top - 360) : Math.min(rect.bottom + 4, window.innerHeight - 120);
  const maxHeight = Math.max(160, openUp ? rect.top - 12 : window.innerHeight - top - 8);
  return { position: "fixed" as const, top, left, width, maxHeight };
}

function MenuItem({ children, icon, onClick, disabled }: {
  children: ReactNode; icon: ReactNode; onClick: () => void; disabled?: boolean;
}) {
  return (
    <button
      type="button"
      role="menuitem"
      disabled={disabled}
      onClick={onClick}
      className="flex w-full items-center gap-2 rounded px-3 py-2 text-left text-[13px] text-text hover:bg-surface focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent disabled:cursor-not-allowed disabled:opacity-50 disabled:hover:bg-transparent"
    >
      <span className="shrink-0 text-muted" aria-hidden="true">{icon}</span>
      <span className="min-w-0 flex-1 truncate">{children}</span>
    </button>
  );
}

/** 资料库左侧分类树：展开/选中、节点 ⋯ 菜单、未分类学科归类。 */
export function CategoryTreePanel({
  categories, loading, error, selectedId, subjects, onSelect, onRetry, onChanged, progress: _progress,
  onCollapse, onClose, focusClose = false, className,
}: {
  categories: CategoryNode[];
  loading: boolean;
  error: string;
  selectedId: string | null;
  subjects: CategorizedSubject[];
  onSelect: (id: string | null) => void;
  onRetry: () => void;
  onChanged: () => void | Promise<void>;
  /** 节点 id（根节点用空串）→ 掌握度百分比；没有数据的节点不显示徽章。 */
  progress?: Record<string, number>;
  onCollapse?: () => void;
  onClose?: () => void;
  focusClose?: boolean;
  className?: string;
}) {
  const toast = useToast();
  const [expanded, setExpanded] = useState<Set<string>>(() => new Set());
  const seeded = useRef(false);
  const [menu, setMenu] = useState<MenuState>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const [editing, setEditing] = useState<EditState>(null);
  const [moving, setMoving] = useState<CategoryNode | null>(null);
  const [assigning, setAssigning] = useState<CategorizedSubject | null>(null);
  const [confirming, setConfirming] = useState<
    | { kind: "delete"; node: CategoryNode }
    | { kind: "unassign"; subject: CategorizedSubject }
    | { kind: "batch-delete-subjects"; ids: string[] }
    | null
  >(null);
  const [busy, setBusy] = useState(false);
  const [managingUnassigned, setManagingUnassigned] = useState(false);
  const [unassignedQuery, setUnassignedQuery] = useState("");
  const [selectedUnassigned, setSelectedUnassigned] = useState<Set<string>>(() => new Set());

  useEffect(() => {
    if (seeded.current || !categories.length) return;
    seeded.current = true;
    setExpanded(new Set(categories.map((node) => node.id)));
  }, [categories]);

  // 深链接选中节点时展开它的全部祖先。
  useEffect(() => {
    if (!selectedId) return;
    const path = categoryPath(categories, selectedId);
    if (path.length < 2) return;
    setExpanded((old) => {
      const next = new Set(old);
      path.slice(0, -1).forEach((node) => next.add(node.id));
      return next;
    });
  }, [selectedId, categories]);

  useEffect(() => {
    if (!menu) return;
    const close = () => setMenu(null);
    const onPointer = (event: MouseEvent) => {
      const target = event.target;
      if (!(target instanceof Node)) return;
      if (menuRef.current?.contains(target) || menu.anchor.contains(target)) return;
      close();
    };
    const onKey = (event: KeyboardEvent) => { if (event.key === "Escape") close(); };
    const onScroll = (event: Event) => {
      if (event.target instanceof Node && menuRef.current?.contains(event.target)) return;
      close();
    };
    document.addEventListener("mousedown", onPointer);
    document.addEventListener("keydown", onKey);
    window.addEventListener("resize", close);
    document.addEventListener("scroll", onScroll, true);
    menuRef.current?.querySelector<HTMLButtonElement>("button:not([disabled])")?.focus({ preventScroll: true });
    return () => {
      document.removeEventListener("mousedown", onPointer);
      document.removeEventListener("keydown", onKey);
      window.removeEventListener("resize", close);
      document.removeEventListener("scroll", onScroll, true);
      menu.anchor.focus({ preventScroll: true });
    };
  }, [menu]);

  function select(id: string | null) {
    onSelect(id);
    onClose?.();
  }

  function toggle(id: string) {
    setExpanded((old) => {
      const next = new Set(old);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  async function unassign(subject: CategorizedSubject) {
    setMenu(null);
    setBusy(true);
    try {
      await assignSubjectCategory(subject.id, null);
      toast(`「${subject.name}」已移出分类`, "success");
      await onChanged();
    } finally {
      setBusy(false);
    }
  }

  async function remove(node: CategoryNode) {
    setMenu(null);
    setBusy(true);
    try {
      await deleteCategory(node.id);
      toast("分类已删除", "success");
      if (selectedId === node.id) onSelect(null);
      await onChanged();
    } finally {
      setBusy(false);
    }
  }

  async function batchDeleteSubjects(ids: string[]) {
    if (!ids.length) return;
    setBusy(true);
    try {
      const results = await Promise.allSettled(ids.map((id) => api.deleteSubject(id)));
      const okCount = results.filter((r) => r.status === "fulfilled").length;
      const failCount = results.length - okCount;
      if (okCount > 0) {
        toast(failCount > 0 ? `已删除 ${okCount} 个学科，${failCount} 个失败` : `已删除 ${okCount} 个未分类学科`, failCount > 0 ? "error" : "success");
      } else {
        toast("删除失败，请稍后重试", "error");
      }
      setSelectedUnassigned(new Set());
      if (okCount === results.length) {
        setManagingUnassigned(false);
      }
      await onChanged();
    } finally {
      setBusy(false);
    }
  }

  const unassigned = subjects.filter((subject) => !subject.category_id);
  const needle = unassignedQuery.trim().toLowerCase();
  const visibleUnassigned = needle
    ? unassigned.filter((subject) => subject.name.toLowerCase().includes(needle))
    : unassigned;
  const visibleSelectedCount = visibleUnassigned.filter((s) => selectedUnassigned.has(s.id)).length;
  const allVisibleSelected = visibleUnassigned.length > 0 && visibleSelectedCount === visibleUnassigned.length;
  // 根节点要覆盖全部学科/资料；未分类学科不在任何分类的聚合计数里，单独补上。
  const totals = rootCounts(categories);
  for (const subject of unassigned) {
    totals.subjects += 1;
    totals.documents += subject.document_count;
  }
  const menuSubjects = menu ? subjects.filter((subject) => subject.category_id === menu.node.id) : [];
  const blockedDelete = Boolean(menu && (menu.node.children.length || menu.node.has_children || menuSubjects.length));

  function renderNodes(nodes: CategoryNode[]): ReactNode {
    return nodes.map((node) => {
      const open = expanded.has(node.id);
      const selected = selectedId === node.id;
      const hasChildren = node.children.length > 0;
      return (
        <div key={node.id}>
          <div className={clsx("group/node flex items-center gap-0.5 rounded-row pr-0.5", selected && "bg-active")}>
            <button
              type="button"
              aria-label={hasChildren ? `${open ? "收起" : "展开"}「${node.name}」` : undefined}
              aria-expanded={hasChildren ? open : undefined}
              disabled={!hasChildren}
              onClick={() => toggle(node.id)}
              className="flex h-8 w-5 shrink-0 items-center justify-center rounded text-muted disabled:cursor-default"
            >
              {hasChildren
                ? (open ? <ChevronDown size={13} aria-hidden="true" /> : <ChevronRight size={13} aria-hidden="true" />)
                : <span aria-hidden="true" className="block h-1 w-1 rounded-full bg-control" />}
            </button>
            <button
              type="button"
              aria-current={selected ? "true" : undefined}
              onClick={() => select(node.id)}
              className="flex h-8 min-w-0 flex-1 items-center justify-between gap-2 rounded-row px-1.5 text-left hover:bg-surface focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent"
            >
              {(() => {
                const counts = categoryCounts(node);
                return (
                  <>
                    <span className={clsx("truncate text-[13px]", selected ? "font-medium text-text" : counts.documents ? "text-text" : "text-muted")} title={node.name}>
                      {node.name}
                    </span>
                    {counts.documents > 0 && (
                      <span className="num shrink-0 text-[11px] text-muted">{counts.documents}</span>
                    )}
                  </>
                );
              })()}
            </button>
            <button
              type="button"
              aria-label={`「${node.name}」的更多操作`}
              aria-haspopup="menu"
              aria-expanded={menu?.node.id === node.id}
              onClick={(event) => {
                event.stopPropagation();
                setMenu(menu?.node.id === node.id ? null : { node, anchor: event.currentTarget });
              }}
              className={clsx(
                "flex h-7 w-6 shrink-0 items-center justify-center rounded text-muted transition-opacity hover:bg-surface hover:text-text",
                menu?.node.id === node.id ? "opacity-100" : "opacity-0 group-hover/node:opacity-100 focus-visible:opacity-100",
              )}
            >
              <MoreHorizontal size={14} aria-hidden="true" />
            </button>
          </div>
          {open && hasChildren && (
            <div className="ml-2.5 border-l border-line pl-1">{renderNodes(node.children)}</div>
          )}
        </div>
      );
    });
  }

  return (
    <div className={clsx("flex min-h-0 flex-1 flex-col", className)}>
      <div className="mb-2 flex shrink-0 items-center gap-1 border-b border-line pb-2">
        <h2 className="min-w-0 flex-1 truncate px-1 text-sm font-medium">分类</h2>
        <button type="button" aria-label="新建根分类" title="新建根分类" onClick={() => setEditing({ mode: "create", parent: null })}
          className="flex h-8 w-8 shrink-0 items-center justify-center rounded text-muted hover:bg-surface hover:text-text">
          <Plus size={16} aria-hidden="true" />
        </button>
        {onCollapse && (
          <button type="button" aria-label="收起分类树" title="收起分类树" onClick={onCollapse}
            className="flex h-8 w-8 shrink-0 items-center justify-center rounded text-muted hover:bg-surface hover:text-text">
            <PanelLeftClose size={16} aria-hidden="true" />
          </button>
        )}
        {onClose && (
          <button type="button" aria-label="关闭分类" title="关闭分类" autoFocus={focusClose} onClick={onClose}
            className="flex h-8 w-8 shrink-0 items-center justify-center rounded text-muted hover:bg-surface hover:text-text">
            <X size={16} aria-hidden="true" />
          </button>
        )}
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain pr-0.5">
        {loading && !categories.length ? (
          <div className="px-1 py-1"><Skeleton rows={5} rowClassName="h-8" label="加载分类…" /></div>
        ) : error && !categories.length ? (
          <div className="space-y-2 px-1 py-2 text-sm">
            <p role="alert" className="text-negative">{error}</p>
            <Button variant="secondary" onClick={onRetry}>重试</Button>
          </div>
        ) : (
          <>
            <button
              type="button"
              aria-current={!selectedId ? "true" : undefined}
              onClick={() => select(null)}
              className={clsx("flex h-9 w-full items-center justify-between gap-2 rounded-row px-2 text-left hover:bg-surface", !selectedId && "bg-active")}
            >
              <span className="truncate text-[13px] font-medium">全部资料</span>
              <span className="num shrink-0 text-[11px] text-muted">{totals.documents}</span>
            </button>
            {categories.length ? (
              <div className="mt-1">{renderNodes(categories)}</div>
            ) : (
              <p className="px-2 py-3 text-[13px] text-muted">还没有分类。点上方 + 新建根分类。</p>
            )}
            {unassigned.length > 0 && (
              <div className="mt-3 border-t border-line pt-2">
                <div className="flex items-center justify-between gap-2 px-2 pb-1">
                  <p className="text-[12px] text-muted">未分类学科（{unassigned.length}）</p>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => {
                      setManagingUnassigned((prev) => {
                        if (prev) {
                          setSelectedUnassigned(new Set());
                          setUnassignedQuery("");
                        }
                        return !prev;
                      });
                    }}
                    className="rounded-control px-1.5 py-0.5 text-[12px] font-medium text-accent hover:bg-surface disabled:opacity-50"
                  >
                    {managingUnassigned ? "完成" : "管理"}
                  </button>
                </div>

                {(managingUnassigned || unassigned.length > 10) && (
                  <div className="px-2 pb-1.5">
                    <input
                      type="search"
                      value={unassignedQuery}
                      onChange={(event) => setUnassignedQuery(event.target.value)}
                      placeholder="筛选未分类学科…"
                      aria-label="筛选未分类学科"
                      className="h-7 w-full rounded-control border border-line bg-ground px-2 text-[12px] text-text placeholder:text-muted focus:border-accent focus:outline-none"
                    />
                  </div>
                )}

                {managingUnassigned && (
                  <div className="mx-2 mb-1.5 flex items-center justify-between gap-2 rounded-row border border-line bg-surface px-2 py-1.5 text-[12px]">
                    <label className="flex cursor-pointer items-center gap-1.5 text-text">
                      <input
                        type="checkbox"
                        checked={allVisibleSelected}
                        disabled={busy || visibleUnassigned.length === 0}
                        onChange={(event) => {
                          const checked = event.target.checked;
                          setSelectedUnassigned((old) => {
                            const next = new Set(old);
                            for (const item of visibleUnassigned) {
                              if (checked) next.add(item.id);
                              else next.delete(item.id);
                            }
                            return next;
                          });
                        }}
                      />
                      <span>全选 ({selectedUnassigned.size})</span>
                    </label>
                    <button
                      type="button"
                      disabled={busy || selectedUnassigned.size === 0}
                      onClick={() =>
                        setConfirming({
                          kind: "batch-delete-subjects",
                          ids: Array.from(selectedUnassigned),
                        })
                      }
                      className="rounded-control px-2 py-0.5 font-medium text-negative hover:bg-ground disabled:cursor-not-allowed disabled:opacity-40"
                    >
                      删除选中
                    </button>
                  </div>
                )}

                {visibleUnassigned.length === 0 ? (
                  <p className="px-2 py-2 text-[12px] text-muted">没有匹配的未分类学科</p>
                ) : (
                  visibleUnassigned.map((subject) => {
                    const checked = selectedUnassigned.has(subject.id);
                    const toggleItem = () => {
                      setSelectedUnassigned((old) => {
                        const next = new Set(old);
                        if (next.has(subject.id)) next.delete(subject.id);
                        else next.add(subject.id);
                        return next;
                      });
                    };
                    return (
                      <div
                        key={subject.id}
                        className={clsx(
                          "flex items-center gap-2 rounded-row px-2 py-1 hover:bg-surface",
                          managingUnassigned && "cursor-pointer",
                          managingUnassigned && checked && "bg-surface",
                        )}
                        onClick={managingUnassigned ? toggleItem : undefined}
                      >
                        {managingUnassigned ? (
                          <input
                            type="checkbox"
                            checked={checked}
                            disabled={busy}
                            aria-label={`选择「${subject.name}」`}
                            onChange={toggleItem}
                            onClick={(event) => event.stopPropagation()}
                          />
                        ) : (
                          <span className="subject-dot shrink-0" style={subjectStyle(subject.id)} aria-hidden="true" />
                        )}
                        <span className="min-w-0 flex-1 truncate text-[13px]" title={subject.name}>{subject.name}</span>
                        {!managingUnassigned && (
                          <button type="button" disabled={busy} onClick={() => setAssigning(subject)}
                            aria-label={`把「${subject.name}」移动到分类`}
                            className="shrink-0 rounded-control px-2 py-1 text-[12px] text-accent hover:bg-ground disabled:opacity-50">
                            归类
                          </button>
                        )}
                      </div>
                    );
                  })
                )}
              </div>
            )}
          </>
        )}
      </div>
      {menu && createPortal(
        <div
          ref={menuRef}
          role="menu"
          aria-label={`「${menu.node.name}」的分类操作`}
          style={menuPosition(menu.anchor)}
          className="z-[60] overflow-y-auto overscroll-contain rounded-row border border-line bg-ground p-1 shadow-float"
        >
          <MenuItem icon={<FolderPlus size={15} />} onClick={() => { setMenu(null); setEditing({ mode: "create", parent: menu.node }); }}>
            新建子分类
          </MenuItem>
          <MenuItem icon={<Pencil size={15} />} onClick={() => { setMenu(null); setEditing({ mode: "rename", node: menu.node }); }}>
            重命名
          </MenuItem>
          <MenuItem icon={<Move size={15} />} onClick={() => { setMenu(null); setMoving(menu.node); }}>
            移动
          </MenuItem>
          {menuSubjects.length > 0 && (
            <>
              <p className="mt-1 border-t border-line px-3 pb-1 pt-2 text-[13px] text-muted">学科归属</p>
              {menuSubjects.map((subject) => (
                <div key={subject.id} className="flex items-center gap-2 rounded px-3 py-1.5">
                  <span className="min-w-0 flex-1 truncate text-[13px]" title={subject.name}>{subject.name}</span>
                  <button type="button" disabled={busy} onClick={() => { setMenu(null); setConfirming({ kind: "unassign", subject }); }}
                    className="shrink-0 rounded-control px-2 py-1 text-[13px] text-muted hover:bg-surface hover:text-text disabled:opacity-50">
                    移出
                  </button>
                </div>
              ))}
            </>
          )}
          <div className="mt-1 border-t border-line pt-1">
            <MenuItem icon={<Trash2 size={15} />} disabled={blockedDelete || busy} onClick={() => { setMenu(null); setConfirming({ kind: "delete", node: menu.node }); }}>
              删除分类
            </MenuItem>
            {blockedDelete && <p className="px-3 pb-1 text-[13px] text-muted">含子分类或学科，请先移空。</p>}
          </div>
        </div>,
        document.body,
      )}
      {editing && (
        <CategoryEditDialog
          mode={editing.mode}
          node={editing.mode === "rename" ? editing.node : null}
          parent={editing.mode === "create" ? editing.parent : null}
          categories={categories}
          onClose={() => setEditing(null)}
          onSaved={async () => {
            if (editing.mode === "create" && editing.parent) {
              const parentId = editing.parent.id;
              setExpanded((old) => new Set(old).add(parentId));
            }
            await onChanged();
          }}
        />
      )}
      {moving && (
        <CategoryMoveDialog
          node={moving}
          categories={categories}
          onClose={() => setMoving(null)}
          onSaved={async (targetParentId) => {
            if (targetParentId) setExpanded((old) => new Set(old).add(targetParentId));
            await onChanged();
          }}
        />
      )}
      {assigning && (
        <SubjectAssignDialog subject={assigning} categories={categories} onClose={() => setAssigning(null)} onSaved={onChanged} />
      )}
      {confirming && <ConfirmActionDialog
        title={
          confirming.kind === "delete"
            ? "删除分类"
            : confirming.kind === "batch-delete-subjects"
              ? `删除 ${confirming.ids.length} 个未分类学科`
              : "移出分类"
        }
        confirmLabel={confirming.kind === "unassign" ? "确认移出" : "确认删除"}
        description={
          confirming.kind === "delete"
            ? `确定删除分类「${confirming.node.name}」？此操作无法撤销。`
            : confirming.kind === "batch-delete-subjects"
              ? `确定删除选中的 ${confirming.ids.length} 个未分类学科？其下课程与学习记录将一并移除，此操作无法撤销。`
              : `确定将学科「${confirming.subject.name}」移出分类？学科及其资料将保留，可在未分类学科中找到。`
        }
        onClose={() => setConfirming(null)}
        onConfirm={() =>
          confirming.kind === "delete"
            ? remove(confirming.node)
            : confirming.kind === "batch-delete-subjects"
              ? batchDeleteSubjects(confirming.ids)
              : unassign(confirming.subject)
        }
      />}
    </div>
  );
}
