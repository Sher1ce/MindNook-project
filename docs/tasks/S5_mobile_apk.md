# S5 · 移动端体验升级与 Android APK 客户端（立项任务单）

> 状态：**已立项**（2026-11-27），待云端上线后或用户下令开工时启动。
> 目标：让 MindNook 在手机上达到近似原生 App 的顺手体验，并产出可直接安装的 **Android APK**，与云端 `https://mindnook.cn` 及电脑端数据实时同步。

---

## 一、架构选型（零双端维护成本）

**推荐路线：Capacitor + 复用现有 React/Vite 前端**（不另起 Flutter / React Native 重写一套页面）。

- 复用现有全部 28 项 Agent 工具、KaTeX 公式、五套皮肤、智慧库与 S4 打卡海报；
- 打包为标准 Android 工程（Gradle），可产出签名 Release `.apk`，并按需调用原生能力（相机拍题、保存海报到相册、硬件返回键、状态栏沉浸）。

### 开工前需拍板的 1 个关键选型（壳模式）

| 方案 | 原理 | 优点 | 注意点 |
|---|---|---|---|
| **方案 A（推荐）：云端热更新轻壳** | Capacitor `server.url` 指向 `https://mindnook.cn`（与桌面纯净轻壳思路一致） | 与现有 `mn_session` 同源 Cookie + CSRF 100% 兼容，后端零改动；前端发版手机自动生效，免频繁重装 APK | 弱网/断网时依赖页面缓存与离线提示页 |
| **方案 B：内置静态包 + API 模式** | APK 内打入 `frontend/dist`，请求远端 API | 冷启动极快，UI 资产完全本地化 | 后端需补充移动端 `Bearer Token` 或白名单 CORS/CSRF 放行，前端更新需发新 APK |

---

## 二、分阶段里程碑

### S5-M1 · 移动端原生手感升级（PWA 与 APK 共用）
- **底部 4 格固定导航栏**（`<768px` 展示）：`对话 / 复习 / 拍题 / 资料`，单手拇指切换，配合 `env(safe-area-inset-bottom)` 适配全面屏手势条。
- **拍题识图与录入快捷化**：手机端直呼 `<input accept="image/*" capture="environment">` 调起后置摄像头拍题。
- **软键盘与滚动细节打磨**：真机验证 iOS Safari / Android Chrome 软键盘弹起时不遮挡对话输入框，消息流自动滚底。
- **iOS 安装引导**：为 iPhone Safari 补充「点击底部分享 → 添加到主屏幕」轻量引导。

### S5-M2 · Capacitor Android 工程与原生能力接通
- 新建 `mobile/` 目录初始化 Capacitor Android 工程（包名建议 `cn.mindnook.app`，应用名 `MindNook`，复用现有应用图标与启动屏）。
- 接通核心原生桥接：
  1. **系统返回键（`@capacitor/app`）**：优先关闭弹窗/抽屉或路由后退，首页连按两次退出，避免误退 App；
  2. **相机与相册（`@capacitor/camera`）**：拍题 OCR 与错题拍照直传；
  3. **海报保存与系统分享（`@capacitor/filesystem` + `@capacitor/share`）**：解决 Android WebView 中 `data:` URL `<a download>` 失效问题，让 S4 每日学习海报一键存相册/发微信；
  4. **状态栏与沉浸配色（`@capacitor/status-bar`）**：跟随 MindNook 主题色动态同步状态栏颜色。

### S5-M3 · APK 签名构建与分发上线
- 配置 Release Keystore 签名与版本号同步脚本（支持本机 Android SDK 构建或 GitHub Actions 自动出包）。
- 产出 `dist/downloads/MindNook-Android.apk` 并挂载至云端 `https://mindnook.cn/downloads/MindNook-Android.apk`。
- 在云端登录页（`AuthPage.tsx`）与设置页新增「下载 Android 客户端（APK）」入口与版本检查提示。

---

## 三、出口验收标准

1. **安装与登录**：干净 Android 真机安装 `MindNook-Android.apk`，使用云端账号登录后可长期保持会话，与电脑端资料、错题、打卡实时互通。
2. **核心链路闭环**：真机完整跑通「对话问答（含工具过程与公式）→ 相机拍题 OCR → 错题复习 → 生成并保存 S4 打卡海报 PNG」。
3. **体验底线**：无横向滚动溢出、硬件返回键行为符合直觉、软键盘不遮挡发送按钮、状态栏与安全区无重叠。

---

## 四、环境前置条件（进入 M2 打包 APK 时）

- 本机安装 **JDK 17** 与 **Android SDK**（可通过 Android Studio 或仅装 `cmdline-tools`），或启用 GitHub Actions 云端自动构建 APK（本机零占用）。
