import type { CSSProperties } from "react";
import type { KnowledgePointStatus, MasteryStatus } from "../api/types";

/** 六档掌握度，顺序即成长梯度：灰 → 浅蓝 → 蓝 → 绿 → 深绿 → 金。 */
export const masteryStatuses: MasteryStatus[] = [
  "没接触过",
  "见过",
  "能跟做",
  "能独立做",
  "熟练稳定",
  "能讲明白",
];

const legacyStatuses: Record<string, MasteryStatus> = {
  未接触: "没接触过",
  初步理解: "见过",
  掌握中: "能跟做",
  基本掌握: "能独立做",
  熟练掌握: "熟练稳定",
};

export interface MasteryMeta {
  /** 该档主色（文字 / 圆点），由 index.css 的主题 token 提供。 */
  ink: string;
  /** 一句话解释这一档意味着什么。 */
  hint: string;
}

export const masteryMeta: Record<MasteryStatus, MasteryMeta> = {
  没接触过: { ink: "var(--mastery-0-ink)", hint: "还没有形成作答或讲解证据" },
  见过: { ink: "var(--mastery-1-ink)", hint: "接触过内容，但还不能独立完成" },
  能跟做: { ink: "var(--mastery-2-ink)", hint: "跟着提示或例题能完成" },
  能独立做: { ink: "var(--mastery-3-ink)", hint: "不依赖提示也能独立做对" },
  熟练稳定: { ink: "var(--mastery-4-ink)", hint: "多次独立做对，表现稳定" },
  能讲明白: { ink: "var(--mastery-5-ink)", hint: "能讲清方法、理由、边界并自举新例" },
};

/** 后端旧数据可能仍返回五级状态，统一映射到六档后再展示。 */
export function normalizeMasteryStatus(value?: KnowledgePointStatus | string | null): MasteryStatus {
  if (value && (masteryStatuses as string[]).includes(value)) return value as MasteryStatus;
  if (value && legacyStatuses[value]) return legacyStatuses[value];
  return "没接触过";
}

export function isMasteryStatus(value: string): value is MasteryStatus {
  return (masteryStatuses as string[]).includes(value);
}

/** 格式化次要的百分比；返回 null 时不渲染，避免出现 NaN%。 */
export function masteryPercent(value?: number | null): string | null {
  if (typeof value !== "number" || !Number.isFinite(value)) return null;
  return `${Math.max(0, Math.min(100, value)).toFixed(0)}%`;
}

export function MasteryBadge({ status, size = "md", className = "" }: {
  status?: KnowledgePointStatus | string | null;
  size?: "sm" | "md";
  className?: string;
}) {
  const normalized = normalizeMasteryStatus(status);
  const meta = masteryMeta[normalized];
  const style: CSSProperties = {
    color: meta.ink,
    backgroundColor: `color-mix(in srgb, ${meta.ink} 10%, var(--ground))`,
    borderColor: `color-mix(in srgb, ${meta.ink} 30%, transparent)`,
  };
  return <span
    className={`mastery-badge inline-flex min-w-0 items-center gap-1.5 rounded-control border font-medium ${size === "sm" ? "px-2 py-0.5" : "px-2.5 py-1"} text-[13px] leading-5 ${className}`}
    style={style}
    title={`掌握档位：${normalized}。${meta.hint}`}
    aria-label={`掌握档位：${normalized}`}
  >
    <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-current" aria-hidden="true" />
    <span className="whitespace-nowrap">{normalized}</span>
  </span>;
}

/** calibrated=false 时出现；undefined 表示旧数据未提供校准字段，不臆测。 */
export function CalibrationMark({ calibrated }: { calibrated?: boolean | null }) {
  if (calibrated !== false) return null;
  const style: CSSProperties = {
    color: "var(--mastery-0-ink)",
    backgroundColor: "color-mix(in srgb, var(--mastery-0-ink) 7%, var(--ground))",
    borderColor: "color-mix(in srgb, var(--mastery-0-ink) 30%, transparent)",
  };
  return <span
    className="mastery-calibration inline-flex items-center gap-1 rounded-control border border-dashed px-2 py-0.5 text-[13px] leading-5"
    style={style}
    title="证据样本还少，档位可能随更多作答调整"
    aria-label="掌握档位待校准"
  >待校准</span>;
}
