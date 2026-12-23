import { useEffect, useState } from "react";
import { resolveTheme } from "../theme";

const SPLASH_SEEN_KEY = "mindnook.launch_splash_seen.v1";
/** 展示停留 + 淡出总时长严格控制在 1.1s 内（720ms + 320ms = 1040ms）。 */
const SPLASH_HOLD_MS = 720;
const SPLASH_EXIT_MS = 320;

/**
 * 启动页占位几何徽记（单行替换入口）：
 * 挑好最终图标后，直接替换此常量即可全局生效。
 */
const LAUNCH_SPLASH_EMBLEM = (
  <img
    src="/icon.svg"
    alt=""
    width={56}
    height={56}
    draggable={false}
    className="h-14 w-14 select-none"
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
        exiting ? "mn-splash-exit" : ""
      }`}
      style={
        isNight
          ? { backgroundColor: "#141413", backgroundImage: "none" }
          : { backgroundColor: "var(--canvas)", backgroundImage: "var(--canvas-ambient)" }
      }
    >
      <div className="flex flex-col items-center gap-3">
        <div className="mn-splash-mark flex h-16 w-16 items-center justify-center">
          {LAUNCH_SPLASH_EMBLEM}
        </div>
        <span className="mn-splash-wordmark font-display text-[22px] font-normal tracking-[-0.01em] text-text">
          MindNook
        </span>
      </div>
    </div>
  );
}
