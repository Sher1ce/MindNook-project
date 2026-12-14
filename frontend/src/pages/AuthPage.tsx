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

function isInsideDesktopShell() {
  return Boolean((window as Window & { pywebview?: unknown }).pywebview);
}

function subscribeToDesktopShell(onReady: () => void) {
  window.addEventListener("pywebviewready", onReady);
  return () => window.removeEventListener("pywebviewready", onReady);
}

export function AuthPage() {
  const [mode, setMode] = useState<AuthMode | null>(null);
  const isDesktop = useSyncExternalStore(subscribeToDesktopShell, isInsideDesktopShell);
  const openLogin = () => setMode("login");
  const openRegistration = () => setMode("register");

  if (isDesktop) {
    return (
      <div className="landing landing-desktop">
        <main className="landing-desktop-main"><DesktopAuth /></main>
        <LandingFooter />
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
