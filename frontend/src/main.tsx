import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { App } from "./App";
import { InstallPrompt } from "./components/InstallPrompt";
import { ToastProvider } from "./components/Toast";
import { PaperCompareProvider } from "./components/PaperComparePicker";
import { QuickAskProvider } from "./components/quickAsk/QuickAskContext";
import { ExamModeProvider } from "./components/exam/ExamMode";
import { QuickAskFab } from "./components/quickAsk/QuickAskFab";
import { QuickAskPanel } from "./components/quickAsk/QuickAskPanel";
import { AuthProvider, useAuth } from "./contexts/AuthContext";
import { initTheme } from "./theme";
import "./index.css";

initTheme();

function AppRoot() {
  const { loading, authEnabled, authenticated, user } = useAuth();
  if (loading || (authEnabled && !authenticated)) {
    return <App />;
  }
  const accountKey = authEnabled ? (user?.user_id ?? "anon") : "local";
  return (
    <PaperCompareProvider key={accountKey}>
      <ExamModeProvider>
        <QuickAskProvider>
          <App />
          <InstallPrompt />
          <QuickAskFab />
          <QuickAskPanel />
        </QuickAskProvider>
      </ExamModeProvider>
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
