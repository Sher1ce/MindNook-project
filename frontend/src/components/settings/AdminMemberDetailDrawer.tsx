import type { FormEvent } from "react";
import { ShieldAlert, Trash2 } from "lucide-react";
import type { AdminOverviewUser, AuthAccountItem, UserRole } from "../../api/types";
import { Button } from "../Button";
import { AdminDrawer } from "./AdminDrawer";

export type QuotaMode = "default" | "custom";

export interface MemberFormState {
  editName: string;
  editRole: UserRole;
  chatMode: QuotaMode;
  editChatLimit: string;
  webMode: QuotaMode;
  editWebLimit: string;
  editPassword: string;
}

interface AdminMemberDetailDrawerProps {
  editing: AdminOverviewUser;
  editingRaw: AuthAccountItem | undefined;
  isSelf: boolean;
  editingLocked: boolean;
  quotaUnavailable: boolean;
  rawLoading: boolean;
  form: MemberFormState;
  formError: string;
  onChange: (patch: Partial<MemberFormState>) => void;
  onRetryRaw: () => void;
  onSubmit: (event: FormEvent) => void;
  onClose: () => void;
  onRequestToggle: () => void;
  onRequestDelete: () => void;
}

export function AdminMemberDetailDrawer({
  editing,
  editingRaw,
  isSelf,
  editingLocked,
  quotaUnavailable,
  rawLoading,
  form,
  formError,
  onChange,
  onRetryRaw,
  onSubmit,
  onClose,
  onRequestToggle,
  onRequestDelete,
}: AdminMemberDetailDrawerProps) {
  return (
    <AdminDrawer
      title={`管理成员：${editing.display_name || editing.username}`}
      subtitle={`@${editing.username}${isSelf ? " · 当前登录账号" : ""}`}
      busy={editingLocked}
      onClose={onClose}
    >
      <div className="space-y-6">
        {(quotaUnavailable || !editingRaw) && (
          <div role="alert" className="space-y-2 rounded-row border border-negative/40 bg-surface p-3 text-xs text-negative">
            <p>成员原始配额与权限尚未读取成功，已禁用保存，避免把缺失值当成默认上限。</p>
            <Button variant="secondary" busy={rawLoading} className="min-h-11 sm:min-h-8" onClick={onRetryRaw}>
              重试读取配额
            </Button>
          </div>
        )}

        <form onSubmit={onSubmit} className="space-y-4 text-sm">
          {formError && (
            <p role="alert" className="rounded-row border border-negative/40 bg-surface px-3 py-2 text-xs text-negative">
              {formError}
            </p>
          )}

          <label className="block">
            <span className="mb-1 block text-xs font-medium text-text">显示昵称</span>
            <input
              type="text"
              maxLength={64}
              disabled={editingLocked}
              value={form.editName}
              onChange={(event) => onChange({ editName: event.target.value })}
              className="w-full"
            />
          </label>

          <label className="block">
            <span className="mb-1 block text-xs font-medium text-text">角色权限</span>
            <select
              value={form.editRole}
              disabled={editingLocked || isSelf}
              onChange={(event) => onChange({ editRole: event.target.value as UserRole })}
              className="w-full"
            >
              <option value="member">内测成员</option>
              <option value="admin">管理员</option>
            </select>
            {isSelf && <span className="mt-1 block text-xs text-muted">不能降级当前登录的管理员账号。</span>}
          </label>

          <fieldset disabled={editingLocked || quotaUnavailable} className="space-y-2 rounded-row border border-line bg-surface p-3">
            <legend className="px-1 text-xs font-medium text-text">每日对话上限</legend>
            <div className="flex flex-wrap gap-2">
              <label className="flex min-h-11 cursor-pointer items-center gap-2 rounded-control border border-line bg-ground px-3 py-1.5 text-xs sm:min-h-9">
                <input
                  type="radio"
                  name="chat-quota-mode"
                  checked={form.chatMode === "default"}
                  onChange={() => onChange({ chatMode: "default" })}
                />
                沿用站点默认
              </label>
              <label className="flex min-h-11 cursor-pointer items-center gap-2 rounded-control border border-line bg-ground px-3 py-1.5 text-xs sm:min-h-9">
                <input
                  type="radio"
                  name="chat-quota-mode"
                  checked={form.chatMode === "custom"}
                  onChange={() =>
                    onChange({
                      chatMode: "custom",
                      editChatLimit: !form.editChatLimit && editing.daily_chat_limit != null ? String(editing.daily_chat_limit) : form.editChatLimit,
                    })
                  }
                />
                自定义上限
              </label>
            </div>
            {form.chatMode === "default" ? (
              <p className="text-xs text-muted">
                保存后将提交 <code className="rounded bg-ground px-1">null</code>，由站点默认策略决定
                {editing.role === "admin" ? "（管理员不限）" : editing.daily_chat_limit != null ? `（当前生效 ${editing.daily_chat_limit} 次/天）` : ""}。
              </p>
            ) : (
              <label className="block pt-1">
                <span className="sr-only">自定义每日对话上限</span>
                <input
                  type="number"
                  min={1}
                  max={10000}
                  value={form.editChatLimit}
                  onChange={(event) => onChange({ editChatLimit: event.target.value })}
                  placeholder="输入 ≥ 1 的整数"
                  className="w-full"
                />
              </label>
            )}
          </fieldset>

          <fieldset disabled={editingLocked || quotaUnavailable} className="space-y-2 rounded-row border border-line bg-surface p-3">
            <legend className="px-1 text-xs font-medium text-text">每日联网搜索上限</legend>
            <div className="flex flex-wrap gap-2">
              <label className="flex min-h-11 cursor-pointer items-center gap-2 rounded-control border border-line bg-ground px-3 py-1.5 text-xs sm:min-h-9">
                <input
                  type="radio"
                  name="web-quota-mode"
                  checked={form.webMode === "default"}
                  onChange={() => onChange({ webMode: "default" })}
                />
                沿用站点默认
              </label>
              <label className="flex min-h-11 cursor-pointer items-center gap-2 rounded-control border border-line bg-ground px-3 py-1.5 text-xs sm:min-h-9">
                <input
                  type="radio"
                  name="web-quota-mode"
                  checked={form.webMode === "custom"}
                  onChange={() =>
                    onChange({
                      webMode: "custom",
                      editWebLimit: !form.editWebLimit && editing.daily_web_limit != null ? String(editing.daily_web_limit) : form.editWebLimit,
                    })
                  }
                />
                自定义上限
              </label>
            </div>
            {form.webMode === "default" ? (
              <p className="text-xs text-muted">
                保存后将提交 <code className="rounded bg-ground px-1">null</code>，由站点默认策略决定
                {editing.role === "admin" ? "（管理员不限）" : editing.daily_web_limit != null ? `（当前生效 ${editing.daily_web_limit} 次/天）` : ""}。
              </p>
            ) : (
              <label className="block pt-1">
                <span className="sr-only">自定义每日联网搜索上限</span>
                <input
                  type="number"
                  min={0}
                  max={10000}
                  value={form.editWebLimit}
                  onChange={(event) => onChange({ editWebLimit: event.target.value })}
                  placeholder="输入 ≥ 0 的整数"
                  className="w-full"
                />
              </label>
            )}
          </fieldset>

          <label className="block">
            <span className="mb-1 block text-xs font-medium text-text">重置密码（留空则保持原密码）</span>
            <input
              type="password"
              autoComplete="new-password"
              disabled={editingLocked}
              value={form.editPassword}
              onChange={(event) => onChange({ editPassword: event.target.value })}
              placeholder="至少 8 位字符"
              className="w-full"
            />
          </label>

          <div className="flex flex-wrap justify-end gap-2 pt-1">
            <Button variant="secondary" disabled={editingLocked} className="min-h-11 sm:min-h-9" onClick={onClose}>
              取消
            </Button>
            <Button type="submit" busy={editingLocked} disabled={quotaUnavailable} className="min-h-11 sm:min-h-9">
              保存成员设置
            </Button>
          </div>
        </form>

        {!isSelf && (
          <section className="space-y-3 border-t border-line pt-5">
            <h4 className="flex items-center gap-1.5 text-xs font-semibold text-text">
              <ShieldAlert size={14} className="text-warning" aria-hidden="true" />
              账号状态与危险操作
            </h4>
            <p className="text-xs text-muted">
              停用会立即阻断该成员登录并保留学习数据；删除将永久移除账号权限、个人密钥与上传文件。
            </p>
            <div className="flex flex-wrap gap-2">
              <Button variant="secondary" disabled={editingLocked} className="min-h-11 sm:min-h-9" onClick={onRequestToggle}>
                {editing.is_active ? "停用账号" : "启用账号"}
              </Button>
              <Button variant="danger" disabled={editingLocked} className="min-h-11 text-negative sm:min-h-9" onClick={onRequestDelete}>
                <Trash2 size={14} aria-hidden="true" />
                删除成员账号
              </Button>
            </div>
          </section>
        )}
      </div>
    </AdminDrawer>
  );
}
