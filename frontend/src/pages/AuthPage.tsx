import { useState, type FormEvent } from "react";
import { Download, KeyRound, ShieldCheck, Sparkles, UserPlus } from "lucide-react";
import { api } from "../api/client";
import { useAuth } from "../contexts/AuthContext";
import { Button } from "../components/Button";

type Mode = "login" | "register";

const DESKTOP_DOWNLOAD_URL = "/downloads/MindNook-Windows-Desktop.zip";

function isInsideDesktopShell(): boolean {
  return typeof window !== "undefined" && Boolean((window as unknown as { pywebview?: unknown }).pywebview);
}

export function AuthPage() {
  const { setFromSession } = useAuth();
  const [mode, setMode] = useState<Mode>("login");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [inviteCode, setInviteCode] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const showDesktopDownload = !isInsideDesktopShell();

  function switchMode(next: Mode) {
    setMode(next);
    setError("");
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    setError("");
    const cleanUser = username.trim();
    if (!cleanUser) {
      setError("请输入用户名");
      return;
    }
    if (!password) {
      setError("请输入密码");
      return;
    }
    if (mode === "register") {
      if (!inviteCode.trim()) {
        setError("请输入邀请码");
        return;
      }
      if (password.length < 8) {
        setError("密码长度至少为 8 位");
        return;
      }
      if (password !== confirmPassword) {
        setError("两次输入的密码不一致");
        return;
      }
    }

    setBusy(true);
    try {
      const session =
        mode === "login"
          ? await api.authLogin({ username: cleanUser, password })
          : await api.authRegister({
              username: cleanUser,
              password,
              invite_code: inviteCode.trim(),
              display_name: displayName.trim(),
            });
      setFromSession(session);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "操作失败，请稍后重试");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex min-h-dvh flex-col items-center justify-center bg-canvas px-4 py-8 text-text">
      <div className="w-full max-w-md space-y-5">
        <div className="rounded-panel border border-line bg-ground p-6 shadow-card sm:p-8">
          <div className="flex items-center gap-3">
            <img src="/icon.svg" alt="" aria-hidden="true" width={36} height={36} className="rounded-row" />
            <div>
              <h1 className="text-xl font-semibold tracking-tight text-text">MindNook</h1>
              <p className="text-xs text-muted">云端私密学习空间 · 账号数据彼此隔离</p>
            </div>
          </div>

          <div role="tablist" aria-label="登录或注册" className="mt-6 grid grid-cols-2 gap-1.5 rounded-row border border-line bg-surface p-1">
            <button
              type="button"
              role="tab"
              aria-selected={mode === "login"}
              onClick={() => switchMode("login")}
              className={`flex h-9 items-center justify-center gap-1.5 rounded-control text-sm font-medium transition-colors ${
                mode === "login" ? "bg-ground text-text shadow-sm" : "text-muted hover:text-text"
              }`}
            >
              <KeyRound size={15} aria-hidden="true" />
              登录
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={mode === "register"}
              onClick={() => switchMode("register")}
              className={`flex h-9 items-center justify-center gap-1.5 rounded-control text-sm font-medium transition-colors ${
                mode === "register" ? "bg-ground text-text shadow-sm" : "text-muted hover:text-text"
              }`}
            >
              <UserPlus size={15} aria-hidden="true" />
              邀请码注册
            </button>
          </div>

          <form onSubmit={(event) => void handleSubmit(event)} className="mt-5 space-y-4">
            {mode === "register" && (
              <div>
                <label htmlFor="auth-invite" className="mb-1.5 block text-xs font-medium text-text">
                  内测邀请码
                </label>
                <input
                  id="auth-invite"
                  type="text"
                  autoComplete="off"
                  disabled={busy}
                  value={inviteCode}
                  onChange={(e) => setInviteCode(e.target.value)}
                  placeholder="请输入管理员发放的邀请码"
                  className="h-10 w-full text-sm"
                />
              </div>
            )}

            <div>
              <label htmlFor="auth-username" className="mb-1.5 block text-xs font-medium text-text">
                用户名
              </label>
              <input
                id="auth-username"
                type="text"
                autoComplete="username"
                disabled={busy}
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder={mode === "register" ? "3–32 位字母、数字、下划线或连字符" : "请输入用户名"}
                className="h-10 w-full text-sm"
              />
            </div>

            {mode === "register" && (
              <div>
                <label htmlFor="auth-display" className="mb-1.5 block text-xs font-medium text-text">
                  显示昵称（选填）
                </label>
                <input
                  id="auth-display"
                  type="text"
                  autoComplete="nickname"
                  disabled={busy}
                  value={displayName}
                  onChange={(e) => setDisplayName(e.target.value)}
                  placeholder="默认同用户名"
                  className="h-10 w-full text-sm"
                />
              </div>
            )}

            <div>
              <label htmlFor="auth-password" className="mb-1.5 block text-xs font-medium text-text">
                密码
              </label>
              <input
                id="auth-password"
                type="password"
                autoComplete={mode === "login" ? "current-password" : "new-password"}
                disabled={busy}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder={mode === "register" ? "至少 8 位字符" : "请输入密码"}
                className="h-10 w-full text-sm"
              />
            </div>

            {mode === "register" && (
              <div>
                <label htmlFor="auth-password-confirm" className="mb-1.5 block text-xs font-medium text-text">
                  确认密码
                </label>
                <input
                  id="auth-password-confirm"
                  type="password"
                  autoComplete="new-password"
                  disabled={busy}
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  placeholder="请再次输入密码"
                  className="h-10 w-full text-sm"
                />
              </div>
            )}

            {error && (
              <p role="alert" className="rounded-row border border-negative/30 bg-surface px-3 py-2 text-xs text-negative">
                {error}
              </p>
            )}

            <Button type="submit" busy={busy} className="h-10 w-full">
              {mode === "login" ? "登录进入 MindNook" : "注册并登录"}
            </Button>
          </form>

          <div className="mt-5 flex items-center justify-between gap-2 border-t border-line pt-4 text-xs text-muted">
            <span className="inline-flex items-center gap-1.5">
              <ShieldCheck size={14} className="text-accent" aria-hidden="true" />
              个人资料、对话与笔记严格隔离
            </span>
            <span className="inline-flex items-center gap-1">
              <Sparkles size={13} aria-hidden="true" />
              云端同步
            </span>
          </div>
        </div>

        {showDesktopDownload && (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-panel border border-line bg-ground px-5 py-4 text-sm">
            <div className="min-w-0 flex-1">
              <p className="font-medium text-text">Windows 纯净桌面客户端</p>
              <p className="mt-0.5 text-xs leading-5 text-muted">
                免本地部署与密钥配置，解压双击即可直连你的 MindNook 云端账号。
              </p>
            </div>
            <a
              href={DESKTOP_DOWNLOAD_URL}
              download="MindNook-Windows-Desktop.zip"
              className="button-secondary inline-flex h-9 shrink-0 items-center gap-1.5 rounded-control px-3.5 text-xs font-medium"
            >
              <Download size={14} aria-hidden="true" />
              下载桌面端
            </a>
          </div>
        )}
      </div>
    </div>
  );
}
