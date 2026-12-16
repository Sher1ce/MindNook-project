import { useState, useSyncExternalStore } from "react";
import "../styles/landing.css";
import { AuthModal, DesktopAuth, type AuthMode } from "../components/landing/AuthModal";
import { LandingBentoGrid } from "../components/landing/LandingBentoGrid";
import { LandingEngineShowcase } from "../components/landing/LandingEngineShowcase";
import { LandingHero } from "../components/landing/LandingHero";
import { LandingNavbar } from "../components/landing/LandingNavbar";
import { LandingFooter, LandingPlatforms } from "../components/landing/LandingPlatforms";

const desktopDownloadUrl = "/downloads/MindNook-Windows-Desktop.zip";
const androidDownloadUrl = "/downloads/MindNook-Android.apk";

function isDirectAuthMode() {
  const win = window as Window & { pywebview?: unknown; Capacitor?: unknown };
  if (win.pywebview || win.Capacitor) return true;
  return typeof window.matchMedia === "function" && window.matchMedia("(max-width: 720px)").matches;
}

function subscribeToAuthMode(onReady: () => void) {
  window.addEventListener("pywebviewready", onReady);
  const mq = typeof window.matchMedia === "function" ? window.matchMedia("(max-width: 720px)") : null;
  mq?.addEventListener("change", onReady);
  return () => {
    window.removeEventListener("pywebviewready", onReady);
    mq?.removeEventListener("change", onReady);
  };
}

export function AuthPage() {
  const [mode, setMode] = useState<AuthMode | null>(null);
  const directAuth = useSyncExternalStore(subscribeToAuthMode, isDirectAuthMode);
  const openLogin = () => setMode("login");
  const openRegistration = () => setMode("register");

  if (directAuth) {
    return (
      <div className="landing landing-desktop">
        <main className="landing-desktop-main"><DesktopAuth /></main>
      </div>
    );
  }

  return (
    <div className="landing" id="top">
      <LandingNavbar onLogin={openLogin} onStart={openRegistration} />
      <main>
        <LandingHero onStart={openLogin} downloadUrl={desktopDownloadUrl} />
        <LandingBentoGrid />
        <LandingEngineShowcase />
        <LandingPlatforms onStart={openRegistration} downloadUrl={desktopDownloadUrl} androidDownloadUrl={androidDownloadUrl} />
      </main>
      <LandingFooter />
      {mode && <AuthModal initialMode={mode} onClose={() => setMode(null)} />}
    </div>
  );
}
