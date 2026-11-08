import { a11yProps, illustrationClass, illustrationStyle, type IllustrationProps } from "./types";

interface StarBurstProps extends IllustrationProps {
  /** 主星颜色；默认用主题的 star token。 */
  color?: string;
  /** 卡通描边；默认无描边，便于做小装饰。 */
  outlined?: boolean;
}

/** 星星 / 闪光：XP、徽章、空态与庆祝的通用装饰。 */
export function StarBurst({ size = 24, className, title, color = "var(--star, #ffca3a)", outlined = true }: StarBurstProps) {
  const outline = outlined ? "var(--illus-outline, #23262b)" : "none";
  const strokeWidth = outlined ? "var(--illus-stroke-detail, 3)" : 0;
  return (
    <svg
      viewBox="0 0 64 64"
      style={illustrationStyle(size)}
      className={illustrationClass(className)}
      fill="none"
      {...a11yProps(title)}
    >
      {title && <title>{title}</title>}
      <path
        d="M31 4c2.6 16 9.4 23.4 25 26-15.6 2.6-22.4 10-25 26-2.6-16-9.4-23.4-25-26 15.6-2.6 22.4-10 25-26Z"
        fill={color}
        stroke={outline}
        strokeWidth={strokeWidth}
        strokeLinejoin="round"
      />
      <path
        d="M52 40c1 6 3.4 8.6 9 9.6-5.6 1-8 3.6-9 9.6-1-6-3.4-8.6-9-9.6 5.6-1 8-3.6 9-9.6Z"
        fill={color}
        opacity=".68"
      />
      <path
        d="M46 7c.6 3.6 2 5.4 5.6 6.2-3.6.8-5 2.6-5.6 6.2-.6-3.6-2-5.4-5.6-6.2 3.6-.8 5-2.6 5.6-6.2Z"
        fill={color}
        opacity=".45"
      />
    </svg>
  );
}
