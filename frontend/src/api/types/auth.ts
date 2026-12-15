// 共享类型：auth 域。统一由 ../types（barrel）对外导出，勿直接引用本文件。
export type UserRole = "admin" | "member";

export interface AuthUser {
  user_id: string;
  username: string;
  display_name: string;
  avatar_url?: string | null;
  role: UserRole;
  is_active: boolean;
  created_at: string;
  last_login_at: string | null;
}

export interface AuthQuota {
  daily_chat_used: number;
  daily_chat_limit: number | null;
  daily_web_used: number;
  daily_web_limit: number | null;
}

export interface AuthStatus {
  auth_enabled: boolean;
  authenticated: boolean;
  user: AuthUser | null;
  quota: AuthQuota | null;
}

export interface AuthInvite {
  code: string;
  label: string;
  max_uses: number;
  used_count: number;
  expires_at: string | null;
  created_by: string;
  is_active: boolean;
  created_at: string;
}

export interface AuthInviteCreateIn {
  code?: string | null;
  label?: string;
  max_uses?: number;
  expires_at?: string | null;
}

export interface AuthInvitePatchIn {
  expires_at?: string | null;
  max_uses?: number;
  is_active?: boolean;
}

export interface AuthAccountItem extends AuthUser {
  daily_chat_limit: number | null;
  daily_web_limit: number | null;
}

export interface AuthUserPatchIn {
  display_name?: string;
  role?: UserRole;
  is_active?: boolean;
  daily_chat_limit?: number | null;
  daily_web_limit?: number | null;
  new_password?: string;
}

export interface AdminOverviewTotals {
  users: number;
  active_users: number;
  invites_active: number;
  documents: number;
  chat_sessions: number;
  chat_messages: number;
  knowledge_points: number;
  db_bytes: number;
  uploads_bytes: number;
}

export interface AdminOverviewUser extends AuthUser, AuthQuota {
  documents_count: number;
  sessions_count: number;
  messages_count: number;
  knowledge_points_count: number;
}

export interface AdminOverview {
  totals: AdminOverviewTotals;
  users: AdminOverviewUser[];
}
