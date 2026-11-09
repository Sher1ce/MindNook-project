import { useEffect, useState } from "react";
import { Outlet, useLocation } from "react-router-dom";
import { pageContextFromPath, useQuickAskRegister } from "./quickAsk/QuickAskContext";
import { api } from "../api/client";
import type { Health } from "../api/types";
import { Sidebar } from "./Sidebar";
import { CommandPalette } from "./CommandPalette";
export function Layout() {
  const { pathname } = useLocation();
  // 所有页面登记基础上下文，页面和详情组件可补充具体对象。
  useQuickAskRegister(pageContextFromPath(pathname), 0);
  const [health, setHealth] = useState<Health | null>(null);
  const [checked, setChecked] = useState(false);
  const [searchOpen, setSearchOpen] = useState(false);
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.shiftKey && !event.altKey && event.key.toLowerCase() === "k") {
        event.preventDefault();
        if (!event.repeat) setSearchOpen(value => !value);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);
  useEffect(() => {
    let live = true;
    const check = () =>
      api
        .health()
        .then((result) => {
          if (live) setHealth(result);
        })
        .catch(() => {
          if (live) setHealth(null);
        })
        .finally(() => {
          if (live) setChecked(true);
        });
    void check();
    const timer = setInterval(check, 30000);
    return () => {
      live = false;
      clearInterval(timer);
    };
  }, []);
  return (
    <>
      <Sidebar health={health} checked={checked} onSearch={() => setSearchOpen(true)} />
      {searchOpen && <CommandPalette onClose={() => setSearchOpen(false)} />}
      <main className="min-h-[calc(100dvh-48px)] min-w-0 bg-canvas md:min-h-screen md:pl-16 lg:pl-60">
        <div className="mx-auto w-full min-w-0 max-w-[1200px] overflow-x-hidden px-4 pb-[calc(var(--mobile-bottom-nav-height,64px)+88px+env(safe-area-inset-bottom))] pt-6 md:px-8 md:pb-28 md:pt-8">
          <div key={pathname} className="page-content min-w-0">
            <Outlet />
          </div>
        </div>
      </main>
    </>
  );
}
