import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { useLocation } from "react-router-dom";
import type { ChatContext, ChatContextPage } from "../../api/types";

export const QUICK_ASK_TITLE = "快捷提问";
const PAGE_LABELS: Record<ChatContextPage, string> = {
  library: "资料库", subjects: "学科档案", knowledge: "知识点", courses: "课程",
  lesson: "当前课时", english: "英语学习", cram: "考试救急", chat: "学习对话",
  quiz: "自测", ocr: "拍照识别", review: "错题复习", cards: "记忆卡片", today: "今日学习", papers: "论文",
};

/**
 * 「问 AI」的上下文登记表。
 *
 * 页面组件只登记 id（可选带展示用 label/mastery），FAB 与面板读取当前路由下
 * 优先级最高的一份上下文。展示字段不进入请求体。
 */
export interface QuickAskRegistration extends Omit<ChatContext, "page"> {
  /** 缺省时使用当前路由的页面标识。 */
  page?: ChatContextPage;
  document_ids?: string[];
  /** 展示用名称，例如知识点名、资料标题。 */
  label?: string;
  /** 展示用掌握度（0-100）。 */
  mastery?: number;
  /** 打开面板时预填到输入框的提问草稿；展示字段，不进入请求体。 */
  prompt?: string;
}

/** 面板实际使用的上下文（page 必有）。 */
export interface QuickAskState extends ChatContext {
  document_ids?: string[];
  label?: string;
  mastery?: number;
  prompt?: string;
}

interface RegistryEntry {
  route: string;
  value: QuickAskRegistration;
  priority: number;
  order: number;
}

interface QuickAskStore {
  context: QuickAskState;
  open: boolean;
  setOpen: (open: boolean) => void;
  toggle: () => void;
  ask: (value: QuickAskRegistration) => void;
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
  if (first === "courses" && parts[1]) return { page: "courses", course_id: parts[1] };
  // 学习页沿用课时上下文：subject_id / course_id / lesson_id 由页面登记。
  if (first === "learning" && parts[1]) return { page: "lesson" };
  if (first === "words") return { page: "english" };
  return { page: Object.hasOwn(PAGE_LABELS, first) ? first as ChatContextPage : "library" };
}

const CONTEXT_KEYS = [
  "document_ids",
  "subject_id",
  "knowledge_point_id",
  "question_id",
  "course_id",
  "lesson_id",
  "label",
  "mastery",
] as const;

export function QuickAskProvider({ children }: { children: ReactNode }) {
  const { pathname, key: route } = useLocation();
  const base = useMemo(() => pageContextFromPath(pathname), [pathname]);
  const [open, setOpen] = useState(false);
  const [target, setTarget] = useState<{ route: string; value: QuickAskRegistration } | null>(null);
  const ask = useCallback((value: QuickAskRegistration) => { setTarget({ route, value }); setOpen(true); }, [route]);
  useEffect(() => { if (!open) setTarget(null); }, [open]);
  const registry = useRef(new Map<string, RegistryEntry>());
  const order = useRef(0);
  const [revision, setRevision] = useState(0);

  const register = useCallback((id: string, value: QuickAskRegistration | null, priority = 1) => {
    const current = registry.current.get(id);
    if (!value) {
      if (!current) return;
      registry.current.delete(id);
      setRevision((value) => value + 1);
      return;
    }
    if (current && current.route === route && current.priority === priority && JSON.stringify(current.value) === JSON.stringify(value)) return;
    registry.current.set(id, {
      route,
      value,
      priority,
      order: current?.order ?? ++order.current,
    });
    setRevision((value) => value + 1);
  }, [route]);

  const context = useMemo<QuickAskState>(() => {
    const merged: QuickAskState = { ...base };
    const entries = [...registry.current.values()]
      .filter((entry) => entry.route === route)
      .sort((a, b) => a.priority - b.priority || a.order - b.order);
    for (const { value: winner } of entries) {
      if (winner.page) merged.page = winner.page;
      for (const key of CONTEXT_KEYS) {
        const value = winner[key];
        if (value !== undefined && value !== "") {
          (merged as unknown as Record<string, unknown>)[key] = value;
        }
      }
    }
    return target?.route === route ? { ...base, ...target.value } : merged;
    // revision 让 Map 的变更参与 memo。
  }, [base, route, revision, target]);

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
    };
    window.addEventListener("keydown", onKeyDown, true);
    return () => window.removeEventListener("keydown", onKeyDown, true);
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
    () => ({ context, open, setOpen, toggle, register, ask }),
    [context, open, toggle, register, ask],
  );

  return <QuickAskContext.Provider value={value}>{children}</QuickAskContext.Provider>;
}

/** 无 Provider 时的安全默认值：便于静态渲染、测试与渐进接入，不抛错。 */
const FALLBACK_STORE: QuickAskStore = {
  context: { page: "chat" },
  open: false,
  setOpen: () => undefined,
  toggle: () => undefined,
  ask: () => undefined,
  register: () => () => undefined,
};

export function useQuickAsk(): QuickAskStore {
  return useContext(QuickAskContext) ?? FALLBACK_STORE;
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
          : context.subject_id ? "当前学科" : PAGE_LABELS[context.page]);
  const mastery = typeof context.mastery === "number" && Number.isFinite(context.mastery)
    ? ` · 掌握度 ${Math.round(context.mastery)}%`
    : "";
  return `${label}${mastery}`;
}
