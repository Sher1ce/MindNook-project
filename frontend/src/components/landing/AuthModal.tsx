import { useId, useLayoutEffect, useRef, useState, type FormEvent } from "react";
import { ArrowRight, Eye, EyeOff, ShieldCheck, X } from "lucide-react";
import { api } from "../../api/client";
import { useAuth } from "../../contexts/AuthContext";

export type AuthMode = "login" | "register";

type AuthModalProps = {
  initialMode: AuthMode;
  onClose: () => void;
};

function AuthCard({
  initialMode,
  onClose,
  titleId,
}: {
  initialMode: AuthMode;
  onClose?: () => void;
  titleId: string;
}) {
  const { setFromSession } = useAuth();
  const id = useId();
  const [mode, setMode] = useState(initialMode);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [inviteCode, setInviteCode] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [invalidField, setInvalidField] = useState<"invite" | "username" | "password" | "confirm" | null>(null);
  const isRegister = mode === "register";
  const Heading = onClose ? "h2" : "h1";

  function switchMode(next: AuthMode) {
    if (next === mode) return;
    setMode(next);
    setError("");
    setInvalidField(null);
    setShowPassword(false);
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy) return;
    setError("");
    setInvalidField(null);
    const cleanUser = username.trim();
    const cleanInvite = inviteCode.trim();
    if (!cleanUser) { setInvalidField("username"); return setError("请输入用户名"); }
    if (!password) { setInvalidField("password"); return setError("请输入密码"); }
    if (isRegister) {
      if (!cleanInvite) { setInvalidField("invite"); return setError("请输入邀请码"); }
      if (!/^[a-z0-9_-]{3,32}$/i.test(cleanUser)) { setInvalidField("username"); return setError("用户名须为 3–32 位字母、数字、下划线或连字符"); }
      if (Array.from(password).length < 8) { setInvalidField("password"); return setError("密码长度至少为 8 位"); }
      if (password !== confirmation) { setInvalidField("confirm"); return setError("两次输入的密码不一致"); }
    }

    setBusy(true);
    try {
      const session = isRegister
        ? await api.authRegister({
          username: cleanUser,
          password,
          invite_code: cleanInvite,
          display_name: displayName.trim(),
        })
        : await api.authLogin({ username: cleanUser, password });
      setFromSession(session);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "操作失败，请稍后重试");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="landing-auth-card">
      <header className="landing-auth-header">
        <div className="landing-brand">
          <img src="/icon.svg" alt="" width={32} height={32} />
          <span>MindNook Harness</span>
        </div>
        {onClose && (
          <button type="button" className="landing-icon-button" aria-label="关闭登录窗口" onClick={onClose}>
            <X size={20} aria-hidden="true" />
          </button>
        )}
      </header>
      <Heading id={titleId}>{isRegister ? "加入 MindNook Harness" : "欢迎回来"}</Heading>
      <p className="landing-auth-subtitle">
        {isRegister ? "凭内测邀请码创建独立学习空间。" : "登录你的 MindNook Harness 账号，继续上次的学习。"}
      </p>
      <div className="landing-auth-modes" role="group" aria-label="账号操作">
        <button type="button" aria-pressed={!isRegister} disabled={busy} onClick={() => switchMode("login")}>登录</button>
        <button type="button" aria-pressed={isRegister} disabled={busy} onClick={() => switchMode("register")}>邀请码注册</button>
      </div>
      <form onSubmit={(event) => void submit(event)} aria-busy={busy}>
        <fieldset disabled={busy} className="landing-auth-fields">
          <legend className="sr-only">{isRegister ? "注册资料" : "登录凭据"}</legend>
          {isRegister && (
            <label htmlFor={`${id}-invite`}>内测邀请码
              <input
                id={`${id}-invite`}
                autoComplete="off"
                autoCapitalize="none"
                spellCheck={false}
                value={inviteCode}
                aria-invalid={invalidField === "invite" || undefined}
                onChange={(event) => {
                  setInviteCode(event.target.value);
                  if (invalidField === "invite") setInvalidField(null);
                }}
                placeholder="管理员发放的邀请码"
              />
            </label>
          )}
          <label htmlFor={`${id}-username`}>用户名
            <input
              id={`${id}-username`}
              name="username"
              autoComplete="username"
              autoCapitalize="none"
              spellCheck={false}
              value={username}
              aria-invalid={invalidField === "username" || undefined}
              onChange={(event) => {
                setUsername(event.target.value);
                if (invalidField === "username") setInvalidField(null);
              }}
              placeholder={isRegister ? "3–32 位字母、数字、下划线或连字符" : "请输入用户名"}
            />
          </label>
          {isRegister && (
            <label htmlFor={`${id}-display`}>显示昵称（选填）
              <input
                id={`${id}-display`}
                autoComplete="nickname"
                value={displayName}
                onChange={(event) => setDisplayName(event.target.value)}
                placeholder="默认同用户名"
              />
            </label>
          )}
          <div className="landing-auth-field">
            <label htmlFor={`${id}-password`}>密码</label>
            <div className="landing-password-field">
              <input
                id={`${id}-password`}
                name="password"
                type={showPassword ? "text" : "password"}
                autoComplete={isRegister ? "new-password" : "current-password"}
                value={password}
                aria-invalid={invalidField === "password" || undefined}
                onChange={(event) => {
                  setPassword(event.target.value);
                  if (invalidField === "password") setInvalidField(null);
                }}
                placeholder={isRegister ? "至少 8 位字符" : "请输入密码"}
              />
              <button
                type="button"
                className="landing-icon-button"
                aria-label={showPassword ? "隐藏密码" : "显示密码"}
                onClick={() => setShowPassword(!showPassword)}
              >
                {showPassword ? <EyeOff size={17} aria-hidden="true" /> : <Eye size={17} aria-hidden="true" />}
              </button>
            </div>
          </div>
          {isRegister && (
            <label htmlFor={`${id}-confirm`}>确认密码
              <input
                id={`${id}-confirm`}
                type={showPassword ? "text" : "password"}
                autoComplete="new-password"
                value={confirmation}
                aria-invalid={invalidField === "confirm" || undefined}
                onChange={(event) => {
                  setConfirmation(event.target.value);
                  if (invalidField === "confirm") setInvalidField(null);
                }}
                placeholder="再次输入密码"
              />
            </label>
          )}
        </fieldset>
        {error && <p className="landing-auth-error" role="alert">{error}</p>}
        <button type="submit" className="landing-button landing-button-primary landing-auth-submit" disabled={busy}>
          {busy ? "正在处理…" : isRegister ? "注册并登录" : "登录进入 MindNook"}
          {!busy && <ArrowRight size={17} aria-hidden="true" />}
        </button>
      </form>
      <p className="landing-auth-privacy"><ShieldCheck size={17} aria-hidden="true" /> 个人资料、对话与笔记按账号隔离</p>
    </div>
  );
}

export function DesktopAuth() {
  const titleId = useId();
  return <AuthCard initialMode="login" titleId={titleId} />;
}

export function AuthModal({ initialMode, onClose }: AuthModalProps) {
  const dialog = useRef<HTMLDialogElement>(null);
  const titleId = useId();

  useLayoutEffect(() => {
    const element = dialog.current;
    const previousFocus = document.activeElement;
    if (!element) return;
    element.showModal();
    if (typeof window !== "undefined" && window.matchMedia("(pointer: fine)").matches) {
      element.querySelector<HTMLInputElement>("input")?.focus();
    }
    return () => {
      element.close();
      if (previousFocus instanceof HTMLElement && previousFocus.isConnected) previousFocus.focus();
    };
  }, []);

  return (
    <dialog
      ref={dialog}
      className="landing-auth-dialog"
      role="dialog"
      aria-modal="true"
      aria-labelledby={titleId}
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
    >
      <AuthCard initialMode={initialMode} onClose={onClose} titleId={titleId} />
    </dialog>
  );
}
