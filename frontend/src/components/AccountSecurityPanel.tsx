import { useRef, useState, type ChangeEvent, type FormEvent } from "react";
import { Camera, Trash2 } from "lucide-react";
import { api } from "../api/client";
import { useAuth } from "../contexts/AuthContext";
import { Button } from "./Button";
import { useToast } from "./Toast";

export function AccountSecurityPanel({
  section = "all",
}: {
  section?: "all" | "profile" | "security" | "quota";
}) {
  const toast = useToast();
  const { user, quota, refresh, updateUser, logout } = useAuth();
  const avatarInputRef = useRef<HTMLInputElement>(null);
  const [avatarBusy, setAvatarBusy] = useState(false);
  const [editingProfile, setEditingProfile] = useState(false);
  const [profileUsername, setProfileUsername] = useState(user?.username ?? "");
  const [profileDisplayName, setProfileDisplayName] = useState(user?.display_name ?? "");
  const [profileSaving, setProfileSaving] = useState(false);
  const [oldPassword, setOldPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [saving, setSaving] = useState(false);
  const [passwordExpanded, setPasswordExpanded] = useState(section === "security");

  if (!user) return null;

  const accountName = user.display_name || user.username;
  const showProfile = section === "all" || section === "profile";
  const showQuota = section === "all" || section === "quota";
  const showSecurity = section === "all" || section === "security";

  async function handleAvatarChange(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file || avatarBusy) return;
    if (!["image/png", "image/jpeg", "image/webp"].includes(file.type)) {
      toast("请选择 PNG、JPG 或 WEBP 格式的图片", "error");
      return;
    }
    if (file.size > 2 * 1024 * 1024) {
      toast("头像图片不能超过 2 MB", "error");
      return;
    }
    setAvatarBusy(true);
    try {
      const nextUser = await api.authUploadAvatar(file);
      updateUser(nextUser);
      toast("头像已更新", "success");
    } catch (error) {
      toast(error);
    } finally {
      setAvatarBusy(false);
    }
  }

  async function handleRemoveAvatar() {
    if (avatarBusy || !user?.avatar_url) return;
    setAvatarBusy(true);
    try {
      const nextUser = await api.authDeleteAvatar();
      updateUser(nextUser);
      toast("已移除头像", "success");
    } catch (error) {
      toast(error);
    } finally {
      setAvatarBusy(false);
    }
  }

  async function handleSaveProfile(event: FormEvent) {
    event.preventDefault();
    if (profileSaving || !user) return;
    const nextUsername = profileUsername.trim().toLowerCase();
    const nextDisplayName = profileDisplayName.trim();
    if (!nextUsername || !/^[a-z0-9_-]{3,32}$/.test(nextUsername)) {
      toast("用户名须为 3–32 位英文字母、数字、下划线或连字符", "error");
      return;
    }
    if (!nextDisplayName) {
      toast("显示昵称不能为空", "error");
      return;
    }
    setProfileSaving(true);
    try {
      const nextUser = await api.authUpdateProfile({
        username: nextUsername,
        display_name: nextDisplayName,
      });
      updateUser(nextUser);
      setEditingProfile(false);
      toast("账号资料已更新", "success");
    } catch (error) {
      toast(error);
    } finally {
      setProfileSaving(false);
    }
  }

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
      {showProfile && (
        <>
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line pb-4">
            <div className="flex items-center gap-3.5">
              <div className="grid h-14 w-14 shrink-0 place-items-center overflow-hidden rounded-full border border-line bg-active text-lg font-semibold text-accent">
                {user.avatar_url ? (
                  <img src={user.avatar_url} alt={accountName} className="h-full w-full object-cover" />
                ) : (
                  Array.from(accountName.trim())[0]?.toLocaleUpperCase()
                )}
              </div>
              <div>
                <h2 className="text-base font-semibold text-text">{accountName}</h2>
                <p className="mt-0.5 text-xs text-muted">
                  @{user.username} · {user.role === "admin" ? "管理员" : "内测成员"}
                </p>
                <div className="mt-2 flex flex-wrap items-center gap-2">
                  <input
                    ref={avatarInputRef}
                    type="file"
                    accept="image/png,image/jpeg,image/webp"
                    className="hidden"
                    onChange={(e) => void handleAvatarChange(e)}
                  />
                  <Button
                    type="button"
                    variant="secondary"
                    busy={avatarBusy}
                    className="h-8 px-2.5 text-xs"
                    onClick={() => avatarInputRef.current?.click()}
                  >
                    <Camera size={13} aria-hidden="true" />
                    上传头像
                  </Button>
                  {user.avatar_url && (
                    <Button
                      type="button"
                      variant="ghost"
                      disabled={avatarBusy}
                      className="h-8 px-2.5 text-xs text-muted hover:text-negative"
                      onClick={() => void handleRemoveAvatar()}
                    >
                      <Trash2 size={13} aria-hidden="true" />
                      移除
                    </Button>
                  )}
                </div>
              </div>
            </div>
            <Button variant="secondary" className="min-h-10 sm:min-h-9" onClick={() => void logout()}>
              退出登录
            </Button>
          </div>

          <div className="max-w-lg space-y-3 border-b border-line pb-4">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-sm font-semibold text-text">基本信息</h3>
              {!editingProfile && (
                <Button
                  type="button"
                  variant="secondary"
                  className="h-8 px-2.5 text-xs"
                  onClick={() => {
                    setProfileUsername(user.username);
                    setProfileDisplayName(user.display_name || user.username);
                    setEditingProfile(true);
                  }}
                >
                  修改账号
                </Button>
              )}
            </div>

            {editingProfile ? (
              <form onSubmit={(e) => void handleSaveProfile(e)} className="space-y-3 rounded-row border border-line bg-surface/50 p-3.5 text-sm">
                <label className="block text-xs">
                  <span className="mb-1 block font-medium text-text">用户名（登录账号，3–32 位字母/数字/_/-）</span>
                  <input
                    type="text"
                    autoComplete="off"
                    disabled={profileSaving}
                    value={profileUsername}
                    onChange={(e) => setProfileUsername(e.target.value)}
                    className="h-9 w-full text-sm"
                  />
                </label>
                <label className="block text-xs">
                  <span className="mb-1 block font-medium text-text">显示昵称</span>
                  <input
                    type="text"
                    maxLength={64}
                    disabled={profileSaving}
                    value={profileDisplayName}
                    onChange={(e) => setProfileDisplayName(e.target.value)}
                    className="h-9 w-full text-sm"
                  />
                </label>
                <div className="flex flex-wrap items-center gap-2 pt-1">
                  <Button type="submit" busy={profileSaving} className="h-8 px-3 text-xs">
                    保存修改
                  </Button>
                  <Button
                    type="button"
                    variant="secondary"
                    disabled={profileSaving}
                    className="h-8 px-3 text-xs"
                    onClick={() => setEditingProfile(false)}
                  >
                    取消
                  </Button>
                </div>
              </form>
            ) : (
              <dl className="divide-y divide-line border-t border-line text-sm">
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
              </dl>
            )}
          </div>
        </>
      )}

      {showQuota && (
        <div className="space-y-3">
          {section === "quota" && (
            <div className="border-b border-line pb-3">
              <h2 className="text-base font-semibold text-text">用量与配额</h2>
              <p className="mt-1 text-xs text-muted">查看当前账号每日 AI 对话与联网检索额度使用情况。</p>
            </div>
          )}
          {quota ? (
            <dl className="max-w-lg divide-y divide-line border-t border-b border-line text-sm">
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
            </dl>
          ) : (
            <p className="text-sm text-muted">当前未启用云端额度限制。</p>
          )}
        </div>
      )}

      {showSecurity && (
        <div className={section === "security" ? "space-y-4" : "max-w-lg space-y-3 border-t border-line pt-4"}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className={section === "security" ? "text-base font-semibold text-text" : "text-sm font-semibold text-text"}>修改登录密码</h3>
              <p className="mt-0.5 text-xs text-muted">修改成功后需使用新密码重新登录。</p>
            </div>
            {section !== "security" && (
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
            )}
          </div>

          {(passwordExpanded || section === "security") && (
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
      )}
    </div>
  );
}
