import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { App } from "./App";
import { ToastProvider } from "./components/Toast";
import { PaperCompareProvider } from "./components/PaperComparePicker";
import { initTheme } from "./theme";
import "./index.css";
initTheme();
ReactDOM.createRoot(document.getElementById("root")!).render(
  <BrowserRouter>
    <ToastProvider>
      <PaperCompareProvider><App /></PaperCompareProvider>
    </ToastProvider>
  </BrowserRouter>,
);
