import type { AssistantAction, AssistantCitation, AssistantSurface } from "../api/types";
import type { QuickAskState } from "../components/quickAsk/QuickAskContext";

/**
 * Q9 助手的前端路由映射：动作卡与引用都只做「跳转」，不直接写库。
 * target 由服务端生成，这里只把实体引用翻译成站内路由。
 */

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** 首页 / 资料库根路由且没有任何具体上下文时，按 home 入口提问。 */
export function isHomeSurface(context: QuickAskState): boolean {
  if (context.page !== "library") return false;
  if (context.subject_id || context.course_id || context.lesson_id || context.knowledge_point_id || context.question_id) return false;
  return (context.document_ids?.length ?? 0) === 0;
}

export interface ActionLink { href: string; label: string }

/** 建议动作 → 站内路由；写操作（生成笔记）只跳转到笔记库，由用户在那边确认生成。 */
export function actionLink(action: AssistantAction): ActionLink {
  const target = action.target ?? {};
  const first = (...keys: string[]): string | undefined => keys.map((key) => target[key]).find(Boolean);
  switch (action.kind) {
    case "practice":
    case "open_review":
      return { href: "/practice?tab=review", label: action.label };
    case "reteach": {
      const point = first("point_id", "knowledge_point_id");
      return point ? { href: `/knowledge?kp=${encodeURIComponent(point)}`, label: action.label } : { href: "/knowledge", label: action.label };
    }
    case "generate_note":
      return { href: "/notes/archive", label: action.label };
    case "open_document": {
      const doc = first("doc_id", "document_id");
      return doc ? { href: `/library/document/${encodeURIComponent(doc)}`, label: action.label } : { href: "/library", label: action.label };
    }
    case "open_note": {
      const note = first("note_id");
      return note ? { href: `/notes/${encodeURIComponent(note)}`, label: action.label } : { href: "/notes/archive", label: action.label };
    }
    case "open_course": {
      const course = first("course_id");
      return course ? { href: `/courses/${encodeURIComponent(course)}`, label: action.label } : { href: "/courses", label: action.label };
    }
    default:
      return { href: "/library", label: action.label };
  }
}

/** 引用来源 → 站内路由；优先使用服务端权威 document_id，无法定位时退回资料库根。 */
export function citationLink(citation: AssistantCitation): ActionLink {
  const source = (citation.source ?? "").trim();
  const [prefix, ...rest] = source.split(":");
  const value = rest.join(":");
  const docId = citation.document_id?.trim();
  if (prefix === "document" && (docId || value)) {
    return { href: `/library/document/${encodeURIComponent(docId || value)}`, label: "资料" };
  }
  if (prefix === "note" && value) return { href: `/notes/${encodeURIComponent(value)}`, label: "笔记" };
  if (prefix === "point" && value) return { href: `/knowledge?kp=${encodeURIComponent(value)}`, label: "知识点" };
  if (prefix === "mistake" && value) return { href: "/practice?tab=review", label: "错题" };
  if (prefix === "task" && value) return { href: "/practice?tab=today", label: "今日任务" };
  if (prefix === "chunk") {
    return { href: docId ? `/library/document/${encodeURIComponent(docId)}` : "/library", label: "片段" };
  }
  if (prefix === "lesson") {
    return { href: docId ? `/library/document/${encodeURIComponent(docId)}` : "/library", label: "讲次" };
  }
  if (docId) return { href: `/library/document/${encodeURIComponent(docId)}`, label: "资料" };
  if (UUID.test(source)) return { href: `/library/document/${encodeURIComponent(source)}`, label: "资料" };
  return { href: "/library", label: "来源" };
}

/** 主动提醒只展示 ≤3 条（服务端已限 1 条/次，这里仍做兜底）。 */
export function takeHints<T>(hints: T[] | undefined | null, limit = 3): T[] {
  return Array.isArray(hints) ? hints.slice(0, limit) : [];
}

export function surfaceOf(context: QuickAskState): AssistantSurface {
  if (isHomeSurface(context)) return "home";
  if (context.course_id || context.lesson_id) return "course";
  return "course";
}
