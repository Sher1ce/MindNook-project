import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { RefreshCw, Search, UserCog } from "lucide-react";
import { api } from "../../api/client";
import type { AdminOverviewUser, AuthAccountItem } from "../../api/types";
import { useAuth } from "../../contexts/AuthContext";
import { Badge } from "../Badge";
import { Button } from "../Button";
import { ConfirmActionDialog } from "../ConfirmActionDialog";
import { EmptyState } from "../EmptyState";
import { Skeleton } from "../Skeleton";
import { useToast } from "../Toast";
import { AdminMemberDetailDrawer, type MemberFormState } from "./AdminMemberDetailDrawer";
import { errorMessage, isForbiddenError, useLatestRequest } from "./useAdminGuard";

interface AdminMembersViewProps {
  onForbidden: () => void;
}

const EMPTY_FORM: MemberFormState = {
  editName: "",
  editRole: "member",
  chatMode: "default",
  editChatLimit: "",
  webMode: "default",
  editWebLimit: "",
  editPassword: "",
};

export function AdminMembersView({ onForbidden }: AdminMembersViewProps) {
  const toast = useToast();
  const { user: self } = useAuth();
  const [users, setUsers] = useState<AdminOverviewUser[] | null>(null);
  const [rawUsers, setRawUsers] = useState<Record<string, AuthAccountItem>>({});
  const [rawError, setRawError] = useState("");
  const [rawLoading, setRawLoading] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [lockedIds, setLockedIds] = useState<Set<string>>(() => new Set());
  const locksRef = useRef(new Set<string>());

  const [editing, setEditing] = useState<AdminOverviewUser | null>(null);
  const [form, setForm] = useState<MemberFormState>(EMPTY_FORM);
  const [formError, setFormError] = useState("");
  const [confirmAction, setConfirmAction] = useState<"toggle" | "delete" | null>(null);

  const { nextSeq, isCurrent } = useLatestRequest();
  const onForbiddenRef = useRef(onForbidden);
  onForbiddenRef.current = onForbidden;

  const handleForbidden = useCallback(() => {
    setUsers(null);
    setRawUsers({});
    setEditing(null);
    setConfirmAction(null);
    onForbiddenRef.current();
  }, []);

  const populateFormFromRaw = useCallback((row: AdminOverviewUser, raw: AuthAccountItem | undefined) => {
    setForm({
      editName: row.display_name || row.username,
      editRole: row.role,
      chatMode: raw && raw.daily_chat_limit != null ? "custom" : "default",
      editChatLimit: raw && raw.daily_chat_limit != null ? String(raw.daily_chat_limit) : "",
      webMode: raw && raw.daily_web_limit != null ? "custom" : "default",
      editWebLimit: raw && raw.daily_web_limit != null ? String(raw.daily_web_limit) : "",
      editPassword: "",
    });
    setFormError("");
  }, []);

  const load = useCallback(async () => {
    const seq = nextSeq();
    setLoading(true);
    setError("");
    setRawError("");
    try {
      const [ovRes, rawRes] = await Promise.allSettled([
        api.authAdminOverview(),
        api.authListUsers(),
      ]);
      if (!isCurrent(seq)) return;

      const forbiddenReason = [ovRes, rawRes].find(
        (res): res is PromiseRejectedResult => res.status === "rejected" && isForbiddenError(res.reason),
      );
      if (forbiddenReason) {
        handleForbidden();
        return;
      }

      if (ovRes.status === "fulfilled") setUsers(ovRes.value.users);
      else setError(errorMessage(ovRes.reason, "成员列表加载失败，请重试。"));

      if (rawRes.status === "fulfilled") {
        const map: Record<string, AuthAccountItem> = {};
        for (const acc of rawRes.value) map[acc.user_id] = acc;
        setRawUsers(map);
      } else {
        setRawError(errorMessage(rawRes.reason, "成员配额明细读取失败。"));
      }
    } finally {
      if (isCurrent(seq)) setLoading(false);
    }
  }, [handleForbidden, isCurrent, nextSeq]);

  useEffect(() => {
    void load();
  }, [load]);

  const reloadRawUsers = useCallback(async (targetRow?: AdminOverviewUser) => {
    const seq = nextSeq();
    setRawLoading(true);
    setRawError("");
    try {
      const accounts = await api.authListUsers();
      if (!isCurrent(seq)) return;
      const map: Record<string, AuthAccountItem> = {};
      for (const acc of accounts) map[acc.user_id] = acc;
      setRawUsers(map);
      if (targetRow) populateFormFromRaw(targetRow, map[targetRow.user_id]);
    } catch (cause) {
      if (!isCurrent(seq)) return;
      if (isForbiddenError(cause)) {
        handleForbidden();
        return;
      }
      setRawError(errorMessage(cause, "成员配额明细读取失败，请重试。"));
    } finally {
      if (isCurrent(seq)) setRawLoading(false);
    }
  }, [handleForbidden, isCurrent, nextSeq, populateFormFromRaw]);

  function openMemberDrawer(row: AdminOverviewUser) {
    setEditing(row);
    setConfirmAction(null);
    populateFormFromRaw(row, rawUsers[row.user_id]);
  }

  function acquireLock(userId: string): boolean {
    if (locksRef.current.has(userId)) return false;
    locksRef.current.add(userId);
    setLockedIds((prev) => new Set(prev).add(userId));
    return true;
  }

  function releaseLock(userId: string) {
    locksRef.current.delete(userId);
    setLockedIds((prev) => {
      const next = new Set(prev);
      next.delete(userId);
      return next;
    });
  }

  const editingRaw = editing ? rawUsers[editing.user_id] : undefined;
  const editingLocked = editing ? lockedIds.has(editing.user_id) : false;
  const quotaUnavailable = Boolean(editing && (!editingRaw || rawError));

  async function handleSaveUser(event: FormEvent) {
    event.preventDefault();
    if (!editing || quotaUnavailable) return;
    setFormError("");
    if (form.editPassword && form.editPassword.length < 8) {
      setFormError("重置密码长度至少为 8 位");
      return;
    }

    let chatLimit: number | null = null;
    if (form.chatMode === "custom") {
      const parsed = Number.parseInt(form.editChatLimit.trim(), 10);
      if (!Number.isFinite(parsed) || parsed < 1) {
        setFormError("自定义每日对话配额须为 ≥ 1 的整数");
        return;
      }
      chatLimit = parsed;
    }

    let webLimit: number | null = null;
    if (form.webMode === "custom") {
      const parsed = Number.parseInt(form.editWebLimit.trim(), 10);
      if (!Number.isFinite(parsed) || parsed < 0) {
        setFormError("自定义每日搜索配额须为 ≥ 0 的整数");
        return;
      }
      webLimit = parsed;
    }

    const userId = editing.user_id;
    if (!acquireLock(userId)) return;
    const seq = nextSeq();
    try {
      const updatedRaw = await api.authUpdateUser(userId, {
        display_name: form.editName.trim() || editing.username,
        role: form.editRole,
        daily_chat_limit: chatLimit,
        daily_web_limit: webLimit,
        ...(form.editPassword ? { new_password: form.editPassword } : {}),
      });
      if (!isCurrent(seq)) return;
      setRawUsers((prev) => ({ ...prev, [userId]: updatedRaw }));
      setUsers((prev) =>
        prev
          ? prev.map((row) =>
              row.user_id === userId ? { ...row, display_name: updatedRaw.display_name, role: updatedRaw.role } : row,
            )
          : prev,
      );
      toast("成员配置已保存", "success");
      setEditing(null);
      void load();
    } catch (cause) {
      if (!isCurrent(seq)) return;
      if (isForbiddenError(cause)) {
        handleForbidden();
        return;
      }
      const message = errorMessage(cause, "保存成员配置失败，已保留当前输入。");
      setFormError(message);
      toast(message, "error");
    } finally {
      releaseLock(userId);
    }
  }

  async function performToggleActive() {
    if (!editing) return;
    const target = editing;
    if (!acquireLock(target.user_id)) return;
    const seq = nextSeq();
    try {
      const updated = await api.authUpdateUser(target.user_id, { is_active: !target.is_active });
      if (!isCurrent(seq)) return;
      setRawUsers((prev) => ({ ...prev, [target.user_id]: updated }));
      setUsers((prev) =>
        prev
          ? prev.map((row) =>
              row.user_id === target.user_id
                ? { ...row, is_active: updated.is_active, role: updated.role, display_name: updated.display_name }
                : row,
            )
          : prev,
      );
      setEditing((cur) => (cur && cur.user_id === target.user_id ? { ...cur, is_active: updated.is_active } : cur));
      toast(updated.is_active ? `已启用 ${target.username}` : `已停用 ${target.username}`, "success");
    } catch (cause) {
      if (!isCurrent(seq)) throw cause;
      if (isForbiddenError(cause)) {
        handleForbidden();
        throw cause;
      }
      toast(cause);
      throw cause;
    } finally {
      releaseLock(target.user_id);
    }
  }

  async function performDeleteUser() {
    if (!editing) return;
    const target = editing;
    if (!acquireLock(target.user_id)) return;
    const seq = nextSeq();
    try {
      await api.authDeleteUser(target.user_id);
      if (!isCurrent(seq)) return;
      setUsers((prev) => (prev ? prev.filter((row) => row.user_id !== target.user_id) : prev));
      setRawUsers((prev) => {
        const next = { ...prev };
        delete next[target.user_id];
        return next;
      });
      setEditing(null);
      toast(`已删除账号 ${target.username}`, "success");
    } catch (cause) {
      if (!isCurrent(seq)) throw cause;
      if (isForbiddenError(cause)) {
        handleForbidden();
        throw cause;
      }
      toast(cause);
      throw cause;
    } finally {
      releaseLock(target.user_id);
    }
  }

  const filtered = useMemo(() => {
    if (!users) return [];
    const needle = query.trim().toLowerCase();
    if (!needle) return users;
    return users.filter(
      (row) =>
        row.username.toLowerCase().includes(needle) ||
        (row.display_name || "").toLowerCase().includes(needle),
    );
  }, [users, query]);

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line pb-4">
        <div className="min-w-0">
          <h2 className="text-base font-semibold text-text">成员</h2>
          <p className="mt-1 text-xs text-muted">查看成员资料与用量，点击「管理」修改角色、每日上限、密码或账号状态。</p>
        </div>
        <Button variant="secondary" busy={loading} className="min-h-11 sm:min-h-9" onClick={() => void load()}>
          <RefreshCw size={14} aria-hidden="true" />
          刷新
        </Button>
      </div>

      {users && users.length > 0 && (
        <div className="relative">
          <Search size={15} aria-hidden="true" className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted" />
          <input
            type="search"
            aria-label="筛选成员"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="按用户名或显示名筛选…"
            className="w-full !pl-9"
          />
        </div>
      )}

      {users && (error || rawError) && (
        <div role="alert" className="flex flex-wrap items-center justify-between gap-2 rounded-row border border-negative/40 bg-surface px-3.5 py-2.5 text-sm text-negative">
          <span>{error ? `刷新失败，保留上次列表：${error}` : `配额明细读取失败：${rawError}`}</span>
          <Button variant="secondary" className="min-h-11 sm:min-h-8" onClick={() => void load()}>
            重试
          </Button>
        </div>
      )}

      {loading && !users ? (
        <Skeleton variant="rows" rows={3} />
      ) : !users ? (
        <EmptyState
          title="成员列表加载失败"
          description={error || "请检查服务状态后重试。"}
          action={<Button onClick={() => void load()}>重试</Button>}
        />
      ) : users.length === 0 ? (
        <EmptyState title="暂无成员记录" description="签发邀请码后，新注册成员会出现在这里。" />
      ) : filtered.length === 0 ? (
        <EmptyState
          title="没有匹配的成员"
          description={`当前已加载成员中没有匹配「${query.trim()}」的账号。`}
          action={<Button variant="secondary" onClick={() => setQuery("")}>清除筛选</Button>}
        />
      ) : (
        <ul className="divide-y divide-line rounded-row border border-line">
          {filtered.map((row) => {
            const isSelf = row.user_id === self?.user_id;
            const rowLocked = lockedIds.has(row.user_id);
            return (
              <li key={row.user_id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 text-xs">
                <div className="min-w-0 flex-1 basis-56 space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-medium text-text">{row.display_name || row.username}</span>
                    <span className="text-muted">@{row.username}</span>
                    <Badge tone={row.role === "admin" ? "positive" : "neutral"}>
                      {row.role === "admin" ? "管理员" : "成员"}
                    </Badge>
                    {!row.is_active && <Badge tone="negative">已停用</Badge>}
                    {isSelf && <span className="text-xs text-muted">(当前登录)</span>}
                  </div>
                  <p className="num text-muted">
                    资料 {row.documents_count} · 会话 {row.sessions_count} · 消息 {row.messages_count} · 知识点 {row.knowledge_points_count}
                    {" · "}今日对话 {row.daily_chat_used}/{row.daily_chat_limit ?? "不限"}
                    {" · "}今日搜索 {row.daily_web_used}/{row.daily_web_limit ?? "不限"}
                  </p>
                </div>
                <Button
                  variant="secondary"
                  busy={rowLocked}
                  className="min-h-11 shrink-0 px-3 text-xs sm:min-h-9"
                  onClick={() => openMemberDrawer(row)}
                >
                  <UserCog size={14} aria-hidden="true" />
                  管理
                </Button>
              </li>
            );
          })}
        </ul>
      )}

      {editing && (
        <AdminMemberDetailDrawer
          editing={editing}
          editingRaw={editingRaw}
          isSelf={editing.user_id === self?.user_id}
          editingLocked={editingLocked}
          quotaUnavailable={quotaUnavailable}
          rawLoading={rawLoading}
          form={form}
          formError={formError}
          onChange={(patch) => setForm((prev) => ({ ...prev, ...patch }))}
          onRetryRaw={() => void reloadRawUsers(editing)}
          onSubmit={(event) => void handleSaveUser(event)}
          onClose={() => !editingLocked && setEditing(null)}
          onRequestToggle={() => setConfirmAction("toggle")}
          onRequestDelete={() => setConfirmAction("delete")}
        />
      )}

      {editing && confirmAction === "toggle" && (
        <ConfirmActionDialog
          title={editing.is_active ? "停用成员账号" : "启用成员账号"}
          danger={editing.is_active}
          confirmLabel={editing.is_active ? "确认停用" : "确认启用"}
          description={
            editing.is_active
              ? `确定停用账号「${editing.display_name || editing.username} (@${editing.username})」吗？停用后该成员无法登录，现有会话将失效，学习记录仍保留。`
              : `确定重新启用账号「${editing.display_name || editing.username} (@${editing.username})」吗？启用后该成员可凭原密码登录使用。`
          }
          onConfirm={performToggleActive}
          onClose={() => setConfirmAction(null)}
        />
      )}

      {editing && confirmAction === "delete" && (
        <ConfirmActionDialog
          title="删除成员账号"
          confirmLabel="确认删除"
          description={`确定永久删除账号「${editing.display_name || editing.username} (@${editing.username})」吗？其账号权限、个人模型密钥、工作区文件和上传图片将被移除且无法恢复。`}
          onConfirm={performDeleteUser}
          onClose={() => setConfirmAction(null)}
        />
      )}
    </div>
  );
}
