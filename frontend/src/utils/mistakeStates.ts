import type { MistakeState, MistakeStatus } from "../api/types";
import { formatLearningTime } from "./learning";

/** 三态顺序：待验证 → 已订正 → 已复做对。 */
export const mistakeStatusOrder: MistakeStatus[] = ["pending", "corrected", "redo_passed"];

export interface MistakeStatusMeta {
  label: string;
  /** 主色由主题 token 提供，组件按皮肤 ground 混出底色。 */
  ink: string;
  hint: string;
}

export const mistakeStatusMeta: Record<MistakeStatus, MistakeStatusMeta> = {
  pending: {
    label: "待验证",
    ink: "var(--warning)",
    hint: "已判定答错，等待写清错因与订正方法。",
  },
  corrected: {
    label: "已订正",
    ink: "var(--status-corrected)",
    hint: "已提交错因与订正；次日满 24 小时独立重做通过后才会升级。",
  },
  redo_passed: {
    label: "已复做对",
    ink: "var(--positive)",
    hint: "已通过满足时间与独立性要求的新作答证据，本轮闭环完成。",
  },
};

const statusAliases: Record<string, MistakeStatus> = {
  pending: "pending",
  corrected: "corrected",
  redo_passed: "redo_passed",
  "redo-passed": "redo_passed",
  redone: "redo_passed",
  passed: "redo_passed",
};

/** 未知状态按待验证处理，避免把旧数据误说成已掌握。 */
export function normalizeMistakeStatus(value?: string | null): MistakeStatus {
  if (value && statusAliases[value]) return statusAliases[value];
  return "pending";
}

export function mistakeStatusLabel(value?: string | null): string {
  return mistakeStatusMeta[normalizeMistakeStatus(value)].label;
}

/** 详情优先用接口补的题干，其次原始快照。 */
export function mistakeStem(mistake: MistakeState | null | undefined): string {
  const stem = mistake?.stem?.trim() || mistake?.origin_snapshot?.stem?.trim();
  return stem || "题干未保存，可在原题中查看";
}

/** 资料名 + 页码 / 片段；没有来源时返回可读的待补文案。 */
export function mistakeSourceText(source: MistakeState["source"] | null | undefined): string {
  if (!source) return "来源待补";
  const title = source.label?.trim() || source.doc_title?.trim()
    || (source.doc_id ? `资料 ${source.doc_id.slice(0, 8)}` : "");
  const parts: string[] = [];
  if (title) parts.push(title);
  if (typeof source.page_no === "number" && Number.isFinite(source.page_no)) parts.push(`第 ${source.page_no} 页`);
  if (source.chunk_id) parts.push(`片段 ${source.chunk_id.slice(0, 16)}`);
  return parts.length ? parts.join(" · ") : "来源待补";
}

/** 后端给跳页链接时优先使用；否则退回资料库中打开该资料。 */
export function mistakeSourceHref(source: MistakeState["source"] | null | undefined): string | null {
  if (!source) return null;
  if (source.url) return source.url;
  if (source.doc_id) {
    const page = typeof source.page_no === "number" ? `#page=${source.page_no}` : "";
    return `/library?document=${encodeURIComponent(source.doc_id)}${page}`;
  }
  return null;
}

export function formatMistakeTime(value?: string | null): string {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return formatLearningTime(value);
}

export function mistakePointLabels(mistake: MistakeState | null | undefined): string[] {
  const names = mistake?.point_names?.filter((name) => name.trim()) ?? [];
  if (names.length) return names;
  return mistake?.point_ids?.filter((key) => key.trim()) ?? [];
}

export interface RedoTiming {
  at: Date | null;
  /** 只有服务端给出 redo_at 且已到点才为 true；不按 corrected_at 猜。 */
  due: boolean;
  atLabel: string;
  hint: string;
}

function humanizeWait(minutes: number): string {
  if (minutes < 60) return `${Math.max(1, Math.ceil(minutes))} 分钟`;
  const hours = minutes / 60;
  if (hours < 24) return `${Math.ceil(hours * 10) / 10} 小时`;
  return `${Math.ceil(hours / 24)} 天`;
}

/** 订正后的可重做时间：满 24 小时且与订正不在同一北京时间学习日。 */
export function redoTiming(mistake: MistakeState | null | undefined, now = Date.now()): RedoTiming {
  const raw = mistake?.redo_at;
  if (!raw) {
    return {
      at: null,
      due: false,
      atLabel: "",
      hint: "订正后服务端会给出可重做时间；须满 24 小时且与订正不在同一学习日。",
    };
  }
  const at = new Date(raw);
  if (Number.isNaN(at.getTime())) {
    return {
      at: null,
      due: false,
      atLabel: "",
      hint: "可重做时间格式异常，请刷新后再看。",
    };
  }
  const due = at.getTime() <= now;
  const wait = Math.max(0, Math.ceil((at.getTime() - now) / 60000));
  return {
    at,
    due,
    atLabel: formatMistakeTime(raw),
    hint: due
      ? "已到可重做时间：独立重做同一题并通过服务端核验后，才会变为「已复做对」。"
      : `还需等待约 ${humanizeWait(wait)}；须满 24 小时且与订正不在同一学习日。`,
  };
}

export function attemptRefLabel(kind?: string | null): string {
  switch (kind) {
    case "manual":
      return "手录错题";
    case "quiz_attempt":
      return "自测作答";
    case "review_history":
      return "错题复习";
    case "learning_event":
      return "学习记录";
    default:
      return "作答记录";
  }
}

export interface RedoEntry {
  href: string;
  label: string;
  hint: string;
}

/** 已订正后的重做入口：按最近错答来源回到对应练习流程。 */
export function redoEntry(mistake: MistakeState): RedoEntry {
  const kind = mistake.last_attempt_ref?.kind ?? mistake.origin_ref?.kind ?? "";
  if (kind === "quiz_attempt") {
    return {
      href: "/practice?tab=quiz",
      label: "去自测重做",
      hint: "在自测中独立重做同一题，回来刷新查看核验结果。",
    };
  }
  return {
    href: "/practice?tab=review",
    label: "去复习重做",
    hint: "在错题复习中独立重做同一题，回来刷新查看核验结果。",
  };
}
