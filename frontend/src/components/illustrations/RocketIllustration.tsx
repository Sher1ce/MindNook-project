import { a11yProps, illustrationClass, illustrationStyle, type IllustrationProps } from "./types";

/** 火箭：资料库「今日任务 / 开始闯关」的闯关意象。 */
export function RocketIllustration({ size = 96, className, title }: IllustrationProps) {
  return (
    <svg
      viewBox="0 0 120 120"
      style={illustrationStyle(size)}
      className={illustrationClass(className)}
      fill="none"
      {...a11yProps(title)}
    >
      {title && <title>{title}</title>}
      {/* 速度线 */}
      <path d="M13 76l11-4M10 92l10-2" stroke="var(--illus-outline, #23262b)" strokeWidth="var(--illus-stroke-line, 3)" strokeLinecap="round" opacity=".35" />
      {/* 尾焰 */}
      <path
        d="M53 90c0 13 7 21 7 21s7-8 7-21c0-7-3-12-7-17-4 5-7 10-7 17Z"
        fill="var(--illus-orange, #ff9600)"
        stroke="var(--illus-outline, #23262b)"
        strokeWidth="var(--illus-stroke-main, 4.5)"
        strokeLinejoin="round"
      />
      <path
        d="M57 95c0 8 3 13 3 13s3-5 3-13c0-4-1-7-3-9-2 2-3 5-3 9Z"
        fill="var(--illus-yellow, #ffc800)"
      />
      {/* 尾翼 */}
      <path d="M42 63c-9 5-15 15-17 27 10-1 18-6 23-13Z" fill="var(--illus-green, #58cc02)" stroke="var(--illus-outline, #23262b)" strokeWidth="var(--illus-stroke-main, 4.5)" strokeLinejoin="round" />
      <path d="M78 63c9 5 15 15 17 27-10-1-18-6-23-13Z" fill="var(--illus-green, #58cc02)" stroke="var(--illus-outline, #23262b)" strokeWidth="var(--illus-stroke-main, 4.5)" strokeLinejoin="round" />
      {/* 箭体 */}
      <path
        d="M60 11c17 10 26 28 26 47 0 15-8 27-18 34H52c-10-7-18-19-18-34 0-19 9-37 26-47Z"
        fill="var(--illus-paper, #ffffff)"
        stroke="var(--illus-outline, #23262b)"
        strokeWidth="var(--illus-stroke-main, 4.5)"
        strokeLinejoin="round"
      />
      {/* 鼻锥 */}
      <path d="M60 11c8 5 14 13 18 23H42c4-10 10-18 18-23Z" fill="var(--illus-red, #ff4b4b)" stroke="var(--illus-outline, #23262b)" strokeWidth="var(--illus-stroke-main, 4.5)" strokeLinejoin="round" />
      {/* 舷窗 */}
      <circle cx="60" cy="48" r="13" fill="var(--illus-blue, #1cb0f6)" stroke="var(--illus-outline, #23262b)" strokeWidth="var(--illus-stroke-main, 4.5)" />
      <circle cx="55" cy="43" r="3.6" fill="var(--illus-shine, #ffffff)" opacity=".9" />
      {/* 小星星 */}
      <path
        d="M94 24c1 5 3 8 8 9-5 1-7 4-8 9-1-5-3-8-8-9 5-1 7-4 8-9Z"
        fill="var(--illus-yellow, #ffc800)"
        stroke="var(--illus-outline, #23262b)"
        strokeWidth="var(--illus-stroke-detail, 2.5)"
        strokeLinejoin="round"
      />
    </svg>
  );
}
