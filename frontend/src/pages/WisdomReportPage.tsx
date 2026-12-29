import { MasteryProgress } from "../components/report/MasteryProgress";
import { useRef, useCallback, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { GraduationCap, RefreshCw } from "lucide-react";
import { api, ApiError } from "../api/client";
import type {
  OnboardingGoalType,
  ProfileAdjustmentRecord,
  ProfileCalibrationState,
  ReportKnowledgePoint,
  Subject,
  TeachingPreference,
  WisdomReportPayload,
} from "../api/types";
import { Button } from "../components/Button";
import { Skeleton } from "../components/Skeleton";
import { useToast } from "../components/Toast";
import { useQuickAskRegister } from "../components/quickAsk/QuickAskContext";
import { AntiIllusionShowcase } from "../components/report/AntiIllusionShowcase";
import {
  CognitiveRadarChart,
  type ReverseTeachingSnapshot,
} from "../components/report/CognitiveRadarChart";
import { CognitiveTimelinePanel } from "../components/report/CognitiveTimelinePanel";
import { KnowledgeStatusList } from "../components/report/KnowledgeStatusList";
import { ProfileCalibrationPanel } from "../components/report/ProfileCalibrationPanel";
import { ReportMetricsBar } from "../components/report/ReportMetricsBar";
import { ReverseTeachingModal } from "../components/report/ReverseTeachingModal";
import {
  buildFallbackCalibrationState,
  buildFallbackWisdomReport,
  writeStoredCalibration,
} from "../components/report/wisdomReportFallback";

const IMMEDIATE_NOTICE = "下一题与下一段讲解立刻生效，不影响客观错题账本";

function isUnavailable(error: unknown): boolean {
  return error instanceof ApiError && [404, 405, 501].includes(error.status);
}

/**
 * 「学习报告 & 智慧库」主页面（/report）：
 * - 顶层概览指标条（矿物四色 + tabular-nums）
 * - 左栏：5 幕认知演化时间线（含原题证据抽屉）+ 知识点状态总览
 * - 右栏：人机双向画像调节阀（手动难度/目标/偏好 + AI 自动校准一键撤销）
 */
export function WisdomReportPage() {
  const toast = useToast();
  const [searchParams, setSearchParams] = useSearchParams();
  const subjectId = searchParams.get("subject_id") ?? "";
  useQuickAskRegister(subjectId ? { subject_id: subjectId, label: "学习报告与智慧库" } : null);

  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [report, setReport] = useState<WisdomReportPayload | null>(null);
  const [calibration, setCalibration] = useState<ProfileCalibrationState | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [savingField, setSavingField] = useState<string | null>(null);
  const [undoingId, setUndoingId] = useState<string | null>(null);
  const [dismissingId, setDismissingId] = useState<string | null>(null);
  const [lastNotice, setLastNotice] = useState<string | null>(null);
  const [showReverseTeaching, setShowReverseTeaching] = useState(false);
  const [reverseSession, setReverseSession] = useState<ReverseTeachingSnapshot | null>(null);

  const latest = useRef(0);
  const loadAll = useCallback(
    async (silent = false) => {
      const request = ++latest.current;
      if (silent) setRefreshing(true);
      else setLoading(true);
      try {
        const [subjectList, reportData, calibData] = await Promise.all([
          api.listSubjects().catch(() => []),
          api.getWisdomReport(subjectId || undefined).catch(async (cause) => {
            if (isUnavailable(cause)) return buildFallbackWisdomReport(subjectId || undefined);
            return buildFallbackWisdomReport(subjectId || undefined);
          }),
          api.getProfileAdjustments().catch(async (cause) => {
            if (isUnavailable(cause)) return buildFallbackCalibrationState();
            return buildFallbackCalibrationState();
          }),
        ]);
        if (request !== latest.current) return;
        setSubjects(subjectList);
        setReport(reportData);
        setCalibration(calibData);
      } finally {
        if (request === latest.current) {
          setLoading(false);
          setRefreshing(false);
        }
      }
    },
    [subjectId],
  );

  useEffect(() => {
    void loadAll(false);
  }, [loadAll]);

  function handleSubjectChange(nextId: string) {
    const next = new URLSearchParams(searchParams);
    if (nextId) next.set("subject_id", nextId);
    else next.delete("subject_id");
    setSearchParams(next, { replace: true });
  }

  async function applyProfileChange(
    field: "difficulty_level" | "primary_goal" | "teaching_preference",
    action: "lock" | "prefer",
    value: string | number,
    updater: (prev: ProfileCalibrationState) => ProfileCalibrationState,
  ) {
    if (!calibration) return;
    setSavingField(field);
    setCalibration((prev) => (prev ? updater(prev) : prev));
    try {
      const res = await api.createProfileAdjustment({ action, field, value });
      setCalibration((prev) => {
        if (!prev) return prev;
        const next = "difficulty_level" in res ? res : updater(prev);
        writeStoredCalibration(next);
        return next;
      });
      setLastNotice(IMMEDIATE_NOTICE);
      toast(IMMEDIATE_NOTICE, "success");
    } catch (cause) {
      if (isUnavailable(cause)) {
        setCalibration((prev) => {
          if (!prev) return prev;
          const next = updater(prev);
          writeStoredCalibration(next);
          return next;
        });
        setLastNotice(IMMEDIATE_NOTICE);
        toast(IMMEDIATE_NOTICE, "success");
      } else {
        setCalibration(calibration);
        toast(cause);
      }
    } finally {
      setSavingField(null);
    }
  }

  async function handleUndoAdjustment(record: ProfileAdjustmentRecord) {
    setUndoingId(record.id);
    try {
      const res = await api.undoProfileAdjustment(record.id);
      setCalibration((prev) => {
        if (!prev) return prev;
        if ("difficulty_level" in res) return res;
        return {
          ...prev,
          adjustments: prev.adjustments.map((item) =>
            item.id === record.id ? { ...item, undone: true, can_undo: false } : item,
          ),
        };
      });
      toast("已撤销该条 AI 自动校准", "success");
    } catch (cause) {
      if (isUnavailable(cause)) {
        setCalibration((prev) =>
          prev
            ? {
                ...prev,
                adjustments: prev.adjustments.map((item) =>
                  item.id === record.id ? { ...item, undone: true, can_undo: false } : item,
                ),
              }
            : prev,
        );
        toast("已撤销该条 AI 自动校准", "success");
      } else {
        toast(cause);
      }
    } finally {
      setUndoingId(null);
    }
  }

  async function handleDismissWeakness(kp: ReportKnowledgePoint) {
    setDismissingId(kp.id);
    const markResolved = (prev: WisdomReportPayload | null): WisdomReportPayload | null => {
      if (!prev) return prev;
      const nextPoints = prev.knowledge_points.map((item) =>
        item.id === kp.id ? { ...item, status: "resolved" as const, due_retest: false } : item,
      );
      return {
        ...prev,
        knowledge_points: nextPoints,
        summary: {
          ...prev.summary,
          active_weak_points: nextPoints.filter((k) => k.status === "active").length,
          disputed_conflicts: nextPoints.filter((k) => k.status === "disputed").length,
          mastered_transitions: nextPoints.filter((k) => k.status === "resolved").length,
        },
      };
    };

    try {
      await api.createProfileAdjustment({
        action: "suppress",
        field: "weakness_tag",
        scope: "knowledge_point",
        scope_id: kp.id,
        value: kp.name,
        reason: "用户手动划掉过时薄弱项",
      });
      setReport(markResolved);
      toast(`已划掉「${kp.name}」，不再作为优先薄弱项推送`, "success");
    } catch (cause) {
      if (isUnavailable(cause)) {
        setReport(markResolved);
        toast(`已划掉「${kp.name}」，不再作为优先薄弱项推送`, "success");
      } else {
        toast(cause);
      }
    } finally {
      setDismissingId(null);
    }
  }

  if (loading && !refreshing) {
    return (
      <div className="space-y-5">
        <Skeleton className="h-8 w-56" />
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
          {[0, 1, 2, 3, 4].map((i) => (
            <Skeleton key={i} className="h-24 rounded-panel" />
          ))}
        </div>
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
          <Skeleton className="h-80 rounded-panel lg:col-span-2" />
          <Skeleton className="h-80 rounded-panel lg:col-span-1" />
        </div>
      </div>
    );
  }

  return (
    <div className="mn-page-enter space-y-5">
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-rule pb-3.5">
        <div className="flex flex-wrap items-center gap-3">
          <div>
            <h1 className="text-[22px] font-medium tracking-tight text-text">学习报告 & 智慧库</h1>
            <p className="mt-0.5 text-[12px] text-muted">
              让每一次学会，都有证据 · 六维认知追踪、五幕演化时间线与人机双向画像调节阀
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <select
            aria-label="按学科筛选报告"
            value={subjectId}
            onChange={(e) => handleSubjectChange(e.target.value)}
            className="h-8 rounded-control border border-composer-border bg-ground px-2.5 text-xs text-text"
          >
            <option value="">全部学科</option>
            {subjects.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name}
              </option>
            ))}
          </select>

          <Button
            variant="primary"
            className="!h-8 !min-h-8 !px-3 text-xs"
            onClick={() => setShowReverseTeaching(true)}
          >
            <GraduationCap size={13} aria-hidden="true" />
            反向教学体验
          </Button>

          <Link
            to="/wisdom"
            className="mn-press button-secondary inline-flex h-8 items-center rounded-control px-3 text-xs font-medium"
          >
            学科脉络与记忆
          </Link>

          <Button
            variant="secondary"
            className="!h-8 !min-h-8 !px-3 text-xs"
            busy={refreshing}
            onClick={() => void loadAll(true)}
          >
            <RefreshCw size={12} aria-hidden="true" />
            刷新
          </Button>
        </div>
      </header>

      {report?.degraded ? (
        <p role="status" className="text-sm text-muted">完整报告暂不可用。以下仅展示可读取的知识点，稍后可刷新。</p>
      ) : report && <ReportMetricsBar summary={report.summary} />}

      {report && (
        <>
          <CognitiveRadarChart
            report={report}
            reverseTeachingSession={reverseSession}
            onOpenReverseTeaching={() => setShowReverseTeaching(true)}
          />
          <AntiIllusionShowcase report={report} />
          {!report.degraded && <MasteryProgress report={report} />}
        </>
      )}

      <div className="grid grid-cols-1 items-start gap-5 lg:grid-cols-3">
        <div className="space-y-5 lg:col-span-2">
          <CognitiveTimelinePanel timeline={report?.timeline ?? []} />
          <KnowledgeStatusList
            points={report?.knowledge_points ?? []}
            dismissingId={dismissingId}
            onDismissWeakness={handleDismissWeakness}
          />
        </div>

        <div className="lg:col-span-1">
          {calibration && (
            <ProfileCalibrationPanel
              calibration={calibration}
              savingField={savingField}
              undoingId={undoingId}
              lastNotice={lastNotice}
              onChangeDifficulty={(level) =>
                applyProfileChange("difficulty_level", "lock", level, (prev) => ({
                  ...prev,
                  difficulty_level: level,
                  locked_fields: Array.from(new Set([...prev.locked_fields, "difficulty_level"])),
                }))
              }
              onChangeGoal={(goal: OnboardingGoalType) =>
                applyProfileChange("primary_goal", "prefer", goal, (prev) => ({
                  ...prev,
                  primary_goal: goal,
                }))
              }
              onChangeTeachingPreference={(pref: TeachingPreference) =>
                applyProfileChange("teaching_preference", "prefer", pref, (prev) => ({
                  ...prev,
                  teaching_preference: pref,
                }))
              }
              onUndoAdjustment={handleUndoAdjustment}
            />
          )}
        </div>
      </div>
      {showReverseTeaching && (
        <ReverseTeachingModal
          onClose={() => setShowReverseTeaching(false)}
          onCompleteEvaluation={(snapshot) => {
            setReverseSession(snapshot);
            toast(`已将「${snapshot.topicTitle}」反向教学表达分（${snapshot.clarityScore} 分）同步至六维雷达图`, "success");
          }}
        />
      )}
    </div>
  );
}
