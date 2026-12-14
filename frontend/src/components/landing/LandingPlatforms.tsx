import { ArrowRight, Cloud, Download, Globe, Monitor, Smartphone } from "lucide-react";

export function LandingFooter() {
  return (
    <footer className="landing-footer">
      <div className="landing-wrap landing-footer-inner">
        <span>© 2026 MindNook</span>
        <a href="https://beian.miit.gov.cn/" target="_blank" rel="noopener noreferrer">渝ICP备2026031528号</a>
      </div>
    </footer>
  );
}

export function LandingPlatforms({
  onStart,
  downloadUrl,
  androidDownloadUrl,
}: {
  onStart: () => void;
  downloadUrl: string;
  androidDownloadUrl: string;
}) {
  return (
    <div className="landing-wrap landing-section">
      <section id="platforms" aria-labelledby="landing-platforms-heading">
        <header className="landing-section-heading">
          <p className="landing-kicker">全端协同</p>
          <h2 id="landing-platforms-heading">换一台设备，接着学。</h2>
          <p>同一个账号，随时继续上一次的阅读、练习与复习。</p>
        </header>
        <div className="landing-platform-grid">
          <article className="landing-platform">
            <Globe className="landing-platform-icon" size={27} strokeWidth={1.5} aria-hidden="true" />
            <h3>Web 工作台</h3>
            <p>打开浏览器即可使用，资料与学习进度在云端实时同步。</p>
            <div className="landing-platform-detail"><Cloud size={16} aria-hidden="true" /> 云端实时同步</div>
          </article>
          <article className="landing-platform">
            <Monitor className="landing-platform-icon" size={27} strokeWidth={1.5} aria-hidden="true" />
            <h3>Windows 桌面端</h3>
            <p>下载纯净桌面客户端，解压即可使用，同一个 MindNook 账号直接登录。</p>
            <a className="landing-platform-detail landing-inline-link" href={downloadUrl} download>
              <Download size={16} aria-hidden="true" /> 下载 ZIP
            </a>
          </article>
          <article className="landing-platform">
            <Smartphone className="landing-platform-icon" size={27} strokeWidth={1.5} aria-hidden="true" />
            <h3>Android 客户端</h3>
            <p>为移动阅读与碎片时间复习设计的客户端，下载 APK 即可直接安装使用。</p>
            <a className="landing-platform-detail landing-inline-link" href={androidDownloadUrl} download>
              <Download size={16} aria-hidden="true" /> 下载 APK
            </a>
          </article>
        </div>
      </section>
      <section className="landing-close-banner" aria-labelledby="landing-close-heading">
        <div>
          <h2 id="landing-close-heading">从第一份资料开始。</h2>
          <p>登录已有账号，或凭内测邀请码创建自己的学习空间。</p>
        </div>
        <button type="button" className="landing-button landing-button-primary" onClick={onStart}>
          开始使用 <ArrowRight size={18} aria-hidden="true" />
        </button>
      </section>
    </div>
  );
}
