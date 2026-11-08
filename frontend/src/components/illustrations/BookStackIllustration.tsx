import { a11yProps, illustrationClass, illustrationStyle, type IllustrationProps } from "./types";

const OUTLINE = "var(--illus-outline, #23262b)";

/** 书本叠放：学科 / 资料卡右上角的小装饰。 */
export function BookStackIllustration({ size = 64, className, title }: IllustrationProps) {
  return (
    <svg
      viewBox="0 0 120 120"
      style={illustrationStyle(size)}
      className={illustrationClass(className)}
      fill="none"
      {...a11yProps(title)}
    >
      {title && <title>{title}</title>}
      {/* 底层：蓝书 */}
      <g transform="rotate(-5 60 88)">
        <rect x="15" y="76" width="90" height="25" rx="8" fill="var(--illus-blue, #1cb0f6)" stroke={OUTLINE} strokeWidth="var(--illus-stroke-main, 4.5)" />
        <rect x="69" y="83" width="26" height="4.5" rx="2.2" fill="var(--illus-shine, #ffffff)" opacity=".55" />
      </g>
      {/* 中层：黄书 */}
      <g transform="rotate(4 60 63)">
        <rect x="21" y="52" width="80" height="23" rx="7" fill="var(--illus-yellow, #ffc800)" stroke={OUTLINE} strokeWidth="var(--illus-stroke-main, 4.5)" />
        <circle cx="33" cy="63.5" r="3.2" fill={OUTLINE} opacity=".32" />
        <rect x="68" y="60" width="22" height="4" rx="2" fill="var(--illus-shine, #ffffff)" opacity=".6" />
      </g>
      {/* 顶层：绿书 + 书签 */}
      <g transform="rotate(-3 60 37)">
        <rect x="27" y="29" width="68" height="21" rx="6" fill="var(--illus-green, #58cc02)" stroke={OUTLINE} strokeWidth="var(--illus-stroke-main, 4.5)" />
        <path d="M58 30h9v20l-4.5-5.5L58 50Z" fill="var(--illus-red, #ff4b4b)" stroke={OUTLINE} strokeWidth="var(--illus-stroke-line, 3)" strokeLinejoin="round" />
        <path d="M76 36l2 4.2 4.6.7-3.3 3.2.8 4.6-4.1-2.2-4.1 2.2.8-4.6-3.3-3.2 4.6-.7Z" fill="var(--illus-shine, #ffffff)" opacity=".85" />
      </g>
      {/* 闪光 */}
      <path
        d="M97 46c.8 3.4 2.2 5 5.6 5.8-3.4.8-4.8 2.4-5.6 5.8-.8-3.4-2.2-5-5.6-5.8 3.4-.8 4.8-2.4 5.6-5.8Z"
        fill="var(--star, #ffca3a)"
        stroke={OUTLINE}
        strokeWidth="var(--illus-stroke-detail, 2.2)"
        strokeLinejoin="round"
      />
    </svg>
  );
}
