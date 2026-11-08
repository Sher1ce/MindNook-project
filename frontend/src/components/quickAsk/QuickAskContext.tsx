import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
  type ReactNode,
} from "react";
import { useLocation } from "react-router-dom";
import type { ChatContext } from "../../api/types";
import {
  currentReviewQuestion,
  reviewQueueVersion,
  subscribeReviewQueue,
} from "../../utils/quickAskReview";

/**
 * 「问 AI」的上下文登记表。
 *
 * 页面组件只登记 id（可选带展示用 label/mastery），FAB 与面板读取当前路由下
 * 优先级最高的一份上下文。展示字段不进入请求体。
 */
export interface QuickAskRegistration extends Omit<ChatContext, "page"> {
  /** 允许缺省：最终 page 始终来自当前路由。 */
  page?: string;
  /** 展示用名称，例如知识点名、资料标题。 */
  label?: string;
  /** 展示用掌握度（0-100）。 */
  mastery?: number;
}

/** 面板实际使用的上下文（page 必有）。 */
export interface QuickAskState extends ChatContext {
  label?: string;
  mastery?: number;
}

interface RegistryEntry {
  value: QuickAskRegistration;
  priority: number;
  order: number;
}

interface QuickAskStore {
  context: QuickAskState;
  open: boolean;
  setOpen: (open: boolean) => void;
  toggle: () => void;
  register: (id: string, value: QuickAskRegistration | null, priority?: number) => void;
}

const QuickAskContext = createContext<QuickAskStore | null>(null);

function safeDecode(segment: string): string {
  try {
    return decodeURIComponent(segment);
  } catch {
    return segment;
  }
}

/** 路由 → 页面上下文。课程上课页额外带上 course_id / lesson_id。 */
export function pageContextFromPath(pathname: string): ChatContext {
  const parts = pathname.split("/").filter(Boolean).map(safeDecode);
  const first = parts[0] ?? "";
  if (!first) return { page: "library" };
  if (first === "courses" && parts[1] && parts[2] === "lessons" && parts[3]) {
    return { page: "lesson", course_id: parts[1], lesson_id: parts[3] };
  }
  return { page: first };
}

const CONTEXT_KEYS = [
  "subject_id",
  "knowledge_point_id",
  "question_id",
  "course_id",
  "lesson_id",
  "label",
  "mastery",
] as const;

export function QuickAskProvider({ children }: { children: ReactNode }) {
  const { pathname } = useLocation();
  const base = useMemo(() => pageContextFromPath(pathname), [pathname]);
  const [open, setOpen] = useState(false);
  const registry = useRef(new Map<string, RegistryEntry>());
  const order = useRef(0);
  const [revision, setRevision] = useState(0);
  const openRef = useRef(open);

  useEffect(() => {
    openRef.current = open;
  }, [open]);

  const register = useCallback((id: string, value: QuickAskRegistration | null, priority = 1) => {
    const current = registry.current.get(id);
    if (!value) {
      if (!current) return;
      registry.current.delete(id);
      setRevision((value) => value + 1);
      return;
    }
    if (current && current.priority === priority && JSON.stringify(current.value) === JSON.stringify(value)) return;
    registry.current.set(id, {
      value,
      priority,
      order: current?.order ?? ++order.current,
    });
    setRevision((value) => value + 1);
  }, []);

  // 复习页当前题由 api 层的复用列表登记，不修改 ReviewPage。
  const reviewVersion = useSyncExternalStore(subscribeReviewQueue, reviewQueueVersion, reviewQueueVersion);
  const review = useMemo<QuickAskRegistration | null>(() => {
    if (pathname !== "/review") return null;
    const question = currentReviewQuestion();
    if (!question) return null;
    const stem = question.stem.replace(/\s+/g, " ").trim();
    const label = stem ? `错题「${stem.length > 18 ? `${stem.slice(0, 18)}…` : stem}」` : "当前错题";
    return {
      question_id: question.question_id,
      ...(question.subject_id ? { subject_id: question.subject_id } : {}),
      label,
    };
  }, [pathname, reviewVersion]);

  const context = useMemo<QuickAskState>(() => {
    let winner: QuickAskRegistration | null = review;
    let bestPriority = review ? 1 : -1;
    let bestOrder = 0;
    registry.current.forEach((entry) => {
      if (entry.priority > bestPriority || (entry.priority === bestPriority && entry.order > bestOrder)) {
        winner = entry.value;
        bestPriority = entry.priority;
        bestOrder = entry.order;
      }
    });
    const merged: QuickAskState = { ...base };
    if (winner) {
      for (const key of CONTEXT_KEYS) {
        const value = winner[key];
        if (value !== undefined && value !== "") {
          (merged as unknown as Record<string, unknown>)[key] = value;
        }
      }
    }
    return merged;
    // revision 让 Map 的变更参与 memo。
  }, [base, review, revision]);

  const toggle = useCallback(() => setOpen((value) => !value), []);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      const key = event.key.toLowerCase();
      if ((event.ctrlKey || event.metaKey) && !event.altKey && !event.shiftKey && key === "k") {
        event.preventDefault();
        event.stopPropagation();
        if (!event.repeat) setOpen((value) => !value);
        return;
      }
      if (event.key === "Escape" && openRef.current) {
        // 不阻止默认行为：其他原生 dialog 仍可处理自己的取消。
        setOpen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  // 审计/截图用的打开入口：?ask=open 或 ?ask=1。
  useEffect(() => {
    const ask = new URLSearchParams(window.location.search).get("ask");
    if (ask === "open" || ask === "1") setOpen(true);
  }, []);

  const previousPath = useRef(pathname);
  useEffect(() => {
    if (previousPath.current === pathname) return;
    previousPath.current = pathname;
    setOpen(false);
  }, [pathname]);

  const value = useMemo<QuickAskStore>(
    () => ({ context, open, setOpen, toggle, register }),
    [context, open, toggle, register],
  );

  return <QuickAskContext.Provider value={value}>{children}</QuickAskContext.Provider>;
}

export function useQuickAsk(): QuickAskStore {
  const store = useContext(QuickAskContext);
  if (!store) throw new Error("useQuickAsk 必须在 QuickAskProvider 内使用");
  return store;
}

/**
 * 页面登记上下文；value 为 null 时注销。priority 越大越优先（默认 1，
 * 知识点/资料详情等弹层建议 2）。
 */
export function useQuickAskRegister(value: QuickAskRegistration | null, priority = 1): void {
  const { register } = useQuickAsk();
  const id = useId();
  const serialized = value ? JSON.stringify(value) : "";
  useEffect(() => {
    register(id, serialized ? (JSON.parse(serialized) as QuickAskRegistration) : null, priority);
    return () => register(id, null);
  }, [id, serialized, priority, register]);
}

/** 请求体里的 context：只保留 id / page，丢掉 label / mastery。 */
export function contextPayload(context: QuickAskState): ChatContext {
  return {
    page: context.page,
    ...(context.subject_id ? { subject_id: context.subject_id } : {}),
    ...(context.knowledge_point_id ? { knowledge_point_id: context.knowledge_point_id } : {}),
    ...(context.question_id ? { question_id: context.question_id } : {}),
    ...(context.course_id ? { course_id: context.course_id } : {}),
    ...(context.lesson_id ? { lesson_id: context.lesson_id } : {}),
  };
}

/** 是否有值得展示/提交的具体对象（只有 page 时不显示上下文条）。 */
export function contextHasTarget(context: QuickAskState): boolean {
  return Boolean(
    context.subject_id
    || context.knowledge_point_id
    || context.question_id
    || context.course_id
    || context.lesson_id,
  );
}

export function contextDisplayText(context: QuickAskState): string {
  const label = context.label
    ?? (context.knowledge_point_id
      ? "当前知识点"
      : context.question_id
        ? "当前错题"
        : context.course_id || context.lesson_id
          ? "当前课程"
          : "当前学科");
  const mastery = typeof context.mastery === "number" && Number.isFinite(context.mastery)
    ? ` · 掌握度 ${Math.round(context.mastery)}%`
    : "";
  return `${label}${mastery}`;
}
