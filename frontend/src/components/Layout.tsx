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
      <main className="ml-16 min-h-screen bg-slate-50 lg:ml-56">
        <div className="mx-auto max-w-6xl px-8 py-6">
          <div key={pathname} className="animate-fade-up">
            <Outlet />
          </div>
        </div>
      </main>
    </>
  );
}
