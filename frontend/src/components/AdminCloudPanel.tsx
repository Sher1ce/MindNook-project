import { Shield } from "lucide-react";
import { AdminFeedbackView } from "./settings/AdminFeedbackView";
import { AdminInvitesView } from "./settings/AdminInvitesView";
import { AdminMembersView } from "./settings/AdminMembersView";
import { AdminOverviewView } from "./settings/AdminOverviewView";

export type AdminTab = "overview" | "members" | "invites" | "feedback";

interface AdminCloudPanelProps {
  tab: AdminTab;
  onNavigate: (tab: AdminTab) => void;
  onForbidden: () => void;
}

export function AdminCloudPanel({ tab, onNavigate, onForbidden }: AdminCloudPanelProps) {
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
        <Shield size={14} className="text-accent" aria-hidden="true" />
        <span>MindNook 站点管理 · 仅管理员可见，操作即时作用于全站</span>
      </div>
      {tab === "overview" && <AdminOverviewView onNavigate={onNavigate} onForbidden={onForbidden} />}
      {tab === "members" && <AdminMembersView onForbidden={onForbidden} />}
      {tab === "invites" && <AdminInvitesView onForbidden={onForbidden} />}
      {tab === "feedback" && <AdminFeedbackView onForbidden={onForbidden} />}
    </div>
  );
}
