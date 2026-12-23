export type StartupMode = "smart" | "last_chat" | "home";

export interface LastRouteInfo {
  path: string;
  label?: string;
  updatedAt: number;
}

export interface LastChatInfo {
  path: string;
  title?: string;
  updatedAt: number;
}

export const STARTUP_MODE_STORAGE_KEY = "mindnook.startup_mode.v1";
export const LAST_ROUTE_STORAGE_KEY = "mindnook.last_route.v1";
export const LAST_CHAT_STORAGE_KEY = "mindnook.last_chat.v1";
export const STARTUP_REDIRECT_DONE_KEY = "mindnook.startup_redirect_done.v1";

/** 智能判断阈值：2 小时内重开直达上次对话 */
export const SMART_RESUME_WINDOW_MS = 2 * 60 * 60 * 1000;

const IGNORED_PATH_PREFIXES = ["/login", "/onboarding", "/settings"];

function isValidStartupMode(value: unknown): value is StartupMode {
  return value === "smart" || value === "last_chat" || value === "home";
}

function isSafeInternalPath(path: unknown): path is string {
  return typeof path === "string" && path.startsWith("/") && !path.startsWith("//");
}

function isChatPath(pathname: string): boolean {
  return pathname === "/chat" || pathname.startsWith("/chat/");
}

function isIgnoredPath(pathname: string): boolean {
  if (!pathname || pathname === "/") return true;
  return IGNORED_PATH_PREFIXES.some(
    (prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`),
  );
}

export function getStartupMode(): StartupMode {
  try {
    const raw = localStorage.getItem(STARTUP_MODE_STORAGE_KEY);
    return isValidStartupMode(raw) ? raw : "smart";
  } catch {
    return "smart";
  }
}

export function setStartupMode(mode: StartupMode): void {
  try {
    localStorage.setItem(STARTUP_MODE_STORAGE_KEY, mode);
  } catch {
    // ignore storage errors
  }
}

export function getLastChatInfo(): LastChatInfo | null {
  try {
    const raw = localStorage.getItem(LAST_CHAT_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<LastChatInfo> | null;
    if (
      !parsed
      || !isSafeInternalPath(parsed.path)
      || !isChatPath(parsed.path.split("?")[0] ?? "")
      || typeof parsed.updatedAt !== "number"
      || !Number.isFinite(parsed.updatedAt)
    ) {
      return null;
    }
    return {
      path: parsed.path,
      title: typeof parsed.title === "string" ? parsed.title : undefined,
      updatedAt: parsed.updatedAt,
    };
  } catch {
    return null;
  }
}

export function clearLastChatIfInvalid(): void {
  try {
    const raw = localStorage.getItem(LAST_CHAT_STORAGE_KEY);
    if (!raw) return;
    if (!getLastChatInfo()) {
      localStorage.removeItem(LAST_CHAT_STORAGE_KEY);
    }
  } catch {
    // ignore storage errors
  }
}

export function markStartupRedirectDone(): void {
  try {
    sessionStorage.setItem(STARTUP_REDIRECT_DONE_KEY, "1");
  } catch {
    // ignore storage errors
  }
}

export function recordRouteVisit(pathname: string, search = "", label?: string): void {
  if (!isSafeInternalPath(pathname) || isIgnoredPath(pathname)) return;
  markStartupRedirectDone();
  const fullPath = `${pathname}${search}`;
  const now = Date.now();
  try {
    const routeInfo: LastRouteInfo = { path: fullPath, label, updatedAt: now };
    localStorage.setItem(LAST_ROUTE_STORAGE_KEY, JSON.stringify(routeInfo));
    if (isChatPath(pathname)) {
      const chatInfo: LastChatInfo = { path: fullPath, title: label, updatedAt: now };
      localStorage.setItem(LAST_CHAT_STORAGE_KEY, JSON.stringify(chatInfo));
    }
  } catch {
    // ignore storage errors
  }
}

export function resolveStartupRedirectTarget(): string | null {
  try {
    if (sessionStorage.getItem(STARTUP_REDIRECT_DONE_KEY) === "1") {
      return null;
    }
    sessionStorage.setItem(STARTUP_REDIRECT_DONE_KEY, "1");
  } catch {
    return null;
  }

  clearLastChatIfInvalid();
  const mode = getStartupMode();
  if (mode === "home") return null;

  const lastChat = getLastChatInfo();
  if (!lastChat) return null;

  if (mode === "last_chat") {
    return lastChat.path;
  }

  if (Date.now() - lastChat.updatedAt <= SMART_RESUME_WINDOW_MS) {
    return lastChat.path;
  }
  return null;
}
