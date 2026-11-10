import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { App } from "./App";
import { InstallPrompt } from "./components/InstallPrompt";
import { ToastProvider } from "./components/Toast";
import { PaperCompareProvider } from "./components/PaperComparePicker";
import { QuickAskProvider } from "./components/quickAsk/QuickAskContext";
import { QuickAskFab } from "./components/quickAsk/QuickAskFab";
import { QuickAskPanel } from "./components/quickAsk/QuickAskPanel";
import { initTheme } from "./theme";
import "./index.css";
initTheme();
ReactDOM.createRoot(document.getElementById("root")!).render(
  <BrowserRouter>
    <ToastProvider>
      <PaperCompareProvider>
        <QuickAskProvider>
          <App />
          <InstallPrompt />
          <QuickAskFab />
          <QuickAskPanel />
        </QuickAskProvider>
      </PaperCompareProvider>
    </ToastProvider>
  </BrowserRouter>,
);
