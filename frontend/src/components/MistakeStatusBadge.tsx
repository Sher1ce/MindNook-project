import type { CSSProperties } from "react";
import { mistakeStatusMeta, normalizeMistakeStatus } from "../utils/mistakeStates";

/**
 * 错题三态徽章：待验证 / 已订正 / 已复做对。
 * 颜色只取主题 token（警示 / 强调 / 正向），五套皮肤统一生效。
 */
export function MistakeStatusBadge({
  status,
  size = "md",
  className = "",
}: {
  status?: string | null;
  size?: "sm" | "md";
  className?: string;
}) {
  const normalized = normalizeMistakeStatus(status);
  const meta = mistakeStatusMeta[normalized];
  const style: CSSProperties = {
    color: meta.ink,
    backgroundColor: `color-mix(in srgb, ${meta.ink} 10%, var(--ground))`,
    borderColor: `color-mix(in srgb, ${meta.ink} 32%, transparent)`,
  };
  return (
    <span
      className={`mistake-status-badge inline-flex min-w-0 items-center gap-1.5 rounded-control border font-medium ${size === "sm" ? "px-2 py-0.5" : "px-2.5 py-1"} text-[13px] leading-5 ${className}`}
      style={style}
      title={`错题状态：${meta.label}。${meta.hint}`}
      aria-label={`错题状态：${meta.label}`}
    >
      <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-current" aria-hidden="true" />
      <span className="whitespace-nowrap">{meta.label}</span>
    </span>
  );
}
