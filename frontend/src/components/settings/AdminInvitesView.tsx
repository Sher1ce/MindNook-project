import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { CalendarClock, Check, Copy, Eye, EyeOff, Plus, RefreshCw } from "lucide-react";
import { api } from "../../api/client";
import type { AuthInvite } from "../../api/types";
import { Badge } from "../Badge";
import { Button } from "../Button";
import { ConfirmActionDialog } from "../ConfirmActionDialog";
import { EmptyState } from "../EmptyState";
import { Skeleton } from "../Skeleton";
import { useToast } from "../Toast";
import { AdminDrawer } from "./AdminDrawer";
import {
  defaultExpiryValue,
  expiryFromExisting,
  formatInviteExpiry,
  InviteExpiryPicker,
  resolveExpiryIso,
  type InviteExpiryValue,
} from "./InviteExpiryPicker";
import { errorMessage, isForbiddenError, maskInviteCode, useLatestRequest } from "./useAdminGuard";

interface AdminInvitesViewProps {
  onForbidden: () => void;
}

export function AdminInvitesView({ onForbidden }: AdminInvitesViewProps) {
  const toast = useToast();
  const [invites, setInvites] = useState<AuthInvite[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [revealedCodes, setRevealedCodes] = useState<Set<string>>(() => new Set());
  const [copiedCode, setCopiedCode] = useState<string | null>(null);
  const [pendingCodes, setPendingCodes] = useState<Set<string>>(() => new Set());
  const [rowErrors, setRowErrors] = useState<Record<string, string>>({});
  const [confirmRevoke, setConfirmRevoke] = useState<AuthInvite | null>(null);
  const locksRef = useRef(new Set<string>());

  const [drawerOpen, setDrawerOpen] = useState(false);
  const [inviteLabel, setInviteLabel] = useState("");
  const [inviteMaxUses, setInviteMaxUses] = useState("10");
  const [inviteCode, setInviteCode] = useState("");
  const [inviteExpiry, setInviteExpiry] = useState<InviteExpiryValue>(() => defaultExpiryValue());
  const [creating, setCreating] = useState(false);
  const [createError, setCreateError] = useState("");

  const [editingInvite, setEditingInvite] = useState<AuthInvite | null>(null);
  const [editExpiry, setEditExpiry] = useState<InviteExpiryValue>(() => defaultExpiryValue());
  const [editMaxUses, setEditMaxUses] = useState("10");
  const [editActive, setEditActive] = useState(true);
  const [savingEdit, setSavingEdit] = useState(false);
  const [editError, setEditError] = useState("");

  const { nextSeq, isCurrent } = useLatestRequest();
  const onForbiddenRef = useRef(onForbidden);
  onForbiddenRef.current = onForbidden;

  const handleForbidden = useCallback(() => {
    setInvites(null);
    setDrawerOpen(false);
    onForbiddenRef.current();
  }, []);

  const load = useCallback(async () => {
    const seq = nextSeq();
    setLoading(true);
    setError("");
    try {
      const list = await api.authListInvites();
      if (!isCurrent(seq)) return;
      setInvites(list);
    } catch (cause) {
      if (!isCurrent(seq)) return;
      if (isForbiddenError(cause)) {
        handleForbidden();
        return;
      }
      setError(errorMessage(cause, "邀请码列表加载失败，请重试。"));
    } finally {
      if (isCurrent(seq)) setLoading(false);
    }
  }, [handleForbidden, isCurrent, nextSeq]);

  useEffect(() => {
    void load();
  }, [load]);

  function openCreateDrawer() {
    setCreateError("");
    setInviteExpiry(defaultExpiryValue());
    setDrawerOpen(true);
  }

  function openEditDrawer(invite: AuthInvite) {
    setEditError("");
    setEditExpiry(expiryFromExisting(invite.expires_at));
    setEditMaxUses(String(invite.max_uses));
    setEditActive(invite.is_active);
    setEditingInvite(invite);
  }

  async function handleUpdateInvite(event: FormEvent) {
    event.preventDefault();
    if (!editingInvite || savingEdit) return;
    setEditError("");
    const maxUses = Number.parseInt(editMaxUses, 10);
    if (!Number.isFinite(maxUses) || maxUses < editingInvite.used_count || maxUses < 1) {
      setEditError(`可用次数须为不小于已使用次数（${editingInvite.used_count}）的整数`);
      return;
    }
    const expiry = resolveExpiryIso(editExpiry);
    if (expiry.error) {
      setEditError(expiry.error);
      return;
    }
    setSavingEdit(true);
    try {
      const updated = await api.authUpdateInvite(editingInvite.code, {
        expires_at: expiry.iso,
        max_uses: maxUses,
        is_active: editActive,
      });
      setInvites((prev) => (prev ? prev.map((item) => (item.code === updated.code ? updated : item)) : prev));
      setEditingInvite(null);
      toast("邀请码设置已更新", "success");
    } catch (cause) {
      if (isForbiddenError(cause)) {
        handleForbidden();
        return;
      }
      const message = errorMessage(cause, "更新邀请码失败，请重试。");
      setEditError(message);
      toast(message, "error");
    } finally {
      setSavingEdit(false);
    }
  }

  async function handleCreateInvite(event: FormEvent) {
    event.preventDefault();
    if (creating) return;
    setCreateError("");
    const maxUses = Number.parseInt(inviteMaxUses, 10);
    if (!Number.isFinite(maxUses) || maxUses < 1) {
      setCreateError("可用次数须为正整数");
      return;
    }
    const expiry = resolveExpiryIso(inviteExpiry);
    if (expiry.error) {
      setCreateError(expiry.error);
      return;
    }
    const expiresAt = expiry.iso;
    const seq = nextSeq();
    setCreating(true);
    try {
      const created = await api.authCreateInvite({
        code: inviteCode.trim() || null,
        label: inviteLabel.trim(),
        max_uses: maxUses,
        expires_at: expiresAt,
      });
      if (!isCurrent(seq)) return;
      setInvites((prev) => (prev ? [created, ...prev] : [created]));
      setInviteLabel("");
      setInviteCode("");
      setInviteMaxUses("10");
      setInviteExpiry(defaultExpiryValue());
      setDrawerOpen(false);
      toast(`已创建邀请码：${created.code}`, "success");
    } catch (cause) {
      if (!isCurrent(seq)) return;
      if (isForbiddenError(cause)) {
        handleForbidden();
        return;
      }
      const message = errorMessage(cause, "创建邀请码失败，请重试。");
      setCreateError(message);
      toast(message, "error");
    } finally {
      setCreating(false);
    }
  }

  async function handleRevoke(code: string) {
    if (locksRef.current.has(code)) return;
    locksRef.current.add(code);
    setPendingCodes((prev) => new Set(prev).add(code));
    setRowErrors((prev) => {
      if (!(code in prev)) return prev;
      const next = { ...prev };
      delete next[code];
      return next;
    });
    try {
      await api.authRevokeInvite(code);
      setInvites((prev) =>
        prev ? prev.map((item) => (item.code === code ? { ...item, is_active: false } : item)) : prev,
      );
      toast("邀请码已停用，将不再接受新成员使用。", "success");
    } catch (cause) {
      if (isForbiddenError(cause)) {
        handleForbidden();
        return;
      }
      const message = errorMessage(cause, "停用邀请码失败，请重试。");
      setRowErrors((prev) => ({ ...prev, [code]: message }));
      toast(message, "error");
    } finally {
      locksRef.current.delete(code);
      setPendingCodes((prev) => {
        const next = new Set(prev);
        next.delete(code);
        return next;
      });
    }
  }

  function toggleReveal(code: string) {
    setRevealedCodes((prev) => {
      const next = new Set(prev);
      if (next.has(code)) next.delete(code);
      else next.add(code);
      return next;
    });
  }

  async function copyCode(code: string) {
    try {
      await navigator.clipboard.writeText(code);
      setCopiedCode(code);
      setTimeout(() => setCopiedCode((cur) => (cur === code ? null : cur)), 1800);
      toast("邀请码已复制", "success");
    } catch {
      toast(`请手动查看并复制邀请码`);
    }
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line pb-4">
        <div className="min-w-0">
          <h2 className="text-base font-semibold text-text">邀请码</h2>
          <p className="mt-1 text-xs text-muted">邀请码默认掩码展示，可按需查看、复制或停用。</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button variant="secondary" busy={loading} className="min-h-11 sm:min-h-9" onClick={() => void load()}>
            <RefreshCw size={14} aria-hidden="true" />
            刷新
          </Button>
          <Button className="min-h-11 sm:min-h-9" onClick={openCreateDrawer}>
            <Plus size={14} aria-hidden="true" />
            创建邀请码
          </Button>
        </div>
      </div>

      {invites && error && (
        <div role="alert" className="flex flex-wrap items-center justify-between gap-2 rounded-row border border-negative/40 bg-surface px-3.5 py-2.5 text-sm text-negative">
          <span>刷新失败，当前保留上次读取结果：{error}</span>
          <Button variant="secondary" className="min-h-11 sm:min-h-8" onClick={() => void load()}>
            重试
          </Button>
        </div>
      )}

      {loading && !invites ? (
        <Skeleton variant="rows" rows={3} />
      ) : !invites ? (
        <EmptyState
          title="邀请码加载失败"
          description={error || "请检查服务状态后重试。"}
          action={<Button onClick={() => void load()}>重试</Button>}
        />
      ) : invites.length === 0 ? (
        <EmptyState
          title="暂无邀请码"
          description="创建一个邀请码，成员即可凭码注册加入。"
          action={<Button onClick={openCreateDrawer}>创建邀请码</Button>}
        />
      ) : (
        <ul className="divide-y divide-line rounded-row border border-line">
          {invites.map((invite) => {
            const expired = Boolean(invite.expires_at && Date.parse(invite.expires_at) <= Date.now());
            const exhausted = invite.used_count >= invite.max_uses;
            const revealed = revealedCodes.has(invite.code);
            const rowBusy = pendingCodes.has(invite.code);
            const statusTone = !invite.is_active ? "neutral" : expired ? "warning" : exhausted ? "neutral" : "positive";
            const statusText = !invite.is_active ? "已停用" : expired ? "已过期" : exhausted ? "已用完" : "有效";

            return (
              <li key={invite.code} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 text-xs">
                <div className="min-w-0 flex-1 basis-56 space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <code className="rounded bg-surface px-2 py-0.5 font-mono text-xs font-semibold text-text">
                      {revealed ? invite.code : maskInviteCode(invite.code)}
                    </code>
                    <Badge tone={statusTone}>{statusText}</Badge>
                    {invite.label && <span className="break-words text-text">{invite.label}</span>}
                  </div>
                  <p className="num text-xs text-muted">
                    已用 {invite.used_count} / {invite.max_uses}
                    {invite.expires_at ? ` · 有效期至 ${formatInviteExpiry(invite.expires_at)}` : " · 长期有效"}
                  </p>
                </div>

                <div className="flex flex-wrap items-center gap-1.5">
                  <Button
                    variant="secondary"
                    aria-pressed={revealed}
                    aria-label={revealed ? `隐藏邀请码 ${invite.label || ""}`.trim() : `查看邀请码 ${invite.label || ""}`.trim()}
                    className="min-h-11 px-2.5 text-xs sm:min-h-8"
                    onClick={() => toggleReveal(invite.code)}
                  >
                    {revealed ? <EyeOff size={13} aria-hidden="true" /> : <Eye size={13} aria-hidden="true" />}
                    {revealed ? "隐藏" : "查看"}
                  </Button>
                  <Button
                    variant="secondary"
                    aria-label={`复制邀请码 ${invite.label || ""}`.trim()}
                    className="min-h-11 px-2.5 text-xs sm:min-h-8"
                    onClick={() => void copyCode(invite.code)}
                  >
                    {copiedCode === invite.code ? <Check size={13} aria-hidden="true" /> : <Copy size={13} aria-hidden="true" />}
                    {copiedCode === invite.code ? "已复制" : "复制"}
                  </Button>
                  <Button
                    variant="secondary"
                    aria-label={`调整邀请码有效期 ${invite.label || ""}`.trim()}
                    className="min-h-11 px-2.5 text-xs sm:min-h-8"
                    onClick={() => openEditDrawer(invite)}
                  >
                    <CalendarClock size={13} aria-hidden="true" />
                    改有效期
                  </Button>
                  {invite.is_active && (
                    <Button
                      variant="secondary"
                      busy={rowBusy}
                      className="min-h-11 px-2.5 text-xs sm:min-h-8"
                      onClick={() => setConfirmRevoke(invite)}
                    >
                      停用
                    </Button>
                  )}
                </div>
                {rowErrors[invite.code] && (
                  <p role="alert" className="basis-full text-xs text-negative">
                    {rowErrors[invite.code]}
                  </p>
                )}
              </li>
            );
          })}
        </ul>
      )}

      {drawerOpen && (
        <AdminDrawer
          title="创建邀请码"
          subtitle="可设置有效时长或结束时间，生成后随时可调整或停用。"
          busy={creating}
          onClose={() => !creating && setDrawerOpen(false)}
        >
          <form onSubmit={(event) => void handleCreateInvite(event)} className="space-y-4 text-sm">
            {createError && (
              <p role="alert" className="rounded-row border border-negative/40 bg-surface px-3 py-2 text-xs text-negative">
                {createError}
              </p>
            )}
            <label className="block">
              <span className="mb-1 block text-xs font-medium text-text">备注（可选，如：数学一班）</span>
              <input
                type="text"
                maxLength={100}
                disabled={creating}
                value={inviteLabel}
                onChange={(event) => setInviteLabel(event.target.value)}
                placeholder="内测备注"
                className="w-full"
              />
            </label>
            <label className="block">
              <span className="mb-1 block text-xs font-medium text-text">可用次数</span>
              <input
                type="number"
                min={1}
                disabled={creating}
                value={inviteMaxUses}
                onChange={(event) => setInviteMaxUses(event.target.value)}
                className="w-full"
              />
            </label>

            <InviteExpiryPicker value={inviteExpiry} disabled={creating} onChange={setInviteExpiry} />

            <details className="rounded-row border border-line bg-surface px-3.5 py-2.5">
              <summary className="cursor-pointer text-xs font-medium text-text">高级选项（自定义邀请码）</summary>
              <div className="mt-3 space-y-3">
                <label className="block">
                  <span className="mb-1 block text-xs font-medium text-text">自定义邀请码（留空随机生成）</span>
                  <input
                    type="text"
                    maxLength={64}
                    disabled={creating}
                    value={inviteCode}
                    onChange={(event) => setInviteCode(event.target.value)}
                    placeholder="如 MINDNOOK-01"
                    className="w-full"
                  />
                </label>
              </div>
            </details>

            <div className="flex flex-wrap justify-end gap-2 pt-2">
              <Button variant="secondary" disabled={creating} className="min-h-11 sm:min-h-9" onClick={() => setDrawerOpen(false)}>
                取消
              </Button>
              <Button type="submit" busy={creating} className="min-h-11 sm:min-h-9">
                确认生成
              </Button>
            </div>
          </form>
        </AdminDrawer>
      )}
      {editingInvite && (
        <AdminDrawer
          title="调整邀请码有效期"
          subtitle={`邀请码 ${maskInviteCode(editingInvite.code)}${editingInvite.label ? `（${editingInvite.label}）` : ""}`}
          busy={savingEdit}
          onClose={() => !savingEdit && setEditingInvite(null)}
        >
          <form onSubmit={(event) => void handleUpdateInvite(event)} className="space-y-4 text-sm">
            {editError && (
              <p role="alert" className="rounded-row border border-negative/40 bg-surface px-3 py-2 text-xs text-negative">
                {editError}
              </p>
            )}
            <InviteExpiryPicker value={editExpiry} disabled={savingEdit} onChange={setEditExpiry} />
            <label className="block">
              <span className="mb-1 block text-xs font-medium text-text">
                可用次数（已使用 {editingInvite.used_count} 次）
              </span>
              <input
                type="number"
                min={Math.max(1, editingInvite.used_count)}
                disabled={savingEdit}
                value={editMaxUses}
                onChange={(e) => setEditMaxUses(e.target.value)}
                className="w-full"
              />
            </label>
            <label className="flex items-center gap-2 text-xs text-text">
              <input
                type="checkbox"
                disabled={savingEdit}
                checked={editActive}
                onChange={(e) => setEditActive(e.target.checked)}
                className="h-4 w-4 rounded border-control accent-accent"
              />
              <span>保持启用状态（取消停用即可恢复使用）</span>
            </label>
            <div className="flex flex-wrap justify-end gap-2 pt-2">
              <Button variant="secondary" disabled={savingEdit} className="min-h-11 sm:min-h-9" onClick={() => setEditingInvite(null)}>
                取消
              </Button>
              <Button type="submit" busy={savingEdit} className="min-h-11 sm:min-h-9">
                保存修改
              </Button>
            </div>
          </form>
        </AdminDrawer>
      )}
      {confirmRevoke && (
        <ConfirmActionDialog
          title="停用邀请码？"
          confirmLabel="确认停用"
          description={
            <>
              停用后，新用户将无法再凭邀请码「{maskInviteCode(confirmRevoke.code)}」
              {confirmRevoke.label ? `（${confirmRevoke.label}）` : ""} 注册；已加入的成员账号不受影响，操作不可撤销。
            </>
          }
          onConfirm={() => handleRevoke(confirmRevoke.code)}
          onClose={() => setConfirmRevoke(null)}
        />
      )}
    </div>
  );
}
