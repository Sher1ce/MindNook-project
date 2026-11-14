import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import { api, ApiError } from "../api/client";
import type { DailyPlan, DailyPlanTask } from "../api/types";
import { buildPlanCompleteRequest, planCompleteIdempotencyKey } from "../utils/dailyPlan";
import { courseErrorMessage } from "../utils/courses";
import type { PlanMode } from "../utils/r7";

/* ------------------------------------------------------------------ *
 * R7 共享每日计划：provider / 失效 / 精确执行 / 完成同步。
 * 缓存 key = day / mode；normal 与 cram 共用完成账，失效时一起清。
 * 执行器用 utils/dailyPlan 的 planTaskHref 定位具体任务，URL 只传 ID。
 * ------------------------------------------------------------------ */

export interface PlanCompleteOutcome {
  ok: boolean;
  /** 用户可读错误；ok=false 时存在。 */
  detail?: string;
  /** needs_work：已尝试但复做未通过（不推进状态）。 */
  needsWork?: boolean;
}

interface DailyPlanContextValue {
  mode: PlanMode;
  setMode: (mode: PlanMode) => void;
  /** 当前 mode 的计划；尚未加载时为 null。 */
  plan: DailyPlan | null;
  loading: boolean;
  error: string;
  /** 后端无此端点（404）时静默隐藏。 */
  unavailable: boolean;
  refresh: () => void;
  /** 完成 / 延期后统一失效：清空 normal 与 cram 缓存并重取当前 mode。 */
  invalidate: () => void;
  /** 完成记账（幂等）；失败后重试会复用同一 idempotency_key。 */
  completeTask: (task: DailyPlanTask) => Promise<PlanCompleteOutcome>;
  /** 显式延期；只有 review 走原 defer 端点，其余类型返回不支持。 */
  deferTask: (task: DailyPlanTask) => Promise<PlanCompleteOutcome>;
}

const DailyPlanContext = createContext<DailyPlanContextValue | null>(null);

export function useDailyPlan(): DailyPlanContextValue {
  const value = useContext(DailyPlanContext);
  if (!value) throw new Error("useDailyPlan 必须在 <DailyPlanProvider> 内使用。");
  return value;
}

/** 可选的上下文读取：retention 弹窗等在旧页面共存的组件用它，避免没有 provider 时报错。 */
export function useOptionalDailyPlan(): DailyPlanContextValue | null {
  return useContext(DailyPlanContext);
}

export function DailyPlanProvider({ children, initialMode = "normal" }: {
  children: ReactNode;
  initialMode?: PlanMode;
}) {
  const [mode, setModeState] = useState<PlanMode>(initialMode);
  const [plan, setPlan] = useState<DailyPlan | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [unavailable, setUnavailable] = useState(false);
  const [revision, setRevision] = useState(0);
  const loadVersion = useRef(0);
  // 完成记账幂等键：任务第一次记账时生成，重试复用同一 key。
  const completeKeys = useRef(new Map<string, string>());

  const load = useCallback(async (target: PlanMode) => {
    const version = ++loadVersion.current;
    setLoading(true);
    setError("");
    setUnavailable(false);
    try {
      const data = await api.learningPlan({ mode: target });
      if (version !== loadVersion.current) return;
      setPlan(data);
    } catch (cause) {
      if (version !== loadVersion.current) return;
      if (cause instanceof ApiError && cause.status === 404) {
        setUnavailable(true);
        setPlan(null);
      } else {
        setError(courseErrorMessage(cause, "今日计划加载失败，请稍后重试。"));
        setPlan(null);
      }
    } finally {
      if (version === loadVersion.current) setLoading(false);
    }
  }, []);

  // 挂载 / 切模式 / 失效统一走同一条加载路径：同页同模式只发一次 plan 请求。
  useEffect(() => {
    void load(mode);
    return () => { loadVersion.current += 1; };
    // mode / revision 变化都触发重取；load 自身稳定。
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mode, revision]);

  const setMode = useCallback((next: PlanMode) => {
    setModeState((current) => {
      if (current !== next) setError("");
      return next;
    });
  }, []);

  const refresh = useCallback(() => setRevision((value) => value + 1), []);

  const invalidate = useCallback(() => {
    // 完成账跨模式共享：任一模式记账 / 延期后，重取当前模式（normal 与 cram 不再残留旧计数）。
    setRevision((value) => value + 1);
  }, []);

  const completeTask = useCallback(async (task: DailyPlanTask): Promise<PlanCompleteOutcome> => {
    if (!task.task_token) {
      return { ok: false, detail: "任务令牌缺失，无法记账；请刷新计划后重试。" };
    }
    const stableKey = planCompleteIdempotencyKey(task);
    const key = completeKeys.current.get(task.id) ?? stableKey;
    completeKeys.current.set(task.id, key);
    try {
      const result = await api.planComplete(buildPlanCompleteRequest(task, key));
      invalidate();
      return { ok: true, needsWork: result.outcome === "needs_work" };
    } catch (cause) {
      const detail = cause instanceof Error ? cause.message : "完成记账失败，请重试。";
      return { ok: false, detail };
    }
  }, [invalidate]);

  const deferTask = useCallback(async (task: DailyPlanTask): Promise<PlanCompleteOutcome> => {
    if (task.kind !== "review") {
      return { ok: false, detail: "该任务类型暂不支持顺延。" };
    }
    try {
      await api.deferReviews(task.subject_id ?? undefined);
      invalidate();
      return { ok: true };
    } catch (cause) {
      const detail = cause instanceof Error ? cause.message : "顺延失败，请重试。";
      return { ok: false, detail };
    }
  }, [invalidate]);

  const value = useMemo<DailyPlanContextValue>(() => ({
    mode, setMode, plan, loading, error, unavailable, refresh, invalidate, completeTask, deferTask,
  }), [mode, setMode, plan, loading, error, unavailable, refresh, invalidate, completeTask, deferTask]);

  return <DailyPlanContext.Provider value={value}>{children}</DailyPlanContext.Provider>;
}
