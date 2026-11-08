import { a11yProps, illustrationClass, illustrationStyle, type IllustrationProps } from "./types";

const OUTLINE = "var(--illus-outline, #23262b)";

/** 奖杯：成就、完成一组单词时的奖励插画。 */
export function TrophyIllustration({ size = 96, className, title }: IllustrationProps) {
  return (
    <svg
      viewBox="0 0 120 120"
      style={illustrationStyle(size)}
      className={illustrationClass(className)}
      fill="none"
      {...a11yProps(title)}
    >
      {title && <title>{title}</title>}
      {/* 杯耳 */}
      <path d="M38 30H27c-7.2 0-12 5-12 11.5S19.8 53 27 53h9" stroke={OUTLINE} strokeWidth="var(--illus-stroke-strong, 5.5)" strokeLinecap="round" />
      <path d="M82 30h11c7.2 0 12 5 12 11.5S100.2 53 93 53h-9" stroke={OUTLINE} strokeWidth="var(--illus-stroke-strong, 5.5)" strokeLinecap="round" />
      {/* 杯身 */}
      <path
        d="M37 18h46v15c0 15.5-10.3 27-23 27S37 48.5 37 33Z"
        fill="var(--illus-yellow, #ffc800)"
        stroke={OUTLINE}
        strokeWidth="var(--illus-stroke-main, 4.5)"
        strokeLinejoin="round"
      />
      {/* 杯身星星 */}
      <path
        d="M60 27l3.4 7 7.7 1.1-5.6 5.4 1.3 7.6-6.8-3.6-6.8 3.6 1.3-7.6-5.6-5.4 7.7-1.1Z"
        fill="var(--illus-shine, #ffffff)"
        stroke={OUTLINE}
        strokeWidth="var(--illus-stroke-detail, 2.6)"
        strokeLinejoin="round"
      />
      {/* 杯柱与底座 */}
      <path d="M54 60h12v12H54Z" fill="var(--illus-yellow, #ffc800)" stroke={OUTLINE} strokeWidth="var(--illus-stroke-main, 4.5)" strokeLinejoin="round" />
      <rect x="40" y="78" width="40" height="9" rx="4" fill="var(--illus-yellow, #ffc800)" stroke={OUTLINE} strokeWidth="var(--illus-stroke-main, 4.5)" />
      <rect x="33" y="88" width="54" height="12" rx="5" fill="var(--illus-green, #58cc02)" stroke={OUTLINE} strokeWidth="var(--illus-stroke-main, 4.5)" />
      {/* 光泽 */}
      <path d="M48 25v7M43 32h5" stroke="var(--illus-shine, #ffffff)" strokeWidth="var(--illus-stroke-detail, 3.2)" strokeLinecap="round" opacity=".85" />
      {/* 庆祝星点 */}
      <path
        d="M22 20c.7 4.2 2.7 6.2 7 7-4.3.8-6.3 2.8-7 7-.7-4.2-2.7-6.2-7-7 4.3-.8 6.3-2.8 7-7Z"
        fill="var(--illus-blue, #1cb0f6)"
        stroke={OUTLINE}
        strokeWidth="var(--illus-stroke-detail, 2.4)"
        strokeLinejoin="round"
      />
      <circle cx="100" cy="70" r="3.4" fill="var(--illus-red, #ff4b4b)" stroke={OUTLINE} strokeWidth="var(--illus-stroke-detail, 2.2)" />
      <circle cx="94" cy="14" r="2.8" fill="var(--illus-yellow, #ffc800)" />
    </svg>
  );
}
