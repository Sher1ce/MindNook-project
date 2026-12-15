import { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "../../api/client";
import type { LearnerMemory, MemoryStatus, MemoryTier, Subject } from "../../api/types";
import { Button } from "../Button";
import { ConfirmActionDialog } from "../ConfirmActionDialog";
import { MarkdownAnswer } from "../MarkdownAnswer";
import { Modal } from "../Modal";
import { Skeleton } from "../Skeleton";
import { useToast } from "../Toast";

const TIER_TABS: { key: "" | MemoryTier; label: string }[] = [
  { key: "", label: "全部" },
  { key: "core", label: "中枢核心" },
  { key: "subject", label: "学科画像" },
  { key: "chapter", label: "章节水位" },
  { key: "event", label: "提问与反馈" },
];

const EVENT_KIND_LABELS: Record<string, string> = {
  questioning: "提问盲区",
  training: "定时训练",
  practice: "边学边练",
  self_eval: "防蒙对校准",
};

const QUICK_PREFERENCES = [
  { title: "讲解风格：先直觉后推导", summary: "遇到新概念或公式时，先用生活类比建立直觉，再展开数学或代码推导。" },
  { title: "易错习惯：重点抓边界条件", summary: "做题时容易忽略边界条件（如正负号、下标越界、定义域限制），批改与提示时优先提醒。" },
  { title: "巩固偏好：做对也追问原理", summary: "即使选择题答对，只要有蒙对或排除法嫌疑，也希望追问底层原理并给 1 道变式题。" },
] as const;

interface AllMemoriesPanelProps {
  subjects: Subject[];
  subjectFilter: string;
  createNonce: number;
  consolidateNonce: number;
  onConsolidatingChange?: (busy: boolean) => void;
}

/** 智慧库「全部记忆」视图：完整保留四层记忆筛选、新建、编辑、解决、巩固与删除功能。 */
export function AllMemoriesPanel({
  subjects,
  subjectFilter,
  createNonce,
  consolidateNonce,
  onConsolidatingChange,
}: AllMemoriesPanelProps) {
  const toast = useToast();
  const [items, setItems] = useState<LearnerMemory[]>([]);
  const [byTier, setByTier] = useState<Record<string, number>>({});
  const [loading, setLoading] = useState(true);
  const [bootstrapping, setBootstrapping] = useState(false);

  const [tierFilter, setTierFilter] = useState<string>("");
  const [statusFilter, setStatusFilter] = useState<string>("active");
  const [query, setQuery] = useState<string>("");

  const [createOpen, setCreateOpen] = useState(false);
  const [editing, setEditing] = useState<LearnerMemory | null>(null);
  const [deleting, setDeleting] = useState<LearnerMemory | null>(null);
  const [selecting, setSelecting] = useState(false);
  const [selectedIds, setSelectedIds] = useState<Set<string>>(() => new Set());
  const [batchDeleting, setBatchDeleting] = useState(false);
  const [formTier, setFormTier] = useState<MemoryTier>("core");
  const [formSubjectId, setFormSubjectId] = useState<string>("");
  const [formTitle, setFormTitle] = useState<string>("");
  const [formSummary, setFormSummary] = useState<string>("");
  const [formErrorTag, setFormErrorTag] = useState<string>("");
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.memories({
        tier: tierFilter || undefined,
        subject_id: subjectFilter || undefined,
        status: statusFilter || undefined,
        q: query.trim() || undefined,
        limit: 120,
      });
      setItems(res.items);
      setByTier(res.by_tier);
    } catch (error) {
      toast(error);
    } finally {
      setLoading(false);
    }
  }, [tierFilter, subjectFilter, statusFilter, query, toast]);

  useEffect(() => {
    void load();
  }, [load]);

  const openCreate = useCallback(() => {
    setEditing(null);
    setFormTier("core");
    setFormSubjectId(subjectFilter || "");
    setFormTitle("");
    setFormSummary("");
    setFormErrorTag("");
    setCreateOpen(true);
  }, [subjectFilter]);

  useEffect(() => {
    if (createNonce > 0) openCreate();
  }, [createNonce, openCreate]);

  useEffect(() => {
    if (consolidateNonce <= 0) return;
    let active = true;
    onConsolidatingChange?.(true);
    void api.consolidateMemories(subjectFilter || null)
      .then((result) => {
        if (!active) return;
        const promoted = result.promoted_subject.length + result.promoted_core.length;
        toast(`巩固整理完成：上浮 ${promoted} 条规律，更新 ${result.resolved_count} 条记录。`, "success");
        void load();
      })
      .catch((error) => {
        if (active) toast(error);
      })
      .finally(() => {
        if (active) onConsolidatingChange?.(false);
      });
    return () => { active = false; };
  }, [consolidateNonce, subjectFilter, load, toast, onConsolidatingChange]);

  const subjectMap = useMemo(() => new Map(subjects.map((s) => [s.id, s.name])), [subjects]);
  const coreItems = useMemo(() => items.filter((item) => item.tier === "core"), [items]);
  const scopedGroups = useMemo(() => {
    const groups = new Map<string, { label: string; rows: LearnerMemory[] }>();
    for (const item of items) {
      if (item.tier === "core") continue;
      const key = item.subject_id || "__general__";
      const label = item.subject_id ? (subjectMap.get(item.subject_id) ?? "指定学科") : "未绑定学科";
      const bucket = groups.get(key) ?? { label, rows: [] };
      bucket.rows.push(item);
      groups.set(key, bucket);
    }
    return Array.from(groups.entries());
  }, [items, subjectMap]);

  async function handleQuickPreference(preset: (typeof QUICK_PREFERENCES)[number]) {
    try {
      await api.createMemory({ tier: "core", title: preset.title, summary: preset.summary });
      toast(`已加入中枢记忆：${preset.title}`, "success");
      await load();
    } catch (error) {
      toast(error);
    }
  }

  async function handleSeedFromMastery() {
    setBootstrapping(true);
    try {
      const weak = await api.masteryWeak(2, true);
      let created = 0;
      for (const group of weak.groups) {
        if (!group.subject_id || group.items.length === 0) continue;
        const pointNames = group.items.map((item) => item.name).join("、");
        const tag = group.top_error_tags?.[0]?.tag ?? null;
        await api.createMemory({
          tier: "subject",
          subject_id: group.subject_id,
          title: `${group.subject_name} · 初始薄弱关注`,
          summary: `当前共有 ${group.total_weak} 个薄弱知识点，重点关注：${pointNames}。`,
          error_tag: tag,
          is_baseline: true,
        });
        created += 1;
      }
      if (created === 0) {
        toast("当前暂无明显薄弱知识点记录，可先添加学习偏好或开始练习。");
      } else {
        toast(`已从现有学情同步生成 ${created} 条学科初始记忆。`, "success");
        await load();
      }
    } catch (error) {
      toast(error);
    } finally {
      setBootstrapping(false);
    }
  }

  function openEdit(item: LearnerMemory) {
    setEditing(item);
    setFormTier(item.tier);
    setFormSubjectId(item.subject_id || "");
    setFormTitle(item.title);
    setFormSummary(item.summary);
    setFormErrorTag(item.error_tag || "");
    setCreateOpen(true);
  }

  async function handleSave() {
    if (!formSummary.trim()) {
      toast("记忆内容不能为空");
      return;
    }
    setSaving(true);
    try {
      if (editing) {
        await api.updateMemory(editing.id, {
          title: formTitle.trim() || editing.title,
          summary: formSummary.trim(),
          error_tag: formErrorTag.trim() || null,
        });
        toast("记忆已更新", "success");
      } else {
        await api.createMemory({
          tier: formTier,
          event_kind: formTier === "event" ? "questioning" : null,
          subject_id: formTier === "core" ? null : formSubjectId || null,
          title: formTitle.trim() || "手动记录",
          summary: formSummary.trim(),
          error_tag: formErrorTag.trim() || null,
        });
        toast("已写入智慧库记忆", "success");
      }
      setCreateOpen(false);
      await load();
    } catch (error) {
      toast(error);
    } finally {
      setSaving(false);
    }
  }

  async function toggleStatus(item: LearnerMemory, next: MemoryStatus) {
    try {
      await api.updateMemory(item.id, { status: next });
      toast(next === "resolved" ? "已标记为已攻克" : "已恢复为生效中", "success");
      await load();
    } catch (error) {
      toast(error);
    }
  }

  async function confirmDelete() {
    if (!deleting) return;
    await api.deleteMemory(deleting.id);
    toast("已删除", "success");
    await load();
  }

  function toggleSelectMemory(id: string) {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  async function handleBatchMergeMemories() {
    if (selectedIds.size < 2 || batchDeleting) return;
    const targets = Array.from(selectedIds);
    setBatchDeleting(true);
    try {
      await api.mergeMemories({ source_ids: targets });
      toast(`已将 ${targets.length} 条记忆合并为 1 条`, "success");
      setSelectedIds(new Set());
      setSelecting(false);
      await load();
    } catch (error) {
      toast(error);
    } finally {
      setBatchDeleting(false);
    }
  }

  async function handleBatchDeleteMemories() {
    if (selectedIds.size === 0 || batchDeleting) return;
    const targets = Array.from(selectedIds);
    if (!window.confirm(`确定删除选中的 ${targets.length} 条记忆吗？`)) return;
    setBatchDeleting(true);
    try {
      const results = await Promise.allSettled(targets.map((id) => api.deleteMemory(id)));
      const okCount = results.filter((r) => r.status === "fulfilled").length;
      toast(`已删除 ${okCount} 条记忆`, "success");
      setSelectedIds(new Set());
      setSelecting(false);
      await load();
    } catch (error) {
      toast(error);
    } finally {
      setBatchDeleting(false);
    }
  }

  const totalCount = Object.values(byTier).reduce((sum, n) => sum + n, 0);

  return (
    <>
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3 border-b border-line/60 pb-3">
        <div role="tablist" aria-label="记忆层级" className="flex flex-wrap items-center gap-1">
          {TIER_TABS.map((tab) => {
            const active = tierFilter === tab.key;
            const count = tab.key === "" ? totalCount : (byTier[tab.key] ?? 0);
            return (
              <button
                key={tab.key || "all"}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => setTierFilter(tab.key)}
                className={`inline-flex h-8 items-center gap-1.5 rounded-control px-2.5 text-xs transition-colors duration-200 ${
                  active ? "bg-surface font-medium text-text" : "text-muted hover:bg-ground hover:text-text"
                }`}
              >
                <span>{tab.label}</span>
                <span className="num text-[11px] text-muted">{count}</span>
              </button>
            );
          })}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="按状态筛选"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="h-8 text-xs"
          >
            <option value="">全部状态</option>
            <option value="active">生效中</option>
            <option value="resolved">已攻克</option>
            <option value="superseded">已覆盖</option>
          </select>
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="搜索标题或错因…"
            className="h-8 w-44 text-xs sm:w-52"
          />
          {items.length > 0 && (
            <Button
              variant="secondary"
              className="!h-8 !min-h-8 !px-2.5 text-xs"
              onClick={() => {
                setSelecting((prev) => !prev);
                setSelectedIds(new Set());
              }}
            >
              {selecting ? "完成" : "多选"}
            </Button>
          )}
        </div>
      </div>

      {selecting && items.length > 0 && (
        <div className="mb-4 flex flex-wrap items-center justify-between gap-2 rounded-row border border-line/60 bg-surface/60 px-3 py-2 text-xs">
          <div className="flex items-center gap-3">
            <button type="button" onClick={() => setSelectedIds(new Set(items.map((i) => i.id)))} className="text-muted hover:text-text">全选当前（{items.length}）</button>
            <button type="button" onClick={() => setSelectedIds(new Set())} className="text-muted hover:text-text">清空</button>
          </div>
          <div className="flex items-center gap-2">
            <Button
              variant="secondary"
              className="!h-7 !min-h-7 !px-2.5 text-xs"
              busy={batchDeleting}
              disabled={selectedIds.size < 2}
              onClick={() => void handleBatchMergeMemories()}
            >
              合并所选（{selectedIds.size}）
            </Button>
            <Button
              variant="secondary"
              className="!h-7 !min-h-7 !px-2.5 text-xs text-negative"
              busy={batchDeleting}
              disabled={selectedIds.size === 0}
              onClick={() => void handleBatchDeleteMemories()}
            >
              删除所选（{selectedIds.size}）
            </Button>
          </div>
        </div>
      )}

      {loading ? (
        <Skeleton rows={3} />
      ) : (
        <div className="space-y-5">
          {(tierFilter === "" || tierFilter === "core") && (
            <section className="rounded-panel border border-line/60 bg-ground">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line/60 px-4 py-3">
                <h2 className="text-sm font-medium text-text">中枢核心印象（跨学科通用偏好）</h2>
                <Button variant="secondary" className="!h-8 !min-h-8 !px-3 text-xs" busy={bootstrapping} onClick={() => void handleSeedFromMastery()}>
                  从现有学情生成初始记忆
                </Button>
              </div>
              {coreItems.length === 0 ? (
                <div className="p-4">
                  <p className="text-xs text-muted">暂无跨学科核心偏好，点击常用模板即可一键启用：</p>
                  <div className="mt-2.5 flex flex-wrap gap-2">
                    {QUICK_PREFERENCES.map((preset) => (
                      <button
                        key={preset.title}
                        type="button"
                        onClick={() => void handleQuickPreference(preset)}
                        className="rounded-control border border-line/80 bg-surface px-3 py-1.5 text-xs text-text transition-colors duration-200 hover:border-accent"
                      >
                        + {preset.title}
                      </button>
                    ))}
                  </div>
                </div>
              ) : (
                <ul className="divide-y divide-line/60">
                  {coreItems.map((item) => (
                    <li key={item.id} className="flex flex-wrap items-start justify-between gap-3 px-4 py-3">
                      {selecting && (
                        <input
                          type="checkbox"
                          checked={selectedIds.has(item.id)}
                          onChange={() => toggleSelectMemory(item.id)}
                          aria-label={`选择 ${item.title || "核心偏好"}`}
                          className="mt-1 h-4 w-4 shrink-0 rounded border-control accent-accent"
                        />
                      )}
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="text-sm font-medium text-text">{item.title || "核心偏好"}</span>
                          {item.error_tag && <span className="rounded bg-surface px-1.5 py-0.5 text-xs text-accent">#{item.error_tag}</span>}
                        </div>
                        <div className="mt-1 text-xs leading-5 text-muted [&_.markdown]:text-inherit [&_.markdown]:leading-5 [&_.markdown_p]:my-0">
                          <MarkdownAnswer content={item.summary} />
                        </div>
                      </div>
                      <div className="flex shrink-0 gap-1">
                        <Button variant="ghost" className="!h-8 !min-h-8 !px-2.5 text-xs" onClick={() => openEdit(item)}>编辑</Button>
                        <Button variant="ghost" className="!h-8 !min-h-8 !px-2.5 text-xs" onClick={() => setDeleting(item)}>删除</Button>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          )}

          {scopedGroups.length === 0 && tierFilter !== "core" ? (
            <div className="rounded-panel border border-line/60 bg-ground px-5 py-6 text-sm">
              <p className="font-medium text-text">暂无学科与章节事件记忆</p>
              <p className="mt-1 text-xs leading-5 text-muted">
                你在测验复盘、提问卡点或点击「从现有学情生成初始记忆」后，各科记录会按学科归档于此。
              </p>
            </div>
          ) : (
            scopedGroups.map(([key, group]) => (
              <section key={key} className="rounded-panel border border-line/60 bg-ground">
                <div className="flex items-center justify-between border-b border-line/60 px-4 py-2.5">
                  <h2 className="text-sm font-medium text-text">{group.label}</h2>
                  <span className="num text-xs text-muted">{group.rows.length} 条记录</span>
                </div>
                <ul className="divide-y divide-line/60">
                  {group.rows.map((item) => (
                    <li key={item.id} className="flex flex-wrap items-start justify-between gap-3 px-4 py-3">
                      {selecting && (
                        <input
                          type="checkbox"
                          checked={selectedIds.has(item.id)}
                          onChange={() => toggleSelectMemory(item.id)}
                          aria-label={`选择记忆 ${item.title || item.id}`}
                          className="mt-1 h-4 w-4 shrink-0 accent-accent"
                        />
                      )}
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2 text-xs">
                          <span className="rounded bg-surface px-1.5 py-0.5 font-medium text-text">
                            {item.event_kind ? (EVENT_KIND_LABELS[item.event_kind] ?? item.event_kind) : item.tier === "subject" ? "学科画像" : "章节水位"}
                          </span>
                          {item.is_baseline && <span className="text-muted">· 初学基线</span>}
                          {item.error_tag && <span className="text-accent">#{item.error_tag}</span>}
                          {item.status === "resolved" && <span className="text-positive">· 已攻克</span>}
                        </div>
                        <p className="mt-1 text-sm font-medium text-text">{item.title || "学习记录"}</p>
                        <div className="mt-0.5 text-xs leading-5 text-muted [&_.markdown]:text-inherit [&_.markdown]:leading-5 [&_.markdown_p]:my-0">
                          <MarkdownAnswer content={item.summary} />
                        </div>
                        {item.self_note && (
                          <p className="mt-1.5 rounded-row bg-surface px-2.5 py-1.5 text-xs text-text">
                            自述：{item.self_note}
                          </p>
                        )}
                      </div>
                      <div className="flex shrink-0 gap-1">
                        <Button variant="ghost" className="!h-8 !min-h-8 !px-2.5 text-xs" onClick={() => openEdit(item)}>编辑</Button>
                        {item.status === "active" ? (
                          <Button variant="ghost" className="!h-8 !min-h-8 !px-2.5 text-xs" onClick={() => void toggleStatus(item, "resolved")}>标为已攻克</Button>
                        ) : (
                          <Button variant="ghost" className="!h-8 !min-h-8 !px-2.5 text-xs" onClick={() => void toggleStatus(item, "active")}>恢复</Button>
                        )}
                        <Button variant="ghost" className="!h-8 !min-h-8 !px-2.5 text-xs" onClick={() => setDeleting(item)}>删除</Button>
                      </div>
                    </li>
                  ))}
                </ul>
              </section>
            ))
          )}
        </div>
      )}

      {createOpen && (
        <Modal title={editing ? "编辑学习记忆" : "新增学习记忆"} onClose={() => setCreateOpen(false)}>
          <div className="space-y-4">
            {!editing && (
              <div className="grid gap-3 sm:grid-cols-2">
                <label className="block text-sm">
                  <span className="mb-1 block font-medium">记忆层级</span>
                  <select value={formTier} onChange={(e) => setFormTier(e.target.value as MemoryTier)} className="w-full text-sm">
                    <option value="core">中枢核心（跨学科习惯/偏好）</option>
                    <option value="subject">学科画像</option>
                    <option value="chapter">章节水位</option>
                    <option value="event">提问与反馈</option>
                  </select>
                </label>
                {formTier !== "core" && (
                  <label className="block text-sm">
                    <span className="mb-1 block font-medium">所属学科</span>
                    <select value={formSubjectId} onChange={(e) => setFormSubjectId(e.target.value)} className="w-full text-sm">
                      <option value="">不绑定特定学科</option>
                      {subjects.map((s) => (
                        <option key={s.id} value={s.id}>{s.name}</option>
                      ))}
                    </select>
                  </label>
                )}
              </div>
            )}
            <label className="block text-sm">
              <span className="mb-1 block font-medium">标题</span>
              <input type="text" value={formTitle} onChange={(e) => setFormTitle(e.target.value)} placeholder="例如：偏好先看直觉类比再看公式推导" className="w-full text-sm" />
            </label>
            <label className="block text-sm">
              <span className="mb-1 block font-medium">记忆内容摘要</span>
              <textarea rows={4} value={formSummary} onChange={(e) => setFormSummary(e.target.value)} placeholder="写清你的学习习惯、易错模式或需要 AI 注意的事项…" className="w-full text-sm" />
            </label>
            <label className="block text-sm">
              <span className="mb-1 block font-medium">错因/标签（可选）</span>
              <input type="text" value={formErrorTag} onChange={(e) => setFormErrorTag(e.target.value)} placeholder="如：边界条件、指针理解" className="w-full text-sm" />
            </label>
            <div className="flex justify-end gap-2 pt-2">
              <Button variant="secondary" onClick={() => setCreateOpen(false)}>取消</Button>
              <Button busy={saving} onClick={() => void handleSave()}>保存</Button>
            </div>
          </div>
        </Modal>
      )}

      {deleting && (
        <ConfirmActionDialog
          title="删除学习记忆"
          description={`确定删除「${deleting.title || "这条记录"}」吗？删除后无法恢复。`}
          confirmLabel="删除"
          onConfirm={confirmDelete}
          onClose={() => setDeleting(null)}
        />
      )}
    </>
  );
}
