import { useCallback, useEffect, useLayoutEffect, useState, useSyncExternalStore } from "react";
import { NotebookPen } from "lucide-react";
import { resolveTheme } from "../theme";
import {
  closeDesktopWindow,
  hasDesktopWindowControls,
  isDesktopWindowMaximized,
  minimizeDesktopWindow,
  syncDesktopTheme,
  toggleMaximizeDesktopWindow,
} from "../utils/desktopBridge";
import { FocusTimerPill } from "./FocusTimerPill";

interface DesktopTitleBarProps {
  showTools?: boolean;
  scratchpadOpen?: boolean;
  onToggleScratchpad?: () => void;
}

function subscribeToDesktopBridge(onChange: () => void): () => void {
  window.addEventListener("pywebviewready", onChange);
  return () => window.removeEventListener("pywebviewready", onChange);
}

function getDesktopControlsSnapshot(): boolean {
  return hasDesktopWindowControls();
}

/**
 * Windows 桌面端（PyWebView2 frameless 模式）无缝一体化顶栏。
 * 普通浏览器访问时 hasDesktopWindowControls() 为 false，完全不渲染。
 */
export function DesktopTitleBar({
  showTools = false,
  scratchpadOpen = false,
  onToggleScratchpad,
}: DesktopTitleBarProps) {
  const enabled = useSyncExternalStore(
    subscribeToDesktopBridge,
    getDesktopControlsSnapshot,
    () => false,
  );
  const [maximized, setMaximized] = useState(false);

  useLayoutEffect(() => {
    const root = document.documentElement;
    if (!enabled) {
      root.style.setProperty("--desktop-titlebar-height", "0px");
      return;
    }
    root.style.setProperty("--desktop-titlebar-height", "36px");
    return () => {
      root.style.setProperty("--desktop-titlebar-height", "0px");
    };
  }, [enabled]);

  useEffect(() => {
    if (!enabled) return;
    syncDesktopTheme(resolveTheme());
    let active = true;
    const refreshMaximized = () => {
      void isDesktopWindowMaximized().then((next) => {
        if (active) setMaximized(next);
      });
    };
    refreshMaximized();
    window.addEventListener("resize", refreshMaximized);
    return () => {
      active = false;
      window.removeEventListener("resize", refreshMaximized);
    };
  }, [enabled]);

  const handleToggleMaximize = useCallback(() => {
    void toggleMaximizeDesktopWindow().then((next) => setMaximized(next));
  }, []);

  if (!enabled) return null;

  return (
    <header
      aria-label="窗口标题栏"
      className="desktop-titlebar fixed inset-x-0 top-0 z-[60] flex h-9 select-none items-center justify-between text-text"
    >
      <div className="pywebview-drag-region flex h-full items-center gap-2 pl-3 pr-2">
        <img
          src="/icon.svg"
          alt=""
          width={16}
          height={16}
          draggable={false}
          className="h-4 w-4 shrink-0 select-none"
        />
        <span className="text-[12px] font-medium tracking-tight text-muted">MindNook</span>
      </div>

      <div
        className="pywebview-drag-region h-full min-w-0 flex-1"
        onDoubleClick={handleToggleMaximize}
      />

      {showTools && (
        <div
          onMouseDown={(event) => event.stopPropagation()}
          className="flex h-full shrink-0 items-center gap-1.5 pr-1.5"
        >
          <FocusTimerPill compact />
          {onToggleScratchpad && (
            <button
              type="button"
              aria-pressed={scratchpadOpen}
              aria-label="打开或收起演草纸"
              title="演草纸 (Ctrl+Shift+S / Alt+N)"
              onClick={onToggleScratchpad}
              className={`mn-press inline-flex h-6 items-center gap-1 rounded-full border px-2 text-[11px] transition-colors ${
                scratchpadOpen
                  ? "border-accent/35 bg-accent-soft font-medium text-accent"
                  : "border-line bg-ground/90 text-muted hover:border-control hover:text-text"
              }`}
            >
              <NotebookPen size={12} aria-hidden="true" />
              <span>演草纸</span>
            </button>
          )}
          <span aria-hidden="true" className="ml-1 h-3.5 w-px bg-line" />
        </div>
      )}

      <div className="flex h-full shrink-0 items-center">
        <button
          type="button"
          aria-label="最小化窗口"
          title="最小化"
          onMouseDown={(event) => event.stopPropagation()}
          onClick={() => void minimizeDesktopWindow()}
          className="flex h-9 w-11 items-center justify-center text-muted transition-colors hover:bg-surface hover:text-text"
        >
          <svg width="11" height="11" viewBox="0 0 11 11" fill="none" aria-hidden="true">
            <path d="M1.5 5.5H9.5" stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" />
          </svg>
        </button>

        <button
          type="button"
          aria-label={maximized ? "还原窗口" : "最大化窗口"}
          title={maximized ? "还原" : "最大化"}
          onMouseDown={(event) => event.stopPropagation()}
          onClick={handleToggleMaximize}
          className="flex h-9 w-11 items-center justify-center text-muted transition-colors hover:bg-surface hover:text-text"
        >
          {maximized ? (
            <svg width="11" height="11" viewBox="0 0 11 11" fill="none" aria-hidden="true">
              <path
                d="M3.2 3.2V1.8C3.2 1.58 3.38 1.4 3.6 1.4H9.2C9.42 1.4 9.6 1.58 9.6 1.8V7.4C9.6 7.62 9.42 7.8 9.2 7.8H7.8"
                stroke="currentColor"
                strokeWidth="1.15"
              />
              <rect
                x="1.4"
                y="3.2"
                width="6.4"
                height="6.4"
                rx="0.6"
                stroke="currentColor"
                strokeWidth="1.15"
              />
            </svg>
          ) : (
            <svg width="11" height="11" viewBox="0 0 11 11" fill="none" aria-hidden="true">
              <rect
                x="1.6"
                y="1.6"
                width="7.8"
                height="7.8"
                rx="0.8"
                stroke="currentColor"
                strokeWidth="1.15"
              />
            </svg>
          )}
        </button>

        <button
          type="button"
          aria-label="关闭窗口"
          title="关闭"
          onMouseDown={(event) => event.stopPropagation()}
          onClick={() => void closeDesktopWindow()}
          className="flex h-9 w-11 items-center justify-center text-muted transition-colors hover:bg-cinnabar hover:text-cinnabar-ink"
        >
          <svg width="11" height="11" viewBox="0 0 11 11" fill="none" aria-hidden="true">
            <path
              d="M2.2 2.2L8.8 8.8M8.8 2.2L2.2 8.8"
              stroke="currentColor"
              strokeWidth="1.2"
              strokeLinecap="round"
            />
          </svg>
        </button>
      </div>
    </header>
  );
}
