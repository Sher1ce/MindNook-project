import { useEffect, useMemo, useRef, useState } from "react";
import { CheckCircle2, Coffee, Pause, Play, RotateCcw, Timer, X } from "lucide-react";

const STORAGE_KEY = "mindnook.focus_timer.v1";
const FOCUS_PRESETS = [15, 25, 45] as const;
const BREAK_MINUTES = 5;

type TimerMode = "focus" | "break";
type TimerStatus = "idle" | "running" | "paused" | "completed";

interface PersistedTimerState {
  mode: TimerMode;
  durationSec: number;
  remainingSec: number;
  status: TimerStatus;
  endAt: number | null;
}

const DEFAULT_STATE: PersistedTimerState = {
  mode: "focus",
  durationSec: 25 * 60,
  remainingSec: 25 * 60,
  status: "idle",
  endAt: null,
};

function readInitialTimerState(): PersistedTimerState {
  if (typeof window === "undefined") return DEFAULT_STATE;
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return DEFAULT_STATE;
    const parsed = JSON.parse(raw) as Partial<PersistedTimerState>;
    const mode: TimerMode = parsed.mode === "break" ? "break" : "focus";
    const durationSec = typeof parsed.durationSec === "number" && parsed.durationSec >= 60
      ? Math.round(parsed.durationSec)
      : mode === "break"
        ? BREAK_MINUTES * 60
        : 25 * 60;
    const status: TimerStatus =
      parsed.status === "running" || parsed.status === "paused" || parsed.status === "completed"
        ? parsed.status
        : "idle";

    if (status === "running" && typeof parsed.endAt === "number") {
      const left = Math.ceil((parsed.endAt - Date.now()) / 1000);
      if (left <= 0) {
        return { mode, durationSec, remainingSec: 0, status: "completed", endAt: null };
      }
      return { mode, durationSec, remainingSec: Math.min(durationSec, left), status: "running", endAt: parsed.endAt };
    }

    const remainingSec = typeof parsed.remainingSec === "number"
      ? Math.max(0, Math.min(durationSec, Math.round(parsed.remainingSec)))
      : durationSec;
    return { mode, durationSec, remainingSec, status, endAt: null };
  } catch {
    return DEFAULT_STATE;
  }
}

function writeTimerState(state: PersistedTimerState): void {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
  } catch {
    // ignore storage errors
  }
}

function formatClock(totalSeconds: number): string {
  const safe = Math.max(0, Math.floor(totalSeconds));
  const minutes = Math.floor(safe / 60);
  const seconds = safe % 60;
  return `${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}`;
}

interface FocusTimerPillProps {
  /** 在 36px 桌面标题栏中采用更紧凑的胶囊尺寸。 */
  compact?: boolean;
}

/**
 * 顶栏专注计时胶囊（番茄钟）：
 * - 默认收起为极简图标 +「专注」（运行中展示剩余时间 + 微型 SVG 圆环）
 * - 点击展开精致小浮层：15 / 25 / 45 分钟预设、开始/暂停、重置、休息 5 分钟
 * - 到时温和切换为竹石青状态提示，不弹窗打断学习
 */
export function FocusTimerPill({ compact = false }: FocusTimerPillProps) {
  const [state, setState] = useState<PersistedTimerState>(readInitialTimerState);
  const [open, setOpen] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    writeTimerState(state);
  }, [state]);

  useEffect(() => {
    if (state.status !== "running" || !state.endAt) return;
    const syncRemaining = () => {
      setState((prev) => {
        if (prev.status !== "running" || !prev.endAt) return prev;
        const left = Math.ceil((prev.endAt - Date.now()) / 1000);
        if (left <= 0) {
          return { ...prev, remainingSec: 0, status: "completed", endAt: null };
        }
        if (left === prev.remainingSec) return prev;
        return { ...prev, remainingSec: Math.min(prev.durationSec, left) };
      });
    };
    syncRemaining();
    const timer = window.setInterval(syncRemaining, 500);
    return () => window.clearInterval(timer);
  }, [state.status, state.endAt]);

  useEffect(() => {
    if (!open) return;
    const onPointerDown = (event: PointerEvent) => {
      if (event.target instanceof Node && !containerRef.current?.contains(event.target)) {
        setOpen(false);
      }
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false);
    };
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  const progress = useMemo(() => {
    if (state.durationSec <= 0) return 0;
    return Math.min(1, Math.max(0, (state.durationSec - state.remainingSec) / state.durationSec));
  }, [state.durationSec, state.remainingSec]);

  const selectPreset = (minutes: number, mode: TimerMode, autoStart = false) => {
    const durationSec = minutes * 60;
    setState({
      mode,
      durationSec,
      remainingSec: durationSec,
      status: autoStart ? "running" : "idle",
      endAt: autoStart ? Date.now() + durationSec * 1000 : null,
    });
  };

  const toggleRunning = () => {
    setState((prev) => {
      if (prev.status === "running") {
        const left = prev.endAt ? Math.max(0, Math.ceil((prev.endAt - Date.now()) / 1000)) : prev.remainingSec;
        return { ...prev, remainingSec: left, status: "paused", endAt: null };
      }
      const nextRemaining = prev.status === "completed" || prev.remainingSec <= 0 ? prev.durationSec : prev.remainingSec;
      return {
        ...prev,
        remainingSec: nextRemaining,
        status: "running",
        endAt: Date.now() + nextRemaining * 1000,
      };
    });
  };

  const resetTimer = () => {
    setState((prev) => ({
      ...prev,
      remainingSec: prev.durationSec,
      status: "idle",
      endAt: null,
    }));
  };

  const isRunning = state.status === "running";
  const isPaused = state.status === "paused";
  const isCompleted = state.status === "completed";
  const showClock = isRunning || isPaused;

  const ringRadius = 5.2;
  const ringCircumference = 2 * Math.PI * ringRadius;
  const ringOffset = ringCircumference * (1 - progress);

  return (
    <div
      ref={containerRef}
      onMouseDown={(event) => event.stopPropagation()}
      className="relative inline-flex items-center"
    >
      <button
        type="button"
        aria-expanded={open}
        aria-haspopup="dialog"
        aria-label={showClock ? `专注计时 ${formatClock(state.remainingSec)}` : "打开专注计时"}
        title={isCompleted ? "本轮计时已完成" : "专注计时"}
        onClick={() => setOpen((prev) => !prev)}
        className={`mn-press inline-flex items-center gap-1.5 rounded-full border transition-colors ${
          compact ? "h-6 px-2 text-[11px]" : "h-7 px-2.5 text-[12px]"
        } ${
          isCompleted
            ? "border-jade/40 bg-jade-soft font-medium text-jade"
            : isRunning
              ? state.mode === "break"
                ? "border-jade/35 bg-jade-soft/75 font-medium text-jade"
                : "border-accent/35 bg-accent-soft/80 font-medium text-accent"
              : open
                ? "border-control bg-surface text-text"
                : "border-line bg-ground/90 text-muted hover:border-control hover:text-text"
        }`}
      >
        {isCompleted ? (
          <CheckCircle2 size={compact ? 12 : 13} className="shrink-0 text-jade" aria-hidden="true" />
        ) : showClock ? (
          <svg
            width={compact ? 13 : 14}
            height={compact ? 13 : 14}
            viewBox="0 0 14 14"
            className="shrink-0 -rotate-90"
            aria-hidden="true"
          >
            <circle
              cx="7"
              cy="7"
              r={ringRadius}
              fill="none"
              stroke="currentColor"
              strokeOpacity="0.22"
              strokeWidth="1.6"
            />
            <circle
              cx="7"
              cy="7"
              r={ringRadius}
              fill="none"
              stroke="currentColor"
              strokeWidth="1.6"
              strokeLinecap="round"
              strokeDasharray={ringCircumference}
              strokeDashoffset={ringOffset}
            />
          </svg>
        ) : (
          <Timer size={compact ? 12 : 13} className="shrink-0" aria-hidden="true" />
        )}

        <span className={showClock ? "tabular-nums font-mono tracking-tight" : ""}>
          {isCompleted
            ? state.mode === "break"
              ? "休息结束"
              : "专注完成"
            : showClock
              ? formatClock(state.remainingSec)
              : "专注"}
        </span>
      </button>

      {open && (
        <div
          role="dialog"
          aria-label="专注计时面板"
          className="mn-modal-pop absolute right-0 top-full z-[70] mt-1.5 w-[268px] max-w-[calc(100vw-1.5rem)] rounded-panel border border-line bg-ground p-3.5 text-text shadow-float"
        >
          <div className="flex items-center justify-between gap-2 pb-2">
            <div className="flex items-center gap-1.5 text-[12px] font-medium text-text">
              {state.mode === "break" ? (
                <Coffee size={13} className="text-jade" aria-hidden="true" />
              ) : (
                <Timer size={13} className={isCompleted ? "text-jade" : "text-accent"} aria-hidden="true" />
              )}
              <span>
                {isCompleted
                  ? state.mode === "break"
                    ? "休息已完成"
                    : "专注已完成"
                  : state.mode === "break"
                    ? "轻休息 · 5 分钟"
                    : isRunning
                      ? "专注进行中"
                      : isPaused
                        ? "已暂停"
                        : "番茄专注计时"}
              </span>
            </div>
            <button
              type="button"
              aria-label="关闭专注计时面板"
              onClick={() => setOpen(false)}
              className="mn-press flex h-6 w-6 items-center justify-center rounded-control text-muted hover:bg-surface hover:text-text"
            >
              <X size={13} aria-hidden="true" />
            </button>
          </div>

          <div className="rounded-row border border-rule bg-right-pane px-3 py-3 text-center">
            <div
              className={`num text-[30px] font-semibold leading-none tracking-tight ${
                isCompleted || state.mode === "break" ? "text-jade" : "text-text"
              }`}
            >
              {formatClock(state.remainingSec)}
            </div>
            <div className="mt-2.5 h-1 overflow-hidden rounded-full bg-surface">
              <div
                className={`h-full w-full origin-left rounded-full transition-transform duration-300 ease-out ${
                  isCompleted || state.mode === "break" ? "bg-jade" : "bg-accent"
                }`}
                style={{ transform: `scaleX(${isCompleted ? 1 : progress})` }}
              />
            </div>
          </div>

          {isCompleted && (
            <div
              role="status"
              className="mt-2.5 rounded-row border border-jade/30 bg-jade-soft px-2.5 py-2 text-[11px] leading-relaxed text-jade"
            >
              {state.mode === "break"
                ? "短暂休息结束，准备好开始下一段专注吧。"
                : "本轮专注已达成，可以起身放松或休息 5 分钟。"}
            </div>
          )}

          <div className="mt-3 grid grid-cols-4 gap-1.5">
            {FOCUS_PRESETS.map((minutes) => {
              const active = state.mode === "focus" && state.durationSec === minutes * 60;
              return (
                <button
                  key={minutes}
                  type="button"
                  aria-pressed={active}
                  onClick={() => selectPreset(minutes, "focus", false)}
                  className={`mn-press num h-7 rounded-control border text-[11px] font-medium ${
                    active
                      ? "border-accent bg-accent-soft text-accent"
                      : "border-line bg-ground text-muted hover:border-control hover:text-text"
                  }`}
                >
                  {minutes}分
                </button>
              );
            })}
            <button
              type="button"
              aria-pressed={state.mode === "break"}
              onClick={() => selectPreset(BREAK_MINUTES, "break", false)}
              className={`mn-press h-7 rounded-control border text-[11px] font-medium ${
                state.mode === "break"
                  ? "border-jade bg-jade-soft text-jade"
                  : "border-line bg-ground text-muted hover:border-control hover:text-text"
              }`}
            >
              休息5m
            </button>
          </div>

          <div className="mt-3 flex items-center gap-2">
            <button
              type="button"
              onClick={toggleRunning}
              className={`mn-press inline-flex h-8 flex-1 items-center justify-center gap-1.5 rounded-control px-3 text-[12px] font-medium ${
                isCompleted && state.mode === "focus"
                  ? "bg-jade text-jade-ink"
                  : "button-primary"
              }`}
            >
              {isRunning ? (
                <>
                  <Pause size={13} aria-hidden="true" />
                  <span>暂停</span>
                </>
              ) : (
                <>
                  <Play size={13} aria-hidden="true" />
                  <span>{isCompleted ? "重新开始" : isPaused ? "继续" : "开始"}</span>
                </>
              )}
            </button>

            {isCompleted && state.mode === "focus" ? (
              <button
                type="button"
                onClick={() => selectPreset(BREAK_MINUTES, "break", true)}
                className="mn-press button-secondary inline-flex h-8 items-center gap-1 rounded-control px-2.5 text-[12px] font-medium text-jade"
              >
                <Coffee size={12} aria-hidden="true" />
                <span>休息</span>
              </button>
            ) : (
              <button
                type="button"
                aria-label="重置计时"
                title="重置"
                onClick={resetTimer}
                className="mn-press button-secondary inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-control text-muted hover:text-text"
              >
                <RotateCcw size={13} aria-hidden="true" />
              </button>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
