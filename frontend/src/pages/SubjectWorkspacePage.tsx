import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowLeft } from "lucide-react";
import { api, ApiError } from "../api/client";
import type { EnglishStage, NotebookMode, SubjectLayoutModule, SubjectWorkspacePayload } from "../api/types";
import { Button } from "../components/Button";
import { EmptyState } from "../components/EmptyState";
import { Skeleton } from "../components/Skeleton";
import { useToast } from "../components/Toast";
import { useQuickAskRegister } from "../components/quickAsk/QuickAskContext";
import { englishStageLabel } from "../components/onboarding/onboardingOptions";
import { GeneralTrackWorkspace } from "../components/courses/GeneralTrackWorkspace";
import { CustomSubjectWorkspace } from "../components/courses/CustomSubjectWorkspace";
import { NotebookQuickAskBar } from "../components/courses/NotebookQuickAskBar";
import {
  buildEnglishStageModules,
  buildFallbackSubjectWorkspace,
  readStoredNotebookMode,
  writeStoredLayout,
  writeStoredNotebookMode,
  writeStoredStage,
} from "../components/courses/subjectWorkspaceFallback";

function isUnavailable(error: unknown): boolean {
  return error instanceof ApiError && [404, 405, 501].includes(error.status);
}

interface SubjectWorkspacePageProps {
  subjectId: string;
}

/**
 * 双轨学科工作区（/courses/:subjectId）：
 * - 通识精装专题（英语阶段折叠下拉 + 高数/程序设计定制概览）
 * - 自定义学科（积木式模块排版）
 */
export function SubjectWorkspacePage({ subjectId }: SubjectWorkspacePageProps) {
  const toast = useToast();
  const [workspace, setWorkspace] = useState<SubjectWorkspacePayload | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [savingStage, setSavingStage] = useState(false);
  const [savingLayout, setSavingLayout] = useState(false);
  const [savingMode, setSavingMode] = useState(false);

  useQuickAskRegister(
    workspace ? { subject_id: workspace.subject_id, label: workspace.name } : null,
  );

  const fetchWorkspaceData = useCallback(async (): Promise<SubjectWorkspacePayload | null> => {
    try {
      const data = await api.getSubjectWorkspace(subjectId);
      const fallbackMode = readStoredNotebookMode(subjectId);
      return data.notebook_mode || !fallbackMode ? data : { ...data, notebook_mode: fallbackMode };
    } catch (cause) {
      if (isUnavailable(cause)) {
        return buildFallbackSubjectWorkspace(subjectId);
      }
      const fallback = await buildFallbackSubjectWorkspace(subjectId).catch(() => null);
      if (fallback) return fallback;
      throw cause;
    }
  }, [subjectId]);

  const loadWorkspace = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const data = await fetchWorkspaceData();
      if (data) {
        setWorkspace(data);
      } else {
        setError("未找到该学科工作区。");
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "学科工作区加载失败，请重试。");
    } finally {
      setLoading(false);
    }
  }, [fetchWorkspaceData]);

  const refreshWorkspaceSilent = useCallback(async () => {
    try {
      const data = await fetchWorkspaceData();
      if (data) setWorkspace(data);
    } catch {
      // 静默刷新失败不打断当前视图
    }
  }, [fetchWorkspaceData]);

  useEffect(() => {
    void loadWorkspace();
  }, [loadWorkspace]);

  async function handleChangeMode(nextMode: NotebookMode) {
    if (!workspace || savingMode) return;
    setSavingMode(true);
    const label = nextMode === "study" ? "系统学习" : "资料梳理";
    try {
      const updated = await api.updateSubjectMode(subjectId, nextMode);
      setWorkspace((prev) => ({
        ...(prev ?? updated),
        ...updated,
        notebook_mode: updated.notebook_mode ?? nextMode,
      }));
      writeStoredNotebookMode(subjectId, nextMode);
      toast(`已切换为「${label}」模式`, "success");
    } catch (cause) {
      if (isUnavailable(cause)) {
        writeStoredNotebookMode(subjectId, nextMode);
        setWorkspace((prev) => (prev ? { ...prev, notebook_mode: nextMode } : prev));
        toast(`已切换为「${label}」模式`, "success");
      } else {
        toast(cause);
      }
    } finally {
      setSavingMode(false);
    }
  }

  async function handleChangeStage(stage: EnglishStage) {
    if (!workspace) return;
    setSavingStage(true);
    try {
      const updated = await api.updateSubjectStage(subjectId, stage);
      setWorkspace((prev) => ({
        ...(prev ?? updated),
        ...updated,
        stage: updated.stage ?? stage,
        stage_label: updated.stage_label ?? englishStageLabel(stage),
      }));
      writeStoredStage(subjectId, stage);
      toast(`已切换至 ${englishStageLabel(stage)} 阶段`, "success");
    } catch (cause) {
      if (isUnavailable(cause)) {
        writeStoredStage(subjectId, stage);
        setWorkspace((prev) =>
          prev
            ? {
                ...prev,
                stage,
                stage_label: englishStageLabel(stage),
                stage_modules: buildEnglishStageModules(stage, prev.subject_id, prev.weak_points.length),
              }
            : prev,
        );
        toast(`已切换至 ${englishStageLabel(stage)} 阶段`, "success");
      } else {
        toast(cause);
      }
    } finally {
      setSavingStage(false);
    }
  }

  async function handleSaveLayout(nextLayout: SubjectLayoutModule[]) {
    if (!workspace) return;
    setSavingLayout(true);
    try {
      const updated = await api.updateSubjectLayout(subjectId, nextLayout);
      setWorkspace((prev) => ({
        ...(prev ?? updated),
        ...updated,
        layout: updated.layout.length > 0 ? updated.layout : nextLayout,
      }));
      writeStoredLayout(subjectId, nextLayout);
      toast("模块排版已保存", "success");
    } catch (cause) {
      if (isUnavailable(cause)) {
        writeStoredLayout(subjectId, nextLayout);
        setWorkspace((prev) => (prev ? { ...prev, layout: nextLayout } : prev));
        toast("模块排版已保存", "success");
      } else {
        toast(cause);
      }
    } finally {
      setSavingLayout(false);
    }
  }

  if (loading) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-8 w-52" />
        <div className="grid grid-cols-1 gap-3.5 md:grid-cols-2">
          <Skeleton className="h-36 rounded-panel" />
          <Skeleton className="h-36 rounded-panel" />
        </div>
        <Skeleton className="h-48 rounded-panel" />
      </div>
    );
  }

  if (error || !workspace) {
    return (
      <div className="space-y-4">
        <Link to="/courses" className="inline-flex items-center gap-1.5 text-[13px] text-muted hover:text-text">
          <ArrowLeft size={14} aria-hidden="true" />
          返回我的课程
        </Link>
        <EmptyState
          title="无法打开学科工作区"
          description={error || "未找到对应学科。"}
          action={<Button variant="secondary" onClick={() => void loadWorkspace()}>重试</Button>}
        />
      </div>
    );
  }

  const notebookMode: NotebookMode = workspace.notebook_mode ?? "study";
  const materialCount = workspace.materials?.length ?? workspace.documents.length;

  return (
    <div className="mn-page-enter space-y-4 pb-2">
      <div className="flex items-center justify-between gap-2">
        <Link to="/courses" className="mn-press inline-flex items-center gap-1.5 text-[13px] text-muted hover:text-text">
          <ArrowLeft size={14} aria-hidden="true" />
          我的课程
        </Link>
        {workspace.degraded && (
          <span className="rounded-full bg-surface px-2.5 py-0.5 text-[11px] text-muted">
            已按本地学科数据组装视图
          </span>
        )}
      </div>

      <div key={notebookMode} className="mn-page-enter">
        {workspace.is_general ? (
          <GeneralTrackWorkspace
            workspace={workspace}
            notebookMode={notebookMode}
            savingMode={savingMode}
            savingStage={savingStage}
            onChangeMode={(nextMode) => void handleChangeMode(nextMode)}
            onChangeStage={(nextStage) => void handleChangeStage(nextStage)}
            onMaterialsUploaded={() => void refreshWorkspaceSilent()}
          />
        ) : (
          <CustomSubjectWorkspace
            workspace={workspace}
            notebookMode={notebookMode}
            savingMode={savingMode}
            savingLayout={savingLayout}
            onChangeMode={(nextMode) => void handleChangeMode(nextMode)}
            onSaveLayout={handleSaveLayout}
            onMaterialsUploaded={() => void refreshWorkspaceSilent()}
          />
        )}
      </div>

      <NotebookQuickAskBar
        subjectId={workspace.subject_id}
        subjectName={workspace.name}
        materialCount={materialCount}
      />
    </div>
  );
}
