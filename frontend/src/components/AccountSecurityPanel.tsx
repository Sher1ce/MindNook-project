import { useState, type FormEvent } from "react";
import { api } from "../api/client";
import { useAuth } from "../contexts/AuthContext";
import { Button } from "./Button";
import { useToast } from "./Toast";

export function AccountSecurityPanel() {
  const toast = useToast();
  const { user, quota, refresh, logout } = useAuth();
  const [oldPassword, setOldPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [saving, setSaving] = useState(false);
  const [passwordExpanded, setPasswordExpanded] = useState(false);

  if (!user) return null;

  async function handleChangePassword(event: FormEvent) {
    event.preventDefault();
    if (saving) return;
    if (!oldPassword) {
      toast("请输入原密码", "error");
      return;
    }
    if (newPassword.length < 8) {
      toast("新密码长度至少为 8 位", "error");
      return;
    }
    if (newPassword !== confirmPassword) {
      toast("两次输入的新密码不一致", "error");
      return;
    }
    setSaving(true);
    try {
      await api.authChangePassword({ old_password: oldPassword, new_password: newPassword });
      setOldPassword("");
      setNewPassword("");
      setConfirmPassword("");
      toast("密码修改成功，请使用新密码重新登录。", "success");
      await refresh();
    } catch (error) {
      toast(error);
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-4">
        <div>
          <h2 className="text-base font-semibold text-text">账号与用量</h2>
          <p className="mt-1 text-xs text-muted">当前账号服务端配置 · 查看登录身份、今日额度使用情况及修改登录密码。</p>
        </div>
        <Button variant="secondary" className="min-h-11 sm:min-h-9" onClick={() => void logout()}>
          退出登录
        </Button>
      </div>

      <dl className="max-w-lg divide-y divide-line border-t border-b border-line text-sm">
        <div className="flex items-center justify-between gap-3 py-2.5">
          <dt className="font-medium text-text">用户名</dt>
          <dd className="text-muted">{user.username}</dd>
        </div>
        <div className="flex items-center justify-between gap-3 py-2.5">
          <dt className="font-medium text-text">显示昵称</dt>
          <dd className="text-muted">{user.display_name || user.username}</dd>
        </div>
        <div className="flex items-center justify-between gap-3 py-2.5">
          <dt className="font-medium text-text">账号角色</dt>
          <dd className="text-muted">{user.role === "admin" ? "管理员（无每日额度限制）" : "内测成员"}</dd>
        </div>
        {quota && (
          <>
            <div className="flex items-center justify-between gap-3 py-2.5">
              <dt className="font-medium text-text">今日 AI 对话用量</dt>
              <dd className="num text-muted">
                {quota.daily_chat_used} / {quota.daily_chat_limit ?? "不限"}
              </dd>
            </div>
            <div className="flex items-center justify-between gap-3 py-2.5">
              <dt className="font-medium text-text">今日联网搜索用量</dt>
              <dd className="num text-muted">
                {quota.daily_web_used} / {quota.daily_web_limit ?? "不限"}
              </dd>
            </div>
          </>
        )}
      </dl>

      <div className="max-w-lg space-y-3 border-t border-line pt-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h3 className="text-sm font-semibold text-text">修改登录密码</h3>
            <p className="mt-0.5 text-xs text-muted">修改成功后需使用新密码重新登录。</p>
          </div>
          <Button
            type="button"
            variant="secondary"
            aria-expanded={passwordExpanded}
            aria-controls="account-password-form"
            className="min-h-11 sm:min-h-9"
            onClick={() => setPasswordExpanded((prev) => !prev)}
          >
            {passwordExpanded ? "收起" : "展开修改"}
          </Button>
        </div>

        {passwordExpanded && (
          <form id="account-password-form" onSubmit={(event) => void handleChangePassword(event)} className="space-y-3 pt-1">
            <div className="grid max-w-md gap-3">
              <label className="block text-xs">
                <span className="mb-1 block font-medium text-text">原密码</span>
                <input
                  type="password"
                  autoComplete="current-password"
                  disabled={saving}
                  value={oldPassword}
                  onChange={(e) => setOldPassword(e.target.value)}
                  className="w-full"
                />
              </label>
              <label className="block text-xs">
                <span className="mb-1 block font-medium text-text">新密码（至少 8 位）</span>
                <input
                  type="password"
                  autoComplete="new-password"
                  disabled={saving}
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  className="w-full"
                />
              </label>
              <label className="block text-xs">
                <span className="mb-1 block font-medium text-text">确认新密码</span>
                <input
                  type="password"
                  autoComplete="new-password"
                  disabled={saving}
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  className="w-full"
                />
              </label>
            </div>
            <Button type="submit" busy={saving} className="min-h-11 sm:min-h-9">
              更新密码并重新登录
            </Button>
          </form>
        )}
      </div>
    </div>
  );
}
