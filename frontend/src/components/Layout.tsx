import { useEffect, useState } from "react";
import { Outlet, useLocation } from "react-router-dom";
import { api } from "../api/client";
import type { Health } from "../api/types";
import { Sidebar } from "./Sidebar";
export function Layout() {
  const { pathname } = useLocation();
  const [health, setHealth] = useState<Health | null>(null);
  const [checked, setChecked] = useState(false);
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
      <Sidebar health={health} checked={checked} />
      <main className="min-h-[calc(100dvh-48px)] min-w-0 bg-canvas md:min-h-screen md:pl-16 lg:pl-60">
        <div className="mx-auto max-w-[1200px] px-4 pb-32 pt-6 md:px-8 md:py-8">
          <div key={pathname} className="page-content min-w-0">
            <Outlet />
          </div>
        </div>
      </main>
    </>
  );
}
