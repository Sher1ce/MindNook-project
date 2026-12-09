import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { Check, Copy, Plus, RefreshCw, Shield, Trash2, UserCog } from "lucide-react";
import { api } from "../api/client";
import type { AdminOverview, AdminOverviewUser, AuthAccountItem, AuthInvite, FeedbackItem } from "../api/types";
import { useAuth } from "../contexts/AuthContext";
import { Button } from "./Button";
import { ConfirmActionDialog } from "./ConfirmActionDialog";
import { Modal } from "./Modal";
import { Skeleton } from "./Skeleton";
import { useToast } from "./Toast";

function formatBytes(bytes: number | null | undefined): string {
  if (typeof bytes !== "number" || !Number.isFinite(bytes) || bytes < 0) return "—";
  if (bytes < 1024) return `${bytes} B`;
  const units = ["KB", "MB", "GB"];
  let value = bytes;
  let unit = "";
  for (const next of units) {
    value /= 1024;
    unit = next;
    if (value < 1024) break;
  }
  return `${value >= 100 ? Math.round(value) : value.toFixed(1)} ${unit}`;
}

function MetricCard({ label, value, hint }: { label: string; value: string | number; hint?: string }) {
  return (
    <div className="rounded-row border border-line bg-surface px-3 py-2.5">
      <div className="text-xs text-muted">{label}</div>
      <div className="num mt-1 text-lg font-semibold text-text">{value}</div>
      {hint && <div className="mt-0.5 text-[11px] text-muted">{hint}</div>}
    </div>
  );
}

export function AdminCloudPanel() {
  const toast = useToast();
  const { user: self } = useAuth();
  const [overview, setOverview] = useState<AdminOverview | null>(null);
  const [invites, setInvites] = useState<AuthInvite[]>([]);
  const [rawUsers, setRawUsers] = useState<Record<string, AuthAccountItem>>({});
  const [loading, setLoading] = useState(true);

  const [inviteLabel, setInviteLabel] = useState("");
  const [inviteCode, setInviteCode] = useState("");
  const [inviteMaxUses, setInviteMaxUses] = useState("10");
  const [inviteDays, setInviteDays] = useState("30");
  const [creatingInvite, setCreatingInvite] = useState(false);
  const [copiedCode, setCopiedCode] = useState<string | null>(null);

  const [editing, setEditing] = useState<AdminOverviewUser | null>(null);
  const [editName, setEditName] = useState("");
  const [editRole, setEditRole] = useState<"admin" | "member">("member");
  const [editChatLimit, setEditChatLimit] = useState("");
  const [editWebLimit, setEditWebLimit] = useState("");
  const [editPassword, setEditPassword] = useState("");
  const [savingUser, setSavingUser] = useState(false);

  const [deleting, setDeleting] = useState<AdminOverviewUser | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    try {
      const [ov, inv, accounts] = await Promise.all([
        api.authAdminOverview(),
        api.authListInvites(),
        api.authListUsers(),
      ]);
      setOverview(ov);
      setInvites(inv);
      const map: Record<string, AuthAccountItem> = {};
      for (const acc of accounts) map[acc.user_id] = acc;
      setRawUsers(map);
    } catch (error) {
      toast(error);
    } finally {
      setLoading(false);
    }
  }, [toast]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  async function handleCreateInvite(event: FormEvent) {
    event.preventDefault();
    if (creatingInvite) return;
    const maxUses = Number.parseInt(inviteMaxUses, 10);
    if (!Number.isFinite(maxUses) || maxUses < 1) {
      toast("可用次数须为正整数", "error");
      return;
    }
    let expiresAt: string | null = null;
    const days = inviteDays.trim() ? Number.parseInt(inviteDays.trim(), 10) : 0;
    if (inviteDays.trim()) {
      if (!Number.isFinite(days) || days < 1) {
        toast("有效天数须为正整数或留空", "error");
        return;
      }
      expiresAt = new Date(Date.now() + days * 86400 * 1000).toISOString();
    }
    setCreatingInvite(true);
    try {
      const created = await api.authCreateInvite({
        code: inviteCode.trim() || null,
        label: inviteLabel.trim(),
        max_uses: maxUses,
        expires_at: expiresAt,
      });
      setInvites((prev) => [created, ...prev]);
      setInviteCode("");
      setInviteLabel("");
      toast(`已生成邀请码：${created.code}`, "success");
      void loadAll();
    } catch (error) {
      toast(error);
    } finally {
      setCreatingInvite(false);
    }
  }

  async function handleRevokeInvite(code: string) {
    try {
      await api.authRevokeInvite(code);
      toast("邀请码已停用", "success");
      await loadAll();
    } catch (error) {
      toast(error);
    }
  }

  async function copyCode(code: string) {
    try {
      await navigator.clipboard.writeText(code);
      setCopiedCode(code);
      setTimeout(() => setCopiedCode((cur) => (cur === code ? null : cur)), 1800);
      toast("邀请码已复制", "success");
    } catch {
      toast(`请手动复制邀请码：${code}`);
    }
  }

  function openEditUser(row: AdminOverviewUser) {
    const raw = rawUsers[row.user_id];
    setEditing(row);
    setEditName(row.display_name || row.username);
    setEditRole(row.role);
    setEditChatLimit(raw?.daily_chat_limit != null ? String(raw.daily_chat_limit) : "");
    setEditWebLimit(raw?.daily_web_limit != null ? String(raw.daily_web_limit) : "");
    setEditPassword("");
  }

  async function handleSaveUser(event: FormEvent) {
    event.preventDefault();
    if (!editing || savingUser) return;
    if (editPassword && editPassword.length < 8) {
      toast("重置密码长度至少为 8 位", "error");
      return;
    }
    const chatLimit = editChatLimit.trim() === "" ? null : Number.parseInt(editChatLimit.trim(), 10);
    const webLimit = editWebLimit.trim() === "" ? null : Number.parseInt(editWebLimit.trim(), 10);
    if (chatLimit !== null && (!Number.isFinite(chatLimit) || chatLimit < 1)) {
      toast("每日对话配额须为 >= 1 的整数或留空（沿用默认）", "error");
      return;
    }
    if (webLimit !== null && (!Number.isFinite(webLimit) || webLimit < 0)) {
      toast("每日联网配额须为 >= 0 的整数或留空（沿用默认）", "error");
      return;
    }
    setSavingUser(true);
    try {
      await api.authUpdateUser(editing.user_id, {
        display_name: editName.trim() || editing.username,
        role: editRole,
        daily_chat_limit: chatLimit,
        daily_web_limit: webLimit,
        ...(editPassword ? { new_password: editPassword } : {}),
      });
      toast("用户配置已更新", "success");
      setEditing(null);
      await loadAll();
    } catch (error) {
      toast(error);
    } finally {
      setSavingUser(false);
    }
  }

  async function toggleUserActive(row: AdminOverviewUser) {
    try {
      await api.authUpdateUser(row.user_id, { is_active: !row.is_active });
      toast(row.is_active ? `已停用 ${row.username}` : `已启用 ${row.username}`, "success");
      await loadAll();
    } catch (error) {
      toast(error);
    }
  }

  const totals = overview?.totals;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-4">
        <div>
          <h2 className="flex items-center gap-2 text-base font-semibold text-text">
            <Shield size={16} className="text-accent" aria-hidden="true" />
            MindNook 云端后台管理
          </h2>
          <p className="mt-1 text-xs text-muted">
            查看全站账号与资源占用，签发内测邀请码，调整成员每日额度、重置密码或停用账号。
          </p>
        </div>
        <Button variant="secondary" busy={loading} onClick={() => void loadAll()}>
          <RefreshCw size={14} aria-hidden="true" />
          刷新后台数据
        </Button>
      </div>

      {loading && !overview ? (
        <Skeleton rows={4} />
      ) : totals && (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
          <MetricCard label="活跃 / 总账号" value={`${totals.active_users} / ${totals.users}`} />
          <MetricCard label="可用邀请码" value={totals.invites_active} />
          <MetricCard label="资料文档" value={totals.documents} />
          <MetricCard label="对话会话 / 消息" value={`${totals.chat_sessions} / ${totals.chat_messages}`} />
          <MetricCard label="知识点" value={totals.knowledge_points} />
          <MetricCard label="数据库 / 上传" value={formatBytes(totals.db_bytes)} hint={`上传 ${formatBytes(totals.uploads_bytes)}`} />
        </div>
      )}

      {/* 邀请码管理 */}
      <section className="space-y-3 border-t border-line pt-5">
        <h3 className="text-sm font-semibold text-text">邀请码签发与管理</h3>
        <form onSubmit={(event) => void handleCreateInvite(event)} className="grid gap-2.5 rounded-row border border-line bg-surface p-3.5 sm:grid-cols-[1fr_1fr_90px_90px_auto] sm:items-end">
          <label className="block text-xs">
            <span className="mb-1 block text-muted">备注（如：数学一班）</span>
            <input type="text" value={inviteLabel} onChange={(e) => setInviteLabel(e.target.value)} placeholder="内测备注" className="h-9 w-full text-sm" />
          </label>
          <label className="block text-xs">
            <span className="mb-1 block text-muted">自定义邀请码（留空随机）</span>
            <input type="text" value={inviteCode} onChange={(e) => setInviteCode(e.target.value)} placeholder="如 MINDNOOK-01" className="h-9 w-full text-sm" />
          </label>
          <label className="block text-xs">
            <span className="mb-1 block text-muted">可用次数</span>
            <input type="number" min={1} value={inviteMaxUses} onChange={(e) => setInviteMaxUses(e.target.value)} className="h-9 w-full text-sm" />
          </label>
          <label className="block text-xs">
            <span className="mb-1 block text-muted">有效天数</span>
            <input type="number" min={1} value={inviteDays} onChange={(e) => setInviteDays(e.target.value)} placeholder="留空永久" className="h-9 w-full text-sm" />
          </label>
          <Button type="submit" busy={creatingInvite} className="h-9">
            <Plus size={14} aria-hidden="true" />
            生成
          </Button>
        </form>

        {invites.length > 0 && (
          <div className="divide-y divide-line rounded-row border border-line">
            {invites.map((invite) => {
              const expired = Boolean(invite.expires_at && Date.parse(invite.expires_at) <= Date.now());
              const exhausted = invite.used_count >= invite.max_uses;
              const usable = invite.is_active && !expired && !exhausted;
              return (
                <div key={invite.code} className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5 text-xs">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <code className="rounded bg-surface px-2 py-0.5 font-mono text-xs font-semibold text-text">{invite.code}</code>
                      <button
                        type="button"
                        onClick={() => void copyCode(invite.code)}
                        className="inline-flex items-center gap-1 text-accent hover:underline"
                      >
                        {copiedCode === invite.code ? <Check size={12} /> : <Copy size={12} />}
                        复制
                      </button>
                      <span className={`rounded px-1.5 py-0.5 text-[11px] ${usable ? "bg-surface text-accent" : "bg-surface text-muted"}`}>
                        {!invite.is_active ? "已停用" : expired ? "已过期" : exhausted ? "已用完" : "有效"}
                      </span>
                      {invite.label && <span className="text-muted">· {invite.label}</span>}
                    </div>
                    <p className="mt-1 text-[11px] text-muted">
                      已用 {invite.used_count}/{invite.max_uses}
                      {invite.expires_at ? ` · 有效期至 ${invite.expires_at.slice(0, 10)}` : " · 长期有效"}
                    </p>
                  </div>
                  {invite.is_active && (
                    <Button variant="secondary" className="h-8 px-2.5 text-xs" onClick={() => void handleRevokeInvite(invite.code)}>
                      停用
                    </Button>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </section>

      {/* 用户账号与用量表 */}
      <section className="space-y-3 border-t border-line pt-5">
        <h3 className="text-sm font-semibold text-text">账号与数据明细</h3>
        <div className="divide-y divide-line rounded-row border border-line">
          {(overview?.users ?? []).map((row) => {
            const isSelf = row.user_id === self?.user_id;
            return (
              <div key={row.user_id} className="flex flex-wrap items-center justify-between gap-3 px-3.5 py-3 text-xs">
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-medium text-text">{row.display_name || row.username}</span>
                    <span className="text-muted">@{row.username}</span>
                    <span className="rounded bg-surface px-1.5 py-0.5 text-[11px] text-accent">
                      {row.role === "admin" ? "管理员" : "成员"}
                    </span>
                    {!row.is_active && (
                      <span className="rounded bg-surface px-1.5 py-0.5 text-[11px] text-negative">已停用</span>
                    )}
                    {isSelf && <span className="text-[11px] text-muted">(当前登录)</span>}
                  </div>
                  <p className="mt-1 text-muted">
                    资料 {row.documents_count} · 会话 {row.sessions_count} · 消息 {row.messages_count} · 知识点 {row.knowledge_points_count}
                    {" · "}今日对话 {row.daily_chat_used}/{row.daily_chat_limit ?? "不限"}
                    {" · "}今日搜索 {row.daily_web_used}/{row.daily_web_limit ?? "不限"}
                  </p>
                </div>
                <div className="flex shrink-0 items-center gap-1.5">
                  <Button variant="secondary" className="h-8 px-2.5 text-xs" onClick={() => openEditUser(row)}>
                    <UserCog size={13} aria-hidden="true" />
                    管理
                  </Button>
                  {!isSelf && (
                    <>
                      <Button variant="secondary" className="h-8 px-2.5 text-xs" onClick={() => void toggleUserActive(row)}>
                        {row.is_active ? "停用" : "启用"}
                      </Button>
                      <Button variant="ghost" aria-label={`删除 ${row.username}`} className="h-8 px-2 text-negative" onClick={() => setDeleting(row)}>
                        <Trash2 size={14} aria-hidden="true" />
                      </Button>
                    </>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      </section>

      <FeedbackInbox />

      {editing && (
        <Modal compact title={`管理账号：${editing.username}`} onClose={() => !savingUser && setEditing(null)}>
          <form onSubmit={(event) => void handleSaveUser(event)} className="space-y-3.5 text-sm">
            <label className="block">
              <span className="mb-1 block text-xs font-medium text-text">显示昵称</span>
              <input type="text" value={editName} onChange={(e) => setEditName(e.target.value)} className="h-9 w-full text-sm" />
            </label>
            <label className="block">
              <span className="mb-1 block text-xs font-medium text-text">角色权限</span>
              <select
                value={editRole}
                disabled={editing.user_id === self?.user_id}
                onChange={(e) => setEditRole(e.target.value as "admin" | "member")}
                className="h-9 w-full text-sm"
              >
                <option value="member">内测成员</option>
                <option value="admin">管理员</option>
              </select>
            </label>
            <div className="grid grid-cols-2 gap-3">
              <label className="block">
                <span className="mb-1 block text-xs font-medium text-text">每日对话上限</span>
                <input type="number" min={1} value={editChatLimit} onChange={(e) => setEditChatLimit(e.target.value)} placeholder="默认上限" className="h-9 w-full text-sm" />
              </label>
              <label className="block">
                <span className="mb-1 block text-xs font-medium text-text">每日搜索上限</span>
                <input type="number" min={0} value={editWebLimit} onChange={(e) => setEditWebLimit(e.target.value)} placeholder="默认上限" className="h-9 w-full text-sm" />
              </label>
            </div>
            <label className="block">
              <span className="mb-1 block text-xs font-medium text-text">重置密码（留空则保持原密码）</span>
              <input type="password" autoComplete="new-password" value={editPassword} onChange={(e) => setEditPassword(e.target.value)} placeholder="至少 8 位字符" className="h-9 w-full text-sm" />
            </label>
            <div className="flex justify-end gap-2 pt-2">
              <Button variant="secondary" disabled={savingUser} onClick={() => setEditing(null)}>取消</Button>
              <Button type="submit" busy={savingUser}>保存设置</Button>
            </div>
          </form>
        </Modal>
      )}

      {deleting && (
        <ConfirmActionDialog
          title="删除成员账号"
          description={`确定删除账号「${deleting.display_name || deleting.username} (@${deleting.username})」吗？其账号权限、工作区文件和上传图片将被移除且无法恢复。`}
          confirmLabel="确认删除"
          onConfirm={async () => {
            await api.authDeleteUser(deleting.user_id);
            toast("账号已删除", "success");
            await loadAll();
          }}
          onClose={() => setDeleting(null)}
        />
      )}
    </div>
  );
}

function FeedbackInbox() {
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<FeedbackItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [pending, setPending] = useState<string[]>([]);
  const locks = useRef(new Set<string>());
  const loadingRef = useRef(false);

  const reload = useCallback(async () => {
    if (loadingRef.current || locks.current.size) return;
    loadingRef.current = true;
    setLoading(true);
    setError("");
    try {
      setItems(await api.listFeedback());
    } catch (error) {
      setError(error instanceof Error ? error.message : "用户反馈加载失败");
    } finally {
      loadingRef.current = false;
      setLoading(false);
    }
  }, []);

  async function toggle(item: FeedbackItem) {
    if (locks.current.has(item.id) || loadingRef.current) return;
    locks.current.add(item.id);
    setPending((ids) => [...ids, item.id]);
    try {
      const updated = await api.updateFeedbackStatus(item.id, item.status === "open" ? "resolved" : "open");
      setItems((old) => old.map((row) => row.id === updated.id ? updated : row));
    } catch (error) {
      toast(error);
    } finally {
      locks.current.delete(item.id);
      setPending((ids) => ids.filter((id) => id !== item.id));
    }
  }

  return (
    <details className="rounded-panel border border-line bg-ground p-4" onToggle={(event) => {
      setOpen(event.currentTarget.open);
      if (event.currentTarget.open) void reload();
    }}>
      <summary className="cursor-pointer text-base font-semibold text-text">用户反馈</summary>
      {open && <div className="mt-3 space-y-3">
        <Button variant="secondary" disabled={loading || Boolean(pending.length)} onClick={() => void reload()}>
          <RefreshCw size={14} aria-hidden="true" /> 刷新反馈
        </Button>
        {loading ? <Skeleton rowClassName="h-14" /> : error ? (
          <p role="alert" className="text-sm text-negative">{error}</p>
        ) : items.length === 0 ? (
          <p className="py-2 text-sm text-muted">还没有用户反馈。</p>
        ) : (
          <ul className="divide-y divide-line">
            {items.map((item) => (
              <li key={item.id} className="space-y-2 py-3 [overflow-wrap:anywhere]">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="text-sm font-medium text-text">{item.category} · {item.status === "open" ? "待处理" : "已解决"}</h3>
                  <Button variant="secondary" busy={pending.includes(item.id)} onClick={() => void toggle(item)}>
                    {item.status === "open" ? "标记已解决" : "重新打开"}
                  </Button>
                </div>
                <p className="text-[13px] text-muted">
                  {item.username} · <time dateTime={item.created_at}>{new Date(item.created_at).toLocaleString("zh-CN")}</time>
                  {item.page_path && " · " + item.page_path}
                </p>
                <p className="whitespace-pre-wrap text-sm text-text">{item.content}</p>
                {item.images.length > 0 && <div className="flex flex-wrap gap-2">
                  {item.images.filter((src) => /^\/api\/feedback\/images\/[\w.-]+\/[\da-f]{32}\.(?:jpg|png|webp|bmp)$/.test(src)).map((src, index) => (
                    <a key={src} href={src} target="_blank" rel="noopener noreferrer" aria-label={"打开反馈图片 " + (index + 1)}>
                      <img src={src} alt={"反馈图片 " + (index + 1)} loading="lazy" className="h-16 w-16 rounded-control object-cover" />
                    </a>
                  ))}
                </div>}
              </li>
            ))}
          </ul>
        )}
      </div>}
    </details>
  );
}
