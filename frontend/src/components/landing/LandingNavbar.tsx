import { useSyncExternalStore } from "react";
import { ArrowUpRight, Moon, Sun } from "lucide-react";
import { resolveTheme, setTheme } from "../../theme";

const links = [
  { id: "capabilities", label: "核心能力" },
  { id: "react-engine", label: "ReAct 引擎" },
  { id: "platforms", label: "全端协同" },
];

function subscribeToTheme(onChange: () => void) {
  const observer = new MutationObserver(onChange);
  observer.observe(document.documentElement, { attributeFilter: ["data-theme"] });
  return () => observer.disconnect();
}

export function LandingNavbar({ onLogin, onStart }: { onLogin: () => void; onStart: () => void }) {
  const isNight = useSyncExternalStore(subscribeToTheme, resolveTheme) === "night";
  const ThemeIcon = isNight ? Sun : Moon;

  return (
    <header className="landing-nav">
      <div className="landing-wrap landing-nav-inner">
        <a href="#top" className="landing-brand" aria-label="MindNook，返回顶部">
          <img src="/icon.svg" alt="" width={32} height={32} />
          <span>MindNook</span>
          <span className="landing-version" aria-hidden="true">v3.0</span>
        </a>
        <nav className="landing-nav-links" aria-label="产品导航">
          {links.map(({ id, label }) => <a key={id} href={`#${id}`}>{label}</a>)}
        </nav>
        <div className="landing-nav-actions">
          <button
            type="button"
            className="landing-icon-button"
            role="switch"
            aria-checked={isNight}
            aria-label="夜幕主题"
            title={isNight ? "切换至纸墨" : "切换至夜幕"}
            onClick={() => setTheme(isNight ? "paper" : "night")}
          >
            <ThemeIcon size={18} aria-hidden="true" />
          </button>
          <button type="button" className="landing-button landing-button-ghost" onClick={onLogin}>登录</button>
          <button type="button" className="landing-button landing-button-primary landing-nav-start" onClick={onStart}>
            开始使用 <ArrowUpRight size={16} aria-hidden="true" />
          </button>
        </div>
      </div>
    </header>
  );
}
