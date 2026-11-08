export interface IllustrationProps {
  /** 渲染尺寸（px），同时作用于宽高。 */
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
