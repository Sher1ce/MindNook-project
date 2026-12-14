import { useCallback, useEffect, useMemo, useState } from "react";
import { ArrowLeft, ChevronRight } from "lucide-react";
import { motion, MotionConfig, useReducedMotion } from "motion/react";
import { Link, useLocation, useSearchParams } from "react-router-dom";
import { AccountSecurityPanel } from "../components/AccountSecurityPanel";
import { AdminCloudPanel, type AdminTab } from "../components/AdminCloudPanel";
import { DataManagementPanel } from "../components/DataManagementPanel";
import { LearnerProfilePanel } from "../components/LearnerProfilePanel";
import { LLMConfigPanel } from "../components/LLMConfigPanel";
import { PageHeader } from "../components/PageHeader";
import { Skeleton } from "../components/Skeleton";
import { useToast } from "../components/Toast";
import {
  AssistantSettingsSection,
  ServiceStatusSection,
  SkinPicker,
} from "../components/settings/PersonalSettingsSections";
import { useAuth } from "../contexts/AuthContext";

type PersonalTab = "account" | "llm" | "appearance" | "learning" | "data";
type SettingsTab = PersonalTab | AdminTab;

interface SectionItem {
  id: SettingsTab;
  label: string;
  desc: string;
  group: "personal" | "admin";
}

function isAdminTab(tab: SettingsTab): tab is AdminTab {
  return tab === "overview" || tab === "members" || tab === "invites" || tab === "feedback";
}

function readWorkspaceReturnPath(state: unknown): string {
  const fromState = typeof state === "object" && state !== null && "from" in state ? String((state as { from?: unknown }).from ?? "") : "";
  if (fromState.startsWith("/") && !fromState.startsWith("//") && !fromState.startsWith("/settings")) {
    return fromState;
  }
  try {
    const stored = sessionStorage.getItem("mindnook.last_workspace_path") ?? "";
    if (stored.startsWith("/") && !stored.startsWith("//") && !stored.startsWith("/settings")) {
      return stored;
    }
  } catch {
    // ignore storage errors
  }
  return "/";
}

export function SettingsPage() {
  const toast = useToast();
  const location = useLocation();
  const reduceMotion = useReducedMotion();
  const { loading: authLoading, authEnabled, isAdmin, refresh } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();
  const returnPath = useMemo(() => readWorkspaceReturnPath(location.state), [location.state]);
  const [mobile, setMobile] = useState(() =>
    typeof window !== "undefined" && window.matchMedia("(max-width: 767px)").matches,
  );

  useEffect(() => {
    const query = window.matchMedia("(max-width: 767px)");
    const sync = () => setMobile(query.matches);
    sync();
    query.addEventListener("change", sync);
    return () => query.removeEventListener("change", sync);
  }, []);

  const canManageSite = authEnabled && isAdmin;
  const personalDefault: PersonalTab = authEnabled ? "account" : "llm";

  const sections = useMemo<SectionItem[]>(() => {
    const list: SectionItem[] = [];
    if (authEnabled) {
      list.push({ id: "account", label: "账号与用量", desc: "登录身份、配额与密码", group: "personal" });
    }
    list.push(
      { id: "llm", label: "模型与密钥", desc: "API Key、识图与联网", group: "personal" },
      { id: "appearance", label: "外观与名言", desc: "主题皮肤与每日名言", group: "personal" },
      { id: "learning", label: "学习偏好", desc: "学习档案与主动提醒", group: "personal" },
      {
        id: "data",
        label: authEnabled && !isAdmin ? "服务状态" : "数据与状态",
        desc: authEnabled && !isAdmin ? "模型与检索运行状态" : "备份导入与服务状态",
        group: "personal",
      },
    );
    if (canManageSite) {
      list.push(
        { id: "overview", label: "概览", desc: "账号、邀请与资源摘要", group: "admin" },
        { id: "members", label: "成员", desc: "配额、角色与账号状态", group: "admin" },
        { id: "invites", label: "邀请码", desc: "查看、签发与停用", group: "admin" },
        { id: "feedback", label: "反馈", desc: "用户反馈与处理状态", group: "admin" },
      );
    }
    return list;
  }, [authEnabled, canManageSite, isAdmin]);

  const rawParam = searchParams.get("tab");
  const normalizedParam = rawParam === "cloud-admin" ? "overview" : rawParam;
  const matchedSection = normalizedParam
    ? sections.find((item) => item.id === normalizedParam) ?? null
    : null;

  useEffect(() => {
    if (authLoading) return;
    if (rawParam && !matchedSection) {
      setSearchParams({}, { replace: true });
    }
  }, [authLoading, matchedSection, rawParam, setSearchParams]);

  const activeSection: SettingsTab = matchedSection?.id ?? personalDefault;
  const activeItem = sections.find((item) => item.id === activeSection) ?? sections[0];
  const showMobileList = mobile && !matchedSection;

  const selectSection = useCallback(
    (id: SettingsTab) => {
      setSearchParams({ tab: id });
    },
    [setSearchParams],
  );

  const backToDirectory = useCallback(() => {
    setSearchParams({});
  }, [setSearchParams]);

  const handleAdminForbidden = useCallback(() => {
    setSearchParams({}, { replace: true });
    toast("站点管理权限已变更，已返回个人设置。", "error");
    void refresh();
  }, [refresh, setSearchParams, toast]);

  const personalSections = sections.filter((item) => item.group === "personal");
  const adminSections = sections.filter((item) => item.group === "admin");

  if (authLoading) {
    return (
      <MotionConfig reducedMotion="user">
        <a href="#page-main" className="skip-link">跳到主要内容</a>
        <main id="page-main" tabIndex={-1} className="min-h-dvh bg-canvas px-4 py-5 md:px-8 md:py-7">
          <div className="mx-auto w-full max-w-[1040px]">
            <PageHeader title="设置" description="正在确认账号与访问权限…" />
            <Skeleton rows={3} />
          </div>
        </main>
      </MotionConfig>
    );
  }

  const navGroups = (
    <div className="space-y-5">
      <div>
        <div className="mb-1.5 px-2 text-xs font-semibold text-muted">个人设置</div>
        <div className="space-y-1">
          {personalSections.map((item) => {
            const active = !showMobileList && activeSection === item.id;
            return (
              <button
                key={item.id}
                type="button"
                aria-current={active ? "page" : undefined}
                onClick={() => selectSection(item.id)}
                className={`flex min-h-11 w-full items-center justify-between gap-2 rounded-row border px-3 py-2 text-left transition-colors ${
                  active
                    ? "border-accent/40 bg-surface text-text"
                    : "border-transparent bg-ground text-text hover:bg-surface md:bg-transparent md:text-muted md:hover:bg-ground md:hover:text-text"
                }`}
              >
                <span className="min-w-0">
                  <span className={`block text-sm ${active ? "font-semibold text-text" : "font-medium"}`}>{item.label}</span>
                  <span className="mt-0.5 block text-xs text-muted">{item.desc}</span>
                </span>
                {mobile && <ChevronRight size={16} className="shrink-0 text-muted" aria-hidden="true" />}
              </button>
            );
          })}
        </div>
      </div>

      {adminSections.length > 0 && (
        <div className="border-t border-line pt-4">
          <div className="mb-1.5 px-2 text-xs font-semibold text-muted">站点管理</div>
          <div className="space-y-1">
            {adminSections.map((item) => {
              const active = !showMobileList && activeSection === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  aria-current={active ? "page" : undefined}
                  onClick={() => selectSection(item.id)}
                  className={`flex min-h-11 w-full items-center justify-between gap-2 rounded-row border px-3 py-2 text-left transition-colors ${
                    active
                      ? "border-accent/40 bg-surface text-text"
                      : "border-transparent bg-ground text-text hover:bg-surface md:bg-transparent md:text-muted md:hover:bg-ground md:hover:text-text"
                  }`}
                >
                  <span className="min-w-0">
                    <span className={`block text-sm ${active ? "font-semibold text-text" : "font-medium"}`}>{item.label}</span>
                    <span className="mt-0.5 block text-xs text-muted">{item.desc}</span>
                  </span>
                  {mobile && <ChevronRight size={16} className="shrink-0 text-muted" aria-hidden="true" />}
                </button>
              );
            })}
          </div>
        </div>
      )}
    </div>
  );

  return (
    <MotionConfig reducedMotion="user">
      <a href="#page-main" className="skip-link">跳到主要内容</a>
      <main id="page-main" tabIndex={-1} className="min-h-dvh bg-canvas px-4 py-5 md:px-8 md:py-7">
        <div className="mx-auto w-full max-w-[1040px]">
          <PageHeader
            title="设置"
            description={canManageSite ? "管理个人账号与偏好，或进入站点管理处理成员与邀请。" : "管理个人账号、模型密钥、外观与学习偏好。"}
            primaryAction={
              <Link
                to={returnPath}
                className="button-secondary inline-flex min-h-11 items-center gap-1.5 rounded-control px-3 text-sm font-medium sm:min-h-9"
              >
                <ArrowLeft size={16} aria-hidden="true" />
                返回工作区
              </Link>
            }
          />

          {showMobileList ? (
            <nav aria-label="设置分类" className="rounded-panel border border-line bg-ground p-3">
              {navGroups}
            </nav>
          ) : (
            <div className="grid gap-5 md:grid-cols-[204px_minmax(0,1fr)]">
              {!mobile && (
                <nav aria-label="设置分类" className="min-w-0">
                  {navGroups}
                </nav>
              )}

              <div className="min-w-0 space-y-3">
                {mobile && (
                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      onClick={backToDirectory}
                      className="button-secondary inline-flex min-h-11 items-center gap-1.5 rounded-control px-3 text-sm font-medium"
                    >
                      <ArrowLeft size={16} aria-hidden="true" />
                      返回设置目录
                    </button>
                    <span className="text-sm font-semibold text-text">
                      {activeItem?.group === "admin" ? `站点管理 · ${activeItem.label}` : activeItem?.label}
                    </span>
                  </div>
                )}

                <motion.div
                  key={activeSection}
                  initial={reduceMotion ? false : { opacity: 0 }}
                  animate={{ opacity: 1 }}
                  transition={{ duration: reduceMotion ? 0 : 0.14 }}
                  className={`min-w-0 rounded-panel border border-line bg-ground p-4 sm:p-6 ${
                    isAdminTab(activeSection) ? "max-w-4xl" : "max-w-2xl"
                  }`}
                >
                  {isAdminTab(activeSection) && canManageSite && (
                    <AdminCloudPanel
                      tab={activeSection}
                      onNavigate={(nextTab) => selectSection(nextTab)}
                      onForbidden={handleAdminForbidden}
                    />
                  )}

                  {activeSection === "account" && authEnabled && <AccountSecurityPanel />}

                  {activeSection === "llm" && <LLMConfigPanel />}

                  {activeSection === "appearance" && <SkinPicker />}

                  {activeSection === "learning" && (
                    <div className="space-y-6">
                      <LearnerProfilePanel />
                      <AssistantSettingsSection />
                    </div>
                  )}

                  {activeSection === "data" && (
                    <div className="space-y-6">
                      <ServiceStatusSection />
                      {(!authEnabled || isAdmin) && <DataManagementPanel siteScoped={authEnabled && isAdmin} />}
                    </div>
                  )}
                </motion.div>
              </div>
            </div>
          )}
        </div>
      </main>
    </MotionConfig>
  );
}
