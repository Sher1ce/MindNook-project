import { a11yProps, illustrationClass, illustrationStyle, type IllustrationProps } from "./types";

const OUTLINE = "var(--illus-outline, #23262b)";

/** 连续学习火焰：今日任务卡的连续天数图标。 */
export function FlameStreak({ size = 44, className, title }: IllustrationProps) {
  return (
    <svg
      viewBox="0 0 120 120"
      style={illustrationStyle(size)}
      className={illustrationClass(className)}
      fill="none"
      {...a11yProps(title)}
    >
      {title && <title>{title}</title>}
      {/* 外焰 */}
      <path
        d="M62 5C64 19 71 27 78 36C85 45 89 55 89 65C89 84 76 98 60 98C44 98 31 84 31 65C31 53 37 43 44 35C43 44 45 49 49 52C50 36 54 19 62 5Z"
        fill="var(--illus-orange, #ff9600)"
        stroke={OUTLINE}
        strokeWidth="var(--illus-stroke-main, 4.5)"
        strokeLinejoin="round"
      />
      {/* 内焰 */}
      <path
        d="M60 44c2 11 11 16 11 28 0 10-5 17-11 17s-11-7-11-17c0-8 4-12 8-17 1 5 2 7 3 8 0-8 0-13 0-19Z"
        fill="var(--illus-yellow, #ffc800)"
      />
      {/* 火星 */}
      <circle cx="94" cy="34" r="3.2" fill="var(--star, #ffca3a)" stroke={OUTLINE} strokeWidth="var(--illus-stroke-detail, 2)" />
      <circle cx="102" cy="52" r="2.4" fill="var(--illus-orange, #ff9600)" />
    </svg>
  );
}
