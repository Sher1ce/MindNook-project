import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  ArrowLeft,
  Bell,
  ChevronRight,
  Cpu,
  Database,
  Gauge,
  Globe,
  GraduationCap,
  LayoutDashboard,
  MessageSquare,
  Palette,
  Quote,
  Search,
  ShieldCheck,
  Ticket,
  User,
  Users,
  X,
} from "lucide-react";
import { motion, MotionConfig, useReducedMotion } from "motion/react";
import { useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { AccountSecurityPanel } from "../components/AccountSecurityPanel";
import { AdminCloudPanel } from "../components/AdminCloudPanel";
import { DataManagementPanel } from "../components/DataManagementPanel";
import { LearnerProfilePanel } from "../components/LearnerProfilePanel";
import { LLMConfigPanel } from "../components/LLMConfigPanel";
import { Skeleton } from "../components/Skeleton";
import { useToast } from "../components/Toast";
import {
  AssistantSettingsSection,
  QuotePreferencesPanel,
  ServiceStatusSection,
  SkinPicker,
  StartupModePicker,
} from "../components/settings/PersonalSettingsSections";
import {
  buildSettingsSections,
  isAdminTab,
  type SettingsGroupId,
  type SettingsSectionItem,
  type SettingsTab,
} from "../components/settings/settingsSections";
import { useAuth } from "../contexts/AuthContext";

const SECTION_ICONS: Record<SettingsTab, typeof User> = {
  account: User,
  security: ShieldCheck,
  quota: Gauge,
  appearance: Palette,
  quotes: Quote,
  llm: Cpu,
  vision: Globe,
  learning: GraduationCap,
  assistant: Bell,
  data: Database,
  status: Activity,
  overview: LayoutDashboard,
  members: Users,
  invites: Ticket,
  feedback: MessageSquare,
};

const GROUP_ORDER: SettingsGroupId[] = ["account", "experience", "models", "learning", "admin"];

function readWorkspaceReturnPath(state: unknown): string {
  const fromState =
    typeof state === "object" && state !== null && "from" in state
      ? String((state as { from?: unknown }).from ?? "")
      : "";
  if (fromState.startsWith("/") && !fromState.startsWith("//") && !fromState.startsWith("/settings")) {
    return fromState;
  }
  const bg =
    typeof state === "object" && state !== null && "backgroundLocation" in state
      ? (state as { backgroundLocation?: { pathname?: string; search?: string } }).backgroundLocation
      : undefined;
  if (bg?.pathname && bg.pathname.startsWith("/") && !bg.pathname.startsWith("/settings")) {
    return `${bg.pathname}${bg.search ?? ""}`;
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
  const navigate = useNavigate();
  const reduceMotion = useReducedMotion();
  const searchInputRef = useRef<HTMLInputElement>(null);
  const { loading: authLoading, authEnabled, isAdmin, refresh } = useAuth();
  const [searchParams, setSearchParams] = useSearchParams();
  const [query, setQuery] = useState("");
  const returnPath = useMemo(() => readWorkspaceReturnPath(location.state), [location.state]);
  const [mobile, setMobile] = useState(() =>
    typeof window !== "undefined" && window.matchMedia("(max-width: 767px)").matches,
  );

  useEffect(() => {
    const media = window.matchMedia("(max-width: 767px)");
    const sync = () => setMobile(media.matches);
    sync();
    media.addEventListener("change", sync);
    return () => media.removeEventListener("change", sync);
  }, []);

  const canManageSite = authEnabled && isAdmin;
  const defaultTab: SettingsTab = authEnabled ? "account" : "llm";

  const sections = useMemo(
    () => buildSettingsSections({ authEnabled, isAdmin }),
    [authEnabled, isAdmin],
  );

  const rawParam = searchParams.get("tab");
  const normalizedParam = rawParam === "cloud-admin" ? "overview" : rawParam;
  const matchedSection = normalizedParam
    ? sections.find((item) => item.id === normalizedParam) ?? null
    : null;

  useEffect(() => {
    if (authLoading) return;
    if (rawParam && !matchedSection) {
      setSearchParams({}, { replace: true, state: location.state });
    }
  }, [authLoading, location.state, matchedSection, rawParam, setSearchParams]);

  const activeSection: SettingsTab = matchedSection?.id ?? defaultTab;
  const activeItem = sections.find((item) => item.id === activeSection) ?? sections[0];
  const showMobileList = mobile && !matchedSection;

  const closeSettings = useCallback(() => {
    navigate(returnPath, { replace: true });
  }, [navigate, returnPath]);

  const selectSection = useCallback(
    (id: SettingsTab) => {
      setSearchParams({ tab: id }, { state: location.state });
    },
    [location.state, setSearchParams],
  );

  const backToDirectory = useCallback(() => {
    setSearchParams({}, { state: location.state });
  }, [location.state, setSearchParams]);

  const handleAdminForbidden = useCallback(() => {
    setSearchParams({}, { replace: true, state: location.state });
    toast("站点管理权限已变更，已返回个人设置。", "error");
    void refresh();
  }, [location.state, refresh, setSearchParams, toast]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.isComposing) return;
      if (event.key === "Escape") {
        if (query) {
          event.preventDefault();
          setQuery("");
          return;
        }
        event.preventDefault();
        closeSettings();
        return;
      }
      if (event.key === "/" && !event.ctrlKey && !event.metaKey && !event.altKey) {
        const target = event.target;
        if (target instanceof Element && target.closest("input, textarea, select, [contenteditable]")) return;
        event.preventDefault();
        searchInputRef.current?.focus();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [closeSettings, query]);

  const filteredSections = useMemo(() => {
    const needle = query.trim().toLowerCase();
    if (!needle) return sections;
    return sections.filter(
      (item) =>
        item.label.toLowerCase().includes(needle)
        || item.desc.toLowerCase().includes(needle)
        || item.keywords.toLowerCase().includes(needle),
    );
  }, [query, sections]);

  const groupedSections = useMemo(() => {
    return GROUP_ORDER.map((groupId) => {
      const items = filteredSections.filter((item) => item.group === groupId);
      return items.length > 0 ? { groupId, label: items[0].groupLabel, items } : null;
    }).filter((group): group is { groupId: SettingsGroupId; label: string; items: SettingsSectionItem[] } => Boolean(group));
  }, [filteredSections]);

  const navContent = (
    <div className="flex h-full flex-col">
      <div className="border-b border-line p-3">
        <div className="flex h-9 items-center gap-2 rounded-control border border-line bg-ground px-2.5 focus-within:border-accent">
          <Search size={14} className="shrink-0 text-muted" aria-hidden="true" />
          <input
            ref={searchInputRef}
            type="search"
            name="settings-filter"
            autoComplete="off"
            spellCheck={false}
            readOnly
            onFocus={(event) => {
              event.currentTarget.readOnly = false;
            }}
            data-lpignore="true"
            data-1p-ignore="true"
            data-bwignore="true"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="搜索设置…"
            aria-label="搜索设置"
            className="min-w-0 flex-1 !border-0 !bg-transparent !p-0 text-xs text-text placeholder:text-muted !shadow-none focus:!outline-none"
          />
          {!query && (
            <kbd className="shrink-0 rounded border border-line bg-surface px-1.5 py-0.5 text-[10px] leading-none text-muted">
              /
            </kbd>
          )}
        </div>
      </div>

      <nav aria-label="设置分类" className="flex-1 space-y-4 overflow-y-auto p-2.5">
        {groupedSections.length === 0 ? (
          <p className="px-2 py-4 text-center text-xs text-muted">没有匹配的设置项</p>
        ) : (
          groupedSections.map((group) => (
            <div key={group.groupId}>
              <div className="mb-1 px-2.5 text-[11px] font-semibold tracking-wide text-muted">
                {group.label}
              </div>
              <div className="space-y-0.5">
                {group.items.map((item) => {
                  const Icon = SECTION_ICONS[item.id];
                  const active = !showMobileList && activeSection === item.id;
                  return (
                    <button
                      key={item.id}
                      type="button"
                      aria-current={active ? "page" : undefined}
                      onClick={() => selectSection(item.id)}
                      className={`flex min-h-10 w-full items-center justify-between gap-2.5 rounded-row px-2.5 py-1.5 text-left text-[13px] transition-colors ${
                        active
                          ? "bg-accent-soft font-semibold text-accent-soft-ink"
                          : "text-muted hover:bg-surface hover:text-text"
                      }`}
                    >
                      <span className="flex min-w-0 items-center gap-2.5">
                        <Icon size={15} className={`shrink-0 ${active ? "text-accent" : "text-muted"}`} aria-hidden="true" />
                        <span className="truncate">{item.label}</span>
                      </span>
                      {mobile && <ChevronRight size={15} className="shrink-0 text-muted" aria-hidden="true" />}
                    </button>
                  );
                })}
              </div>
            </div>
          ))
        )}
      </nav>
    </div>
  );

  return (
    <MotionConfig reducedMotion="user">
      <div
        role="dialog"
        aria-modal="true"
        aria-label="设置"
        className="fixed inset-x-0 bottom-0 top-[var(--desktop-titlebar-height)] z-50 flex items-end justify-center bg-text/30 p-0 backdrop-blur-[2px] md:items-center md:p-6"
        onClick={(event) => {
          if (event.target === event.currentTarget) closeSettings();
        }}
      >
        <div className="flex h-[94dvh] w-full flex-col overflow-hidden rounded-t-panel border border-source-border bg-canvas shadow-float md:h-[min(86vh,760px)] md:max-w-[980px] md:flex-row md:rounded-panel">
          {(!mobile || showMobileList) && (
            <aside className="flex h-full w-full shrink-0 flex-col border-b border-line bg-sidebar md:w-[244px] md:border-b-0 md:border-r">
              {mobile && (
                <div className="flex h-12 shrink-0 items-center justify-between border-b border-line px-4">
                  <span className="text-sm font-semibold text-text">设置</span>
                  <button
                    type="button"
                    aria-label="关闭设置"
                    onClick={closeSettings}
                    className="grid h-8 w-8 place-items-center rounded-control text-muted hover:bg-active hover:text-text"
                  >
                    <X size={16} aria-hidden="true" />
                  </button>
                </div>
              )}
              {navContent}
            </aside>
          )}

          {(!mobile || !showMobileList) && (
            <section className="flex min-h-0 min-w-0 flex-1 flex-col bg-canvas">
              <header className="flex h-13 shrink-0 items-center justify-between gap-3 border-b border-rule px-4 py-2.5 md:px-6">
                <div className="flex min-w-0 items-center gap-2 text-sm">
                  {mobile && (
                    <button
                      type="button"
                      aria-label="返回设置目录"
                      onClick={backToDirectory}
                      className="grid h-8 w-8 shrink-0 place-items-center rounded-control text-muted hover:bg-surface hover:text-text"
                    >
                      <ArrowLeft size={16} aria-hidden="true" />
                    </button>
                  )}
                  <span className="text-muted">设置</span>
                  <span className="text-muted">/</span>
                  <span className="hidden text-muted sm:inline">{activeItem?.groupLabel}</span>
                  <span className="hidden text-muted sm:inline">/</span>
                  <span className="truncate font-semibold text-text">{activeItem?.label}</span>
                </div>
                <button
                  type="button"
                  aria-label="关闭设置"
                  onClick={closeSettings}
                  className="grid h-8 w-8 shrink-0 place-items-center rounded-control text-muted transition-colors hover:bg-surface hover:text-text"
                >
                  <X size={16} aria-hidden="true" />
                </button>
              </header>

              <div className="min-h-0 flex-1 overflow-y-auto px-4 py-5 md:px-7 md:py-6">
                {authLoading ? (
                  <Skeleton rows={4} />
                ) : (
                  <motion.div
                    key={activeSection}
                    initial={reduceMotion ? false : { opacity: 0 }}
                    animate={{ opacity: 1 }}
                    transition={{ duration: reduceMotion ? 0 : 0.12 }}
                    className={isAdminTab(activeSection) ? "max-w-4xl" : "max-w-2xl"}
                  >
                    {isAdminTab(activeSection) && canManageSite && (
                      <AdminCloudPanel
                        tab={activeSection}
                        onNavigate={(nextTab) => selectSection(nextTab)}
                        onForbidden={handleAdminForbidden}
                      />
                    )}
                    {activeSection === "account" && authEnabled && <AccountSecurityPanel section="profile" />}
                    {activeSection === "security" && authEnabled && <AccountSecurityPanel section="security" />}
                    {activeSection === "quota" && authEnabled && <AccountSecurityPanel section="quota" />}
                    {activeSection === "appearance" && (
                      <>
                        <SkinPicker includeQuotes={false} />
                        <StartupModePicker />
                      </>
                    )}
                    {activeSection === "quotes" && <QuotePreferencesPanel standalone />}
                    {activeSection === "llm" && <LLMConfigPanel section="model" />}
                    {activeSection === "vision" && <LLMConfigPanel section="extensions" />}
                    {activeSection === "learning" && <LearnerProfilePanel />}
                    {activeSection === "assistant" && <AssistantSettingsSection />}
                    {activeSection === "data" && (!authEnabled || isAdmin) && (
                      <DataManagementPanel siteScoped={authEnabled && isAdmin} />
                    )}
                    {activeSection === "status" && <ServiceStatusSection />}
                  </motion.div>
                )}
              </div>
            </section>
          )}
        </div>
      </div>
    </MotionConfig>
  );
}
