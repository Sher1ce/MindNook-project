// Domain: shared. 考试模式：作答期间计时并锁定问答/交互附件，提交或离开即解锁。
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { Clock3, LockKeyhole } from "lucide-react";

export const EXAM_ASK_LOCK_TEXT = "测验进行中，已锁定问答";
export const EXAM_VIZ_LOCK_TEXT = "测验中不可用";
export const EXAM_ENTRY_HINT = "生成后进入考试模式：开始计时，交互演示与问 AI 将锁定，提交后恢复。";

interface ExamModeStore {
  locked: boolean;
  setLocked: (locked: boolean) => void;
}

const ExamModeContext = createContext<ExamModeStore | null>(null);
const FALLBACK_STORE: ExamModeStore = { locked: false, setLocked: () => undefined };

/** 只有「已载入题目且尚未提交」才算考试模式；提交后立即回到普通浏览。 */
export function examActive(hasQuiz: boolean, hasResult: boolean): boolean {
  return hasQuiz && !hasResult;
}

/** 纯前端计时展示，分钟数不封顶（长测验仍为 61:05 这种格式）。 */
export function formatExamTime(elapsedMs: number): string {
  const total = Math.max(0, Math.floor((Number.isFinite(elapsedMs) ? elapsedMs : 0) / 1000));
  const minutes = Math.floor(total / 60);
  const seconds = total % 60;
  return `${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}`;
}

export function ExamModeProvider({ children, initialLocked = false }: { children: ReactNode; initialLocked?: boolean }) {
  const [locked, setLockedState] = useState(initialLocked);
  const setLocked = useCallback((next: boolean) => setLockedState((old) => (old === next ? old : next)), []);
  const value = useMemo<ExamModeStore>(() => ({ locked, setLocked }), [locked, setLocked]);
  return <ExamModeContext.Provider value={value}>{children}</ExamModeContext.Provider>;
}

/** 无 Provider 时按未锁定处理：静态渲染、独立组件测试与讲解页都不受影响。 */
export function useExamMode(): ExamModeStore {
  return useContext(ExamModeContext) ?? FALLBACK_STORE;
}

/**
 * 答题页专用：active 时锁定，提交（active=false）或卸载时自动解锁，避免死锁。
 */
export function useExamLock(active: boolean): void {
  const { setLocked } = useExamMode();
  useEffect(() => {
    setLocked(active);
    if (!active) return;
    return () => setLocked(false);
  }, [active, setLocked]);
}

export function ExamStatusBar({ elapsedMs }: { elapsedMs: number }) {
  return (
    <section
      data-exam-mode="active"
      aria-label="考试模式"
      className="mb-4 flex min-w-0 flex-wrap items-center justify-between gap-2 rounded-panel border border-line bg-ground px-4 py-3"
    >
      <p className="flex min-w-0 items-center gap-2 text-sm text-text">
        <Clock3 size={16} aria-hidden="true" className="shrink-0 text-accent" />
        <span className="font-medium">考试模式</span>
        <span role="timer" aria-label="已用时" data-exam-timer className="num tabular-nums">
          {formatExamTime(elapsedMs)}
        </span>
      </p>
      <p role="status" data-exam-ask-lock className="flex min-w-0 items-center gap-1.5 text-[13px] text-muted">
        <LockKeyhole size={14} aria-hidden="true" className="shrink-0" />
        {EXAM_ASK_LOCK_TEXT} · 交互演示已收起
      </p>
    </section>
  );
}

/** 「生成小测验」入口提前说明进入考试模式后的行为边界。 */
export function ExamEntryNotice() {
  return <p data-exam-entry-hint className="text-[13px] leading-6 text-muted">{EXAM_ENTRY_HINT}</p>;
}
