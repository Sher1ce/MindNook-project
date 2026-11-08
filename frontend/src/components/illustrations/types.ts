import type { CSSProperties } from "react";

export interface IllustrationProps {
  /** 基准尺寸（px），同时作用于宽高；各皮肤再用 --illus-scale 微调。 */
  size?: number;
  className?: string;
  /** 传入后才算有语义的插画；默认按装饰图对无障碍隐藏。 */
  title?: string;
}

export function a11yProps(title?: string) {
  return title
    ? { role: "img" as const }
    : { role: "presentation" as const, "aria-hidden": true as const };
}

/** 共用 class：颜色、描边、发光都来自 index.css 的 --illus-* 变量。 */
export function illustrationClass(className?: string): string {
  return className ? `illus ${className}` : "illus";
}

/** 基准尺寸 × 皮肤缩放，宽高都用 CSS 变量，避免为每套皮肤复制组件。 */
export function illustrationStyle(size: number): CSSProperties {
  return {
    width: `calc(${size}px * var(--illus-scale, 1))`,
    height: `calc(${size}px * var(--illus-scale, 1))`,
  };
}
