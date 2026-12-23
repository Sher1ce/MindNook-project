import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { api, ApiError } from "../api/client";
import type { HomePayload, TodayIntentUpdate } from "../api/types";
import { useAuth } from "../contexts/AuthContext";
import { Skeleton } from "../components/Skeleton";
import { SubjectModal } from "../components/SubjectModal";
import { useToast } from "../components/Toast";
import { useQuickAskRegister } from "../components/quickAsk/QuickAskContext";
import { HomeToolsGrid } from "../components/home/HomeToolsGrid";
import { PrimaryRecommendationCard } from "../components/home/PrimaryRecommendationCard";
import { ProfileSummaryCard } from "../components/home/ProfileSummaryCard";
import { TodayGreetingBar } from "../components/home/TodayGreetingBar";
import { TodaySubjectsSection } from "../components/home/TodaySubjectsSection";
import { buildFallbackHomePayload } from "../components/home/homeFallback";
import { CourseDraftBanner, notifyCourseDraftsChanged } from "../components/courses/CourseDraftBanner";
import { readLocalOnboardingResolved } from "../components/onboarding/onboardingOptions";
import { getLastChatInfo } from "../utils/startupResume";

function isUnavailableEndpoint(error: unknown): boolean {
  return error instanceof ApiError && [404, 405, 501].includes(error.status);
}

/** 「今天学什么」个性化新首页（/）：4 层摊开式紧凑桌面工作台。 */
export function HomePage() {
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const toast = useToast();
  const { authEnabled, authenticated } = useAuth();
  useQuickAskRegister(null);

  const initialSubjectId = searchParams.get("subject_id");
  const [home, setHome] = useState<HomePayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(false);
  const [activeSubjectId, setActiveSubjectId] = useState<string | null>(initialSubjectId);
  const [altIndex, setAltIndex] = useState(0);
  const [switchingAlt, setSwitchingAlt] = useState(false);
  const [savingIntent, setSavingIntent] = useState(false);
  const [switchingExamPolicy, setSwitchingExamPolicy] = useState(false);
  const [creatingSubject, setCreatingSubject] = useState(false);
  const [lastChat] = useState(() => getLastChatInfo());
  const requestSeq = useRef(0);

  const fetchHome = useCallback(async (subjectId: string | null, alternativeIndex: number, silent = false) => {
    const seq = ++requestSeq.current;
    if (!silent) setLoading(true);
    setLoadError(false);
    try {
      const payload = await api.getHome({
        subject_id: subjectId,
        alternative_index: alternativeIndex,
      });
      if (seq !== requestSeq.current) return;

      const canOnboard = !authEnabled || authenticated;
      if (canOnboard && payload.onboarding_status === "pending" && !readLocalOnboardingResolved()) {
        navigate("/onboarding", { replace: true });
        return;
      }
      setHome(payload);
      if (subjectId === null && payload.today_intent.subject_id) {
        setActiveSubjectId(payload.today_intent.subject_id);
      }
    } catch (error) {
      if (seq !== requestSeq.current) return;
      if (isUnavailableEndpoint(error)) {
        const fallback = await buildFallbackHomePayload(subjectId, alternativeIndex);
        if (seq !== requestSeq.current) return;
        setHome(fallback);
      } else {
        setLoadError(true);
        if (!home) {
          const fallback = await buildFallbackHomePayload(subjectId, alternativeIndex).catch(() => null);
          if (seq === requestSeq.current && fallback) setHome(fallback);
        }
      }
    } finally {
      if (seq === requestSeq.current) {
        setLoading(false);
        setSwitchingAlt(false);
      }
    }
  }, [authEnabled, authenticated, navigate, home]);

  useEffect(() => {
    void fetchHome(initialSubjectId, 0, false);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const cursor = home?.automation?.event_cursor;
  const [starting, setStarting] = useState<string | null>(null);
  useEffect(() => {
    if (cursor === undefined) return;
    let refresh: ReturnType<typeof setTimeout> | undefined;
    const stop = api.subscribeAutomationEvents({
      after: cursor,
      onEvent: () => {
        if (refresh !== undefined) return;
        refresh = setTimeout(() => {
          refresh = undefined;
          notifyCourseDraftsChanged();
          window.dispatchEvent(new CustomEvent("mindnook:auto-drafts-changed"));
          void fetchHome(activeSubjectId, altIndex, true);
        }, 100);
      },
    });
    return () => { clearTimeout(refresh); stop(); };
  }, [activeSubjectId, altIndex, fetchHome, cursor]);

  async function startRetest(taskId: string) {
    if (starting) return;
    setStarting(taskId);
    try {
      const result = await api.startRetest(taskId);
      if (!result.review_item_id) throw new Error("复测题暂不可用");
      navigate(`/review?item=${encodeURIComponent(result.review_item_id)}`);
    } catch (error) {
      toast(error);
    } finally {
      setStarting(null);
    }
  }

  async function handleSwitchToNormalPolicy() {
    if (switchingExamPolicy) return;
    setSwitchingExamPolicy(true);
    const targetSubjectId = home?.automation?.exam_sprint?.subject_id;
    try {
      if (targetSubjectId) {
        await api.updateSubjectExamPolicy(targetSubjectId, { mode: "normal" });
      } else {
        // Only update ranking. The effective exam goal can mask the stored goal.
        await api.updateTodayIntent({ ranking_mode: "normal" });
      }
      await fetchHome(activeSubjectId, 0, true);
      toast("已切回常规学习排序", "success");
    } catch (error) {
      toast(error);
    } finally {
      setSwitchingExamPolicy(false);
    }
  }

  async function handleSaveIntent(patch: TodayIntentUpdate) {
    setSavingIntent(true);
    const nextSubjectId = patch.subject_id !== undefined ? patch.subject_id : activeSubjectId;
    try {
      const updated = await api.updateTodayIntent(patch);
      setActiveSubjectId(updated.subject_id ?? null);
      setAltIndex(0);
      setHome((prev) => (prev ? { ...prev, today_intent: updated } : prev));
      await fetchHome(updated.subject_id ?? null, 0, true);
      toast("已更新今日学习意愿", "success");
    } catch (error) {
      if (isUnavailableEndpoint(error)) {
        setActiveSubjectId(nextSubjectId ?? null);
        setAltIndex(0);
        setHome((prev) => (
          prev
            ? {
                ...prev,
                today_intent: {
                  ...prev.today_intent,
                  subject_id: nextSubjectId ?? null,
                  goal: patch.goal !== undefined ? patch.goal : prev.today_intent.goal,
                  daily_budget_minutes: patch.daily_budget_minutes ?? prev.today_intent.daily_budget_minutes,
                },
              }
            : prev
        ));
        await fetchHome(nextSubjectId ?? null, 0, true);
      } else {
        toast(error);
      }
    } finally {
      setSavingIntent(false);
    }
  }

  function handleSelectSubject(subjectId: string | null) {
    setActiveSubjectId(subjectId);
    setAltIndex(0);
    if (subjectId) {
      setSearchParams({ subject_id: subjectId }, { replace: true });
    } else {
      setSearchParams({}, { replace: true });
    }
    void handleSaveIntent({
      subject_id: subjectId,
      daily_budget_minutes: home?.today_intent.daily_budget_minutes ?? 30,
      goal: home?.today_intent.goal ?? null,
    });
  }

  function handleSwitchAlternative() {
    const total = home?.recommendation?.alternatives_total ?? 3;
    const nextIdx = total > 1 ? (altIndex + 1) % total : altIndex + 1;
    setAltIndex(nextIdx);
    setSwitchingAlt(true);
    void fetchHome(activeSubjectId, nextIdx, true);
  }

  if (loading && !home) {
    return (
      <div className="space-y-5">
        <div className="flex items-center justify-between border-b border-line pb-4">
          <Skeleton className="h-8 w-56" />
          <Skeleton className="h-8 w-40 rounded-full" />
        </div>
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
          <Skeleton className="h-52 rounded-panel lg:col-span-2" />
          <Skeleton className="h-52 rounded-panel lg:col-span-1" />
        </div>
        <div className="grid grid-cols-1 gap-3.5 md:grid-cols-3">
          <Skeleton className="h-32 rounded-panel" />
          <Skeleton className="h-32 rounded-panel" />
          <Skeleton className="h-32 rounded-panel" />
        </div>
        <Skeleton className="h-28 rounded-panel" />
      </div>
    );
  }

  if (!home) {
    return (
      <div className="rounded-panel border border-line bg-ground p-6 text-center">
        <p className="text-[14px] text-text">暂时无法加载今日学习首页</p>
        <button
          type="button"
          onClick={() => void fetchHome(activeSubjectId, altIndex, false)}
          className="button-primary mt-3 inline-flex h-9 items-center rounded-control px-4 text-[13px] font-medium"
        >
          重新加载
        </button>
      </div>
    );
  }

  const activeSubject = home.subjects.find((item) => item.id === activeSubjectId) ?? null;
  const examSprint = home.automation?.exam_sprint ?? null;
  return (
    <div className="mn-page-enter space-y-6">
      <CourseDraftBanner
        initialDrafts={home.automation?.course_drafts}
        subjectId={activeSubjectId}
      />

      {home.automation?.due_retests?.map((task, index) => (
        <button key={task.id} disabled={Boolean(starting)} onClick={() => void startRetest(task.id)}
          className="mn-press mn-card-lift block rounded-row border border-line bg-surface px-4 py-3 text-sm text-accent">
          {starting === task.id ? "正在准备新题…" : `24 小时复测 · 第 ${index + 1} 题已到期，开始独立作答`}
        </button>
      ))}

      {loadError && (
        <div
          role="alert"
          className="flex items-center justify-between gap-2 rounded-row border border-amber/40 bg-amber-soft/50 px-3.5 py-2 text-[12px] text-text"
        >
          <span>部分今日推荐数据同步失败，已展示可用内容。</span>
          <button
            type="button"
            onClick={() => void fetchHome(activeSubjectId, altIndex, false)}
            className="shrink-0 font-medium text-accent hover:underline"
          >
            重试
          </button>
        </div>
      )}

      {/* 1. 顶栏问候与当日意愿条 */}
      <TodayGreetingBar
        greeting={home.greeting}
        intent={home.today_intent}
        subjects={home.subjects}
        saving={savingIntent}
        onSaveIntent={handleSaveIntent}
        examSprint={examSprint}
        switchingExamPolicy={switchingExamPolicy}
        onSwitchToNormalPolicy={handleSwitchToNormalPolicy}
      />

      {lastChat && (
        <div className="-mt-3 flex items-center">
          <button
            type="button"
            onClick={() => navigate(lastChat.path)}
            className="mn-press inline-flex items-center gap-1.5 rounded-full border border-line bg-surface/80 px-3 py-1 text-xs text-muted transition-colors hover:border-control hover:text-text"
          >
            <span>继续上次对话</span>
            <span aria-hidden="true">→</span>
          </button>
        </div>
      )}

      {/* 2. 2:1 黄金焦点区：左 AI 今日首要建议卡 + 右 我的学习画像摘要卡 */}
      <div className="mn-stagger grid grid-cols-1 gap-4 lg:grid-cols-3">
        <PrimaryRecommendationCard
          recommendation={home.recommendation}
          switching={switchingAlt}
          onSwitchAlternative={handleSwitchAlternative}
        />
        <ProfileSummaryCard summary={home.profile_summary} />
      </div>

      {/* 3. 「今天想学什么？」区：学科胶囊 + 3 列均匀课程续学卡 */}
      <TodaySubjectsSection
        subjects={home.subjects}
        courses={home.courses}
        activeSubjectId={activeSubjectId}
        switchingSubject={savingIntent}
        onSelectSubject={handleSelectSubject}
        onCreateSubject={() => setCreatingSubject(true)}
      />

      {/* 4. 常用学习工具区：4×2 紧凑细线网格 */}
      <HomeToolsGrid
        toolOrder={home.tool_order}
        activeSubjectName={activeSubject?.name ?? home.today_intent.subject_name}
      />

      {creatingSubject && (
        <SubjectModal
          onClose={() => setCreatingSubject(false)}
          onSaved={() => {
            setCreatingSubject(false);
            window.dispatchEvent(new CustomEvent("mindnook:subjects-changed"));
            void fetchHome(activeSubjectId, altIndex, true);
          }}
        />
      )}
    </div>
  );
}
