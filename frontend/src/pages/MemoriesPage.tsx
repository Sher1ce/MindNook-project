import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client";
import type { LearnerMemory, MemoryStatus, MemoryTier, Subject } from "../api/types";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { EmptyState } from "../components/EmptyState";
import { Modal } from "../components/Modal";
import { PageHeader } from "../components/PageHeader";
import { Skeleton } from "../components/Skeleton";
import { useToast } from "../components/Toast";

const TIER_LABELS: Record<MemoryTier, string> = {
  core: "L1 中枢核心",
  subject: "L2 学科画像",
  chapter: "L3 章节水位",
  event: "L4 学习事件",
};

const EVENT_KIND_LABELS: Record<string, string> = {
  questioning: "提问盲区",
  training: "定时训练",
  practice: "边学边练",
  self_eval: "自我评述",
};

const STATUS_LABELS: Record<MemoryStatus, string> = {
  active: "生效中",
  resolved: "已攻克",
  superseded: "已覆盖",
};

export function MemoriesPage() {
  const toast = useToast();
  const [items, setItems] = useState<LearnerMemory[]>([]);
  const [byTier, setByTier] = useState<Record<string, number>>({});
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [loading, setLoading] = useState(true);
  const [consolidating, setConsolidating] = useState(false);

  const [tierFilter, setTierFilter] = useState<string>("");
  const [subjectFilter, setSubjectFilter] = useState<string>("");
  const [statusFilter, setStatusFilter] = useState<string>("active");
  const [query, setQuery] = useState<string>("");

  const [createOpen, setCreateOpen] = useState(false);
  const [editing, setEditing] = useState<LearnerMemory | null>(null);
  const [formTier, setFormTier] = useState<MemoryTier>("core");
  const [formSubjectId, setFormSubjectId] = useState<string>("");
  const [formTitle, setFormTitle] = useState<string>("");
  const [formSummary, setFormSummary] = useState<string>("");
  const [formErrorTag, setFormErrorTag] = useState<string>("");
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [res, subjectList] = await Promise.all([
        api.memories({
          tier: tierFilter || undefined,
          subject_id: subjectFilter || undefined,
          status: statusFilter || undefined,
          q: query.trim() || undefined,
          limit: 100,
        }),
        api.listSubjects().catch(() => [] as Subject[]),
      ]);
      setItems(res.items);
      setByTier(res.by_tier);
      setSubjects(subjectList);
    } catch (error) {
      toast(error);
    } finally {
      setLoading(false);
    }
  }, [tierFilter, subjectFilter, statusFilter, query, toast]);

  useEffect(() => {
    void load();
  }, [load]);

  async function handleConsolidate() {
    setConsolidating(true);
    try {
      const result = await api.consolidateMemories(subjectFilter || null);
      const promoted = result.promoted_subject.length + result.promoted_core.length;
      toast(
        `巩固整理完成：上浮 ${promoted} 条长期规律，归档/解决 ${result.resolved_count} 条记录。`,
        "success",
      );
      await load();
    } catch (error) {
      toast(error);
    } finally {
      setConsolidating(false);
    }
  }

  function openCreate() {
    setEditing(null);
    setFormTier("core");
    setFormSubjectId(subjectFilter || "");
    setFormTitle("");
    setFormSummary("");
    setFormErrorTag("");
    setCreateOpen(true);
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
      toast("记忆摘要不能为空");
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
        toast("记忆条目已更新", "success");
      } else {
        await api.createMemory({
          tier: formTier,
          event_kind: formTier === "event" ? "questioning" : null,
          subject_id: formTier === "core" ? null : formSubjectId || null,
          title: formTitle.trim() || "手动记录",
          summary: formSummary.trim(),
          error_tag: formErrorTag.trim() || null,
        });
        toast("已写入分层记忆库", "success");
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

  async function handleDelete(item: LearnerMemory) {
    try {
      await api.deleteMemory(item.id);
      toast("已移除该记忆条目", "success");
      await load();
    } catch (error) {
      toast(error);
    }
  }

  const subjectMap = new Map(subjects.map((s) => [s.id, s.name]));

  return (
    <>
      <PageHeader
        title="我的学习记忆"
        description="由大到小的四层会话记忆库：中枢核心 → 学科画像 → 章节水位 → 提问与训练反馈。你可以随时查看、修订或清理。"
        actions={
          <div className="flex flex-wrap gap-2">
            <Button variant="secondary" busy={consolidating} onClick={() => void handleConsolidate()}>
              整理并巩固记忆
            </Button>
            <Button onClick={openCreate}>+ 手动添加记忆</Button>
          </div>
        }
      />

      <div className="mb-6 grid grid-cols-2 gap-3 sm:grid-cols-4">
        {(["core", "subject", "chapter", "event"] as MemoryTier[]).map((tier) => (
          <button
            key={tier}
            type="button"
            onClick={() => setTierFilter((prev) => (prev === tier ? "" : tier))}
            className={`rounded-panel border p-3.5 text-left transition-colors ${
              tierFilter === tier ? "border-accent bg-surface" : "border-line bg-ground hover:border-control"
            }`}
          >
            <div className="text-xs text-muted">{TIER_LABELS[tier]}</div>
            <div className="num mt-1 text-2xl font-semibold text-text">{byTier[tier] ?? 0}</div>
          </button>
        ))}
      </div>

      <Card className="mb-6">
        <div className="flex flex-wrap items-center gap-3">
          <select
            aria-label="按学科筛选"
            value={subjectFilter}
            onChange={(e) => setSubjectFilter(e.target.value)}
            className="rounded-control border border-control bg-ground px-3 py-1.5 text-sm text-text"
          >
            <option value="">全部学科</option>
            {subjects.map((s) => (
              <option key={s.id} value={s.id}>{s.name}</option>
            ))}
          </select>
          <select
            aria-label="按状态筛选"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="rounded-control border border-control bg-ground px-3 py-1.5 text-sm text-text"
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
            placeholder="搜索记忆标题、摘要或错因标签…"
            className="min-w-[220px] flex-1 rounded-control border border-control bg-ground px-3 py-1.5 text-sm text-text focus:border-accent focus:outline-none"
          />
        </div>
      </Card>

      {loading ? (
        <Skeleton />
      ) : items.length === 0 ? (
        <EmptyState
          title="暂无匹配的学习记忆"
          description="在学习对话、边学边练或自我评述中沉淀的内容会自动归档到这里，你也可以手动添加偏好或目标。"
          action={<Button onClick={openCreate}>添加第一条核心记忆</Button>}
        />
      ) : (
        <div className="space-y-3">
          {items.map((item) => (
            <Card key={item.id} className="transition-colors hover:border-control">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2 text-xs">
                    <span className="rounded-control bg-surface px-2 py-0.5 font-medium text-text">
                      {TIER_LABELS[item.tier]}
                    </span>
                    {item.event_kind && (
                      <span className="rounded-control border border-line px-2 py-0.5 text-muted">
                        {EVENT_KIND_LABELS[item.event_kind] ?? item.event_kind}
                      </span>
                    )}
                    {item.subject_id && (
                      <span className="rounded-control border border-line px-2 py-0.5 text-muted">
                        {subjectMap.get(item.subject_id) ?? "指定学科"}
                      </span>
                    )}
                    {item.is_baseline && (
                      <span className="rounded-control border border-line bg-ground px-2 py-0.5 text-muted">
                        初学基线
                      </span>
                    )}
                    {item.error_tag && (
                      <span className="rounded-control bg-accent/15 px-2 py-0.5 text-accent">
                        #{item.error_tag}
                      </span>
                    )}
                    <span className="text-muted">{STATUS_LABELS[item.status] ?? item.status}</span>
                    {item.occurrence_count > 1 && (
                      <span className="text-muted">· 出现 {item.occurrence_count} 次</span>
                    )}
                  </div>
                  <h3 className="mt-2 font-semibold text-text">{item.title || "未命名记忆"}</h3>
                  <p className="mt-1 whitespace-pre-wrap text-sm leading-6 text-muted">{item.summary}</p>
                  {item.self_note && (
                    <p className="mt-2 rounded-row bg-surface px-3 py-2 text-xs text-text">
                      自我评述：{item.self_note}
                    </p>
                  )}
                </div>
                <div className="flex shrink-0 flex-wrap gap-2">
                  <Button variant="secondary" onClick={() => openEdit(item)}>编辑</Button>
                  {item.status === "active" ? (
                    <Button variant="secondary" onClick={() => void toggleStatus(item, "resolved")}>
                      标记已攻克
                    </Button>
                  ) : (
                    <Button variant="secondary" onClick={() => void toggleStatus(item, "active")}>
                      恢复生效
                    </Button>
                  )}
                  <Button variant="secondary" onClick={() => void handleDelete(item)}>删除</Button>
                </div>
              </div>
            </Card>
          ))}
        </div>
      )}

      {createOpen && (
        <Modal
          title={editing ? "编辑学习记忆" : "新增学习记忆"}
          onClose={() => setCreateOpen(false)}
        >
          <div className="space-y-4">
            {!editing && (
              <div className="grid gap-3 sm:grid-cols-2">
                <label className="block text-sm">
                  <span className="mb-1 block font-medium">记忆层级</span>
                  <select
                    value={formTier}
                    onChange={(e) => setFormTier(e.target.value as MemoryTier)}
                    className="w-full rounded-control border border-control bg-ground px-3 py-2 text-sm"
                  >
                    <option value="core">L1 中枢核心（跨学科习惯/偏好）</option>
                    <option value="subject">L2 学科记忆</option>
                    <option value="chapter">L3 章节水位</option>
                    <option value="event">L4 学习事件</option>
                  </select>
                </label>
                {formTier !== "core" && (
                  <label className="block text-sm">
                    <span className="mb-1 block font-medium">所属学科</span>
                    <select
                      value={formSubjectId}
                      onChange={(e) => setFormSubjectId(e.target.value)}
                      className="w-full rounded-control border border-control bg-ground px-3 py-2 text-sm"
                    >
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
              <input
                type="text"
                value={formTitle}
                onChange={(e) => setFormTitle(e.target.value)}
                placeholder="例如：偏好先看直觉类比再看公式推导"
                className="w-full rounded-control border border-control bg-ground px-3 py-2 text-sm"
              />
            </label>
            <label className="block text-sm">
              <span className="mb-1 block font-medium">记忆内容摘要</span>
              <textarea
                rows={4}
                value={formSummary}
                onChange={(e) => setFormSummary(e.target.value)}
                placeholder="写清你的学习习惯、易错模式或需要 AI 注意的事项…"
                className="w-full rounded-control border border-control bg-ground px-3 py-2 text-sm"
              />
            </label>
            <label className="block text-sm">
              <span className="mb-1 block font-medium">错因/标签（可选）</span>
              <input
                type="text"
                value={formErrorTag}
                onChange={(e) => setFormErrorTag(e.target.value)}
                placeholder="如：边界条件、指针理解"
                className="w-full rounded-control border border-control bg-ground px-3 py-2 text-sm"
              />
            </label>
            <div className="flex justify-end gap-2 pt-2">
              <Button variant="secondary" onClick={() => setCreateOpen(false)}>取消</Button>
              <Button busy={saving} onClick={() => void handleSave()}>保存</Button>
            </div>
          </div>
        </Modal>
      )}
    </>
  );
}
