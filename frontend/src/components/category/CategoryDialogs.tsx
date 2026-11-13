import { useState, type FormEvent } from "react";
import { createCategory, moveCategory, updateCategory, assignSubjectCategory, type CategoryNode, type CategorizedSubject } from "../../api/categories";
import { Button } from "../Button";
import { Modal } from "../Modal";
import { useToast } from "../Toast";
import { findCategory, flattenCategories, movableTargets } from "../../utils/categories";

function failure(cause: unknown): string {
  return cause instanceof Error ? cause.message : "操作失败，请重试。";
}

function siblingsOf(categories: CategoryNode[], node: CategoryNode): CategoryNode[] {
  if (!node.parent_id) return categories;
  return findCategory(categories, node.parent_id)?.children ?? [];
}

/** 新建 / 重命名分类：轻量弹窗，前端先校验非空与同级重名，服务端 409 再兜底。 */
export function CategoryEditDialog({
  mode, node, parent, categories, onClose, onSaved,
}: {
  mode: "create" | "rename";
  node?: CategoryNode | null;
  parent?: CategoryNode | null;
  categories: CategoryNode[];
  onClose: () => void;
  onSaved: () => void | Promise<void>;
}) {
  const toast = useToast();
  const [name, setName] = useState(node?.name ?? "");
  const [note, setNote] = useState(node?.note ?? "");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const siblings = mode === "rename" && node ? siblingsOf(categories, node) : (parent?.children ?? categories);

  async function submit(event: FormEvent) {
    event.preventDefault();
    const trimmed = name.trim();
    if (!trimmed) return setError("分类名不能为空。");
    if (trimmed.length > 200) return setError("分类名最多 200 个字符。");
    const folded = trimmed.toLocaleLowerCase();
    if (siblings.some((item) => item.id !== node?.id && item.name.trim().toLocaleLowerCase() === folded)) {
      return setError("同级已有同名分类，换一个名称试试。");
    }
    setBusy(true);
    setError("");
    try {
      if (mode === "create") {
        await createCategory({ parent_id: parent?.id ?? null, name: trimmed, note: note.trim() || null });
      } else if (node) {
        await updateCategory(node.id, { name: trimmed, note: note.trim() || null });
      }
      toast(mode === "create" ? "分类已创建" : "分类已重命名", "success");
      await onSaved();
      onClose();
    } catch (cause) {
      setError(failure(cause));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal
      compact
      title={mode === "create" ? (parent ? `在「${parent.name}」下新建分类` : "新建根分类") : `重命名「${node?.name ?? ""}」`}
      onClose={() => !busy && onClose()}
    >
      <form className="space-y-4" onSubmit={submit}>
        <label className="block text-sm">
          <span>分类名称<span className="text-negative" aria-hidden="true"> *</span></span>
          <input
            autoFocus
            className="mt-2 w-full"
            value={name}
            maxLength={200}
            disabled={busy}
            aria-invalid={Boolean(error)}
            aria-label="分类名称"
            placeholder="例如：高等数学"
            onChange={(event) => { setName(event.target.value); if (error) setError(""); }}
          />
        </label>
        <label className="block text-sm">
          <span>备注（可选）</span>
          <textarea
            className="mt-2 w-full"
            rows={2}
            value={note}
            maxLength={10000}
            disabled={busy}
            aria-label="分类备注"
            placeholder="给这个分类留一句说明"
            onChange={(event) => setNote(event.target.value)}
          />
        </label>
        {error && <p role="alert" className="text-sm text-negative">{error}</p>}
        <div className="flex justify-end gap-2">
          <Button variant="ghost" disabled={busy} onClick={onClose}>取消</Button>
          <Button type="submit" busy={busy}>{mode === "create" ? "创建" : "保存"}</Button>
        </div>
      </form>
    </Modal>
  );
}

/** 移动分类：目标只列出自身 / 子孙之外的节点，根级单独一项。 */
export function CategoryMoveDialog({
  node, categories, onClose, onSaved,
}: {
  node: CategoryNode;
  categories: CategoryNode[];
  onClose: () => void;
  onSaved: (targetParentId: string | null) => void | Promise<void>;
}) {
  const toast = useToast();
  const [target, setTarget] = useState(node.parent_id ?? "");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const options = movableTargets(categories, node.id);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy || target === (node.parent_id ?? "")) return;
    if (!confirming) { setConfirming(true); return; }
    setBusy(true);
    setError("");
    try {
      await moveCategory(node.id, target || null);
      toast("分类已移动", "success");
      await onSaved(target || null);
      onClose();
    } catch (cause) {
      setError(failure(cause));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal compact title={confirming ? "确认移动分类" : `移动「${node.name}」`} onClose={() => !busy && onClose()}>
      <form className="space-y-4" onSubmit={submit}>
        {confirming ? <p className="break-words text-sm leading-6">将「{node.name}」移动到「{findCategory(categories, target)?.name ?? "根级"}」下，分类中的全部内容也会随之移动。</p> : <label className="block text-sm">
          <span>目标父分类</span>
          <select className="mt-2 w-full" value={target} disabled={busy} aria-label="目标父分类" onChange={(event) => setTarget(event.target.value)}>
            <option value="">根级（无父分类）</option>
            {options.map(({ node: option, depth }) => (
              <option key={option.id} value={option.id}>{"　".repeat(depth)}{option.name}</option>
            ))}
          </select>
        </label>}
        <p className="text-[13px] text-muted">自身和它的子分类不会出现在目标里，避免形成环。</p>
        {error && <p role="alert" className="text-sm text-negative">{error}</p>}
        <div className="flex justify-end gap-2">
          <Button variant="ghost" disabled={busy} onClick={() => confirming ? setConfirming(false) : onClose()}>{confirming ? "返回修改" : "取消"}</Button>
          <Button type="submit" busy={busy} disabled={target === (node.parent_id ?? "")}>{confirming ? "确认移动" : "下一步"}</Button>
        </div>
      </form>
    </Modal>
  );
}

/** 未分类学科归入某个分类。 */
export function SubjectAssignDialog({
  subject, categories, onClose, onSaved,
}: {
  subject: CategorizedSubject;
  categories: CategoryNode[];
  onClose: () => void;
  onSaved: () => void | Promise<void>;
}) {
  const toast = useToast();
  const options = flattenCategories(categories);
  const [target, setTarget] = useState(options[0]?.node.id ?? "");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [confirming, setConfirming] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!target) return setError("请选择目标分类。");
    if (busy) return;
    if (!confirming) { setConfirming(true); return; }
    setBusy(true);
    setError("");
    try {
      await assignSubjectCategory(subject.id, target);
      toast(`「${subject.name}」已归入分类`, "success");
      await onSaved();
      onClose();
    } catch (cause) {
      setError(failure(cause));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal compact title={confirming ? "确认学科归类" : `把「${subject.name}」移动到分类`} onClose={() => !busy && onClose()}>
      {options.length === 0 ? (
        <div className="space-y-4 text-sm">
          <p className="text-muted">还没有可用的分类，先在分类树里新建一个。</p>
          <div className="flex justify-end"><Button onClick={onClose}>知道了</Button></div>
        </div>
      ) : (
        <form className="space-y-4" onSubmit={submit}>
          {confirming ? <p className="break-words text-sm leading-6">确定将学科「{subject.name}」归入「{findCategory(categories, target)?.name}」？该学科的资料将随学科一起归类。</p> : <label className="block text-sm">
            <span>目标分类</span>
            <select className="mt-2 w-full" value={target} disabled={busy} aria-label="目标分类" onChange={(event) => setTarget(event.target.value)}>
              {options.map(({ node, depth }) => (
                <option key={node.id} value={node.id}>{"　".repeat(depth)}{node.name}</option>
              ))}
            </select>
          </label>}
          {error && <p role="alert" className="text-sm text-negative">{error}</p>}
          <div className="flex justify-end gap-2">
            <Button variant="ghost" disabled={busy} onClick={() => confirming ? setConfirming(false) : onClose()}>{confirming ? "返回修改" : "取消"}</Button>
            <Button type="submit" busy={busy}>{confirming ? "确认归类" : "下一步"}</Button>
          </div>
        </form>
      )}
    </Modal>
  );
}
