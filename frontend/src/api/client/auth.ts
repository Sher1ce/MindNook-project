// API 客户端：auth 域。由 ../client（barrel）统一导出，勿从页面直接引用本文件。
import type {
  AdminOverview,
  AuthAccountItem,
  AuthInvite,
  AuthInviteCreateIn,
  AuthInvitePatchIn,
  AuthStatus,
  AuthUser,
  AuthUserPatchIn,
} from "../types";
import { id, json, remove, request } from "./core";

export const authApi = {
  authStatus: () => request<AuthStatus>("/auth/status"),
  authLogin: (body: { username: string; password: string }) =>
    request<AuthStatus>("/auth/login", json("POST", body)),
  authRegister: (body: { username: string; password: string; invite_code: string; display_name?: string }) =>
    request<AuthStatus>("/auth/register", json("POST", body)),
  authLogout: () => request<{ ok: boolean }>("/auth/logout", json("POST")),
  authChangePassword: (body: { old_password: string; new_password: string }) =>
    request<{ ok: boolean }>("/auth/password", json("POST", body)),
  authUploadAvatar: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<AuthUser>("/auth/avatar", { method: "POST", body: form });
  },
  authDeleteAvatar: () => request<AuthUser>("/auth/avatar", { method: "DELETE" }),
  authUpdateProfile: (body: { username?: string; display_name?: string }) =>
    request<AuthUser>("/auth/profile", json("PATCH", body)),
  authAdminOverview: () => request<AdminOverview>("/auth/admin/overview"),
  authListInvites: () => request<AuthInvite[]>("/auth/invites"),
  authCreateInvite: (body: AuthInviteCreateIn) =>
    request<AuthInvite>("/auth/invites", json("POST", body)),
  authUpdateInvite: (code: string, body: AuthInvitePatchIn) =>
    request<AuthInvite>(`/auth/invites/${id(code)}`, json("PATCH", body)),
  authRevokeInvite: (code: string) => remove(`/auth/invites/${id(code)}`),
  authListUsers: () => request<AuthAccountItem[]>("/auth/users"),
  authUpdateUser: (userId: string, body: AuthUserPatchIn) =>
    request<AuthAccountItem>(`/auth/users/${id(userId)}`, json("PATCH", body)),
  authDeleteUser: (userId: string) => remove(`/auth/users/${id(userId)}`),
};
