import { useEffect, useState } from "react";
import { resolveTheme } from "../theme";

const SPLASH_SEEN_KEY = "mindnook.launch_splash_seen.v1";
/** 从容柔和的启动节奏（参考 ChatGPT 桌面端）：1400ms 轻柔呼吸停留 + 700ms 半透明薄雾融出。 */
const SPLASH_HOLD_MS = 1400;
const SPLASH_EXIT_MS = 700;

/**
 * 启动页品牌徽记（折页光隅 · E-Pro 1）。
 */
const LAUNCH_SPLASH_EMBLEM = (
  <img
    src="/icon.svg"
    alt=""
    width={68}
    height={68}
    draggable={false}
    className="h-[68px] w-[68px] select-none drop-shadow-[0_10px_28px_rgba(30,78,104,0.12)]"
  />
);

function shouldShowSplash(): boolean {
  if (typeof window === "undefined") return false;
  if (typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
    try {
      sessionStorage.setItem(SPLASH_SEEN_KEY, "1");
    } catch {
      // ignore storage errors
    }
    return false;
  }
  try {
    return sessionStorage.getItem(SPLASH_SEEN_KEY) !== "1";
  } catch {
    return false;
  }
}

/**
 * 极简克制启动动画（每会话仅首次打开展示一次，最长 ≤ 1.1s）：
 * - paper 主题：复用柔和 --canvas-ambient 纸墨微雾底
 * - night 主题：纯沉墨 #141413 无渐变
 * - 淡出后立即卸载 DOM，全程不阻塞点击
 */
export function LaunchSplash() {
  const [visible, setVisible] = useState<boolean>(shouldShowSplash);
  const [exiting, setExiting] = useState(false);

  useEffect(() => {
    if (!visible) return;
    try {
      sessionStorage.setItem(SPLASH_SEEN_KEY, "1");
    } catch {
      // ignore storage errors
    }
    const exitTimer = window.setTimeout(() => setExiting(true), SPLASH_HOLD_MS);
    const unmountTimer = window.setTimeout(() => setVisible(false), SPLASH_HOLD_MS + SPLASH_EXIT_MS);
    return () => {
      window.clearTimeout(exitTimer);
      window.clearTimeout(unmountTimer);
    };
  }, [visible]);

  if (!visible) return null;

  const isNight = resolveTheme() === "night";

  return (
    <div
      aria-hidden="true"
      className={`pointer-events-none fixed inset-x-0 bottom-0 top-[var(--desktop-titlebar-height)] z-[75] flex select-none flex-col items-center justify-center ${
        isNight ? "" : "backdrop-blur-md"
      } ${exiting ? "mn-splash-exit" : ""}`}
      style={
        isNight
          ? { backgroundColor: "#141413", backgroundImage: "none" }
          : {
              backgroundColor: "rgba(255, 255, 255, 0.90)",
              backgroundImage:
                "radial-gradient(64% 58% at 14% 18%, rgba(218, 236, 245, 0.58) 0%, transparent 72%), " +
                "radial-gradient(70% 62% at 88% 88%, rgba(246, 236, 214, 0.62) 0%, transparent 74%), " +
                "radial-gradient(50% 44% at 50% 48%, rgba(255, 255, 255, 0.88) 0%, transparent 70%)",
            }
      }
    >
      <div className="flex flex-col items-center gap-4">
        <div className="mn-splash-mark flex h-20 w-20 items-center justify-center">
          {LAUNCH_SPLASH_EMBLEM}
        </div>
        <span className="mn-splash-wordmark font-display text-[22px] font-normal tracking-[-0.01em] text-text/80">
          MindNook
        </span>
      </div>
    </div>
  );
}
