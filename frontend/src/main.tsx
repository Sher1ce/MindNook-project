import { Suspense, lazy } from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { App } from "./App";
import { InstallPrompt } from "./components/InstallPrompt";
import { ToastProvider } from "./components/Toast";
import { PaperCompareProvider } from "./components/PaperComparePicker";
import { AgentStreamProvider } from "./components/chat/AgentStreamContext";
import { QuickAskProvider } from "./components/quickAsk/QuickAskContext";
import { ExamModeProvider } from "./components/exam/ExamMode";
import { QuickAskFab } from "./components/quickAsk/QuickAskFab";
import { AuthProvider, useAuth } from "./contexts/AuthContext";
import { initTheme } from "./theme";
import { installDesktopExternalLinkHandler } from "./utils/desktopBridge";
import "./index.css";

const QuickAskPanel = lazy(() =>
  import("./components/quickAsk/QuickAskPanel").then(({ QuickAskPanel }) => ({ default: QuickAskPanel })),
);

initTheme();
installDesktopExternalLinkHandler();

// 部署新版本后若旧页面懒加载分片失效，自动无感刷新拉取最新入口（10 秒内最多触发一次防循环）。
window.addEventListener("vite:preloadError", () => {
  try {
    const key = "mindnook.chunk_reload_at";
    const last = Number(sessionStorage.getItem(key) || "0");
    if (Date.now() - last > 10_000) {
      sessionStorage.setItem(key, String(Date.now()));
      window.location.reload();
    }
  } catch {
    window.location.reload();
  }
});

function AppRoot() {
  const { loading, authEnabled, authenticated, user } = useAuth();
  if (loading || (authEnabled && !authenticated)) {
    return <App />;
  }
  const accountKey = authEnabled ? (user?.user_id ?? "anon") : "local";
  return (
    <PaperCompareProvider key={accountKey}>
      <AgentStreamProvider>
        <ExamModeProvider>
          <QuickAskProvider>
            <App />
            <InstallPrompt />
            <QuickAskFab />
            <Suspense fallback={null}>
              <QuickAskPanel />
            </Suspense>
          </QuickAskProvider>
        </ExamModeProvider>
      </AgentStreamProvider>
    </PaperCompareProvider>
  );
}

ReactDOM.createRoot(document.getElementById("root")!).render(
  <BrowserRouter>
    <ToastProvider>
      <AuthProvider>
        <AppRoot />
      </AuthProvider>
    </ToastProvider>
  </BrowserRouter>,
);
