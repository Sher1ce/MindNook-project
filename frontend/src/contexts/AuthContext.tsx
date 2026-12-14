import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { api, onUnauthorized } from "../api/client";
import type { AuthQuota, AuthStatus, AuthUser } from "../api/types";

interface AuthStore {
  loading: boolean;
  statusError: string;
  authEnabled: boolean;
  authenticated: boolean;
  user: AuthUser | null;
  quota: AuthQuota | null;
  isAdmin: boolean;
  refresh: () => Promise<void>;
  setFromSession: (status: AuthStatus) => void;
  updateUser: (user: AuthUser) => void;
  logout: () => Promise<void>;
}

const FALLBACK_AUTH: AuthStore = {
  loading: false,
  statusError: "",
  authEnabled: false,
  authenticated: false,
  user: null,
  quota: null,
  isAdmin: true,
  refresh: async () => undefined,
  setFromSession: () => undefined,
  updateUser: () => undefined,
  logout: async () => undefined,
};

const AuthContext = createContext<AuthStore | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [loading, setLoading] = useState(true);
  const [statusError, setStatusError] = useState("");
  const [status, setStatus] = useState<AuthStatus>({
    auth_enabled: false,
    authenticated: false,
    user: null,
    quota: null,
  });

  const refresh = useCallback(async () => {
    setLoading(true);
    setStatusError("");
    try {
      const next = await api.authStatus();
      setStatus(next);
    } catch (error) {
      setStatusError(error instanceof Error ? error.message : "无法检查登录状态");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  useEffect(() => {
    return onUnauthorized(() => {
      setStatus((prev) =>
        prev.auth_enabled && prev.authenticated
          ? { ...prev, authenticated: false, user: null, quota: null }
          : prev,
      );
    });
  }, []);

  const setFromSession = useCallback((next: AuthStatus) => {
    setStatusError("");
    setStatus(next);
    setLoading(false);
  }, []);

  const updateUser = useCallback((nextUser: AuthUser) => {
    setStatus((prev) => ({ ...prev, user: nextUser }));
  }, []);

  const logout = useCallback(async () => {
    try {
      await api.authLogout();
    } finally {
      setStatus((prev) => ({
        auth_enabled: prev.auth_enabled,
        authenticated: false,
        user: null,
        quota: null,
      }));
    }
  }, []);

  const value = useMemo<AuthStore>(() => {
    const authEnabled = status.auth_enabled;
    const authenticated = status.authenticated;
    const user = status.user;
    return {
      loading,
      statusError,
      authEnabled,
      authenticated,
      user,
      quota: status.quota,
      isAdmin: !authEnabled || user?.role === "admin",
      refresh,
      setFromSession,
      updateUser,
      logout,
    };
  }, [loading, statusError, status, refresh, setFromSession, updateUser, logout]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthStore {
  return useContext(AuthContext) ?? FALLBACK_AUTH;
}
