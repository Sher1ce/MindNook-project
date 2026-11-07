# T27 —— 前端重新设计 R1：设计系统 + 应用外壳（Codex 执行）

前置：只改 `frontend/`，**禁止 git commit**。设计方向来自 `design-taste-frontend` 抽签：
**「Editorial greeting」app style（seed 1252195134）**，规则见 `C:\Users\aa159\.agents\skills\design-taste-frontend\references\app-screens.md`。
本任务只做「设计 token + 外壳 + 基础组件 + 资料库页头」，页面批量改造在 R2。

## 0. 方向要点（必须照做，不得混入旧风格）

- 白底 + 一层 #f9fafb 画布；面板白底 + **1px #eaeaea 描边，静止状态无阴影**（只有弹窗/Toast 可阴影）。
- 主色改为**深青 `#1b6e66`**；**全面移除靛蓝/紫（indigo/violet）**。
- 圆角：面板 22px、控件 pill（999px）、行 8-12px。
- 无顶栏；侧栏「开放平面」：白底、右侧 1px 发丝线、宽 240px、导航行距 34px。
- 字体：自托管 Instrument Sans（400/500/600）+ Instrument Serif（400）；中文回退到系统（sans: Microsoft YaHei/PingFang；serif: SimSun/Songti/Noto Serif SC）。
- 页头 = 一个 h1（24px/400，中文可用 serif 仅限「问候语」场景）+ 灰色 12px 说明，**禁止 kicker/eyebrow**。
- 无渐变、无玻璃、无图标彩色底块、无 emoji（学科 emoji 是用户数据，可保留在数据展示处）。
- 数字全部 `font-variant-numeric: tabular-nums`。

## 1. Token（改写 `frontend/src/index.css` + `tailwind.config.js`）

```css
:root{
  --ground:#ffffff; --canvas:#f9fafb; --surface:#f9f9f9;
  --border:#eaeaea; --rule:#f3f3f3; --control-border:#d9d9d6;
  --text:#1f201d; --muted:#636361; --accent:#1b6e66; --accent-ink:#ffffff;
  --positive:#2e7d32; --negative:#b42318; --warning:#92400e;
  --radius-panel:22px; --radius-control:999px; --radius-row:10px;
  --shadow-float:0 8px 24px rgba(20,20,19,.10), 0 2px 6px rgba(20,20,19,.06);
  --sidebar-width:240px; --gap:16px; --pad:20px;
  --fs-title:24px; --fs-greeting:44px; --fs-section:14px; --fs-kpi:32px; --fs-body:14px; --fs-small:12px;
}
```
- Tailwind `theme.extend.colors`: `ground/canvas/surface/line(ink)/muted/accent/positive/negative/warning`；
  `borderRadius`: `panel:22px, control:999px, row:10px`；`boxShadow`: `float`;
  `fontFamily`: `sans: ["Instrument Sans","Microsoft YaHei","PingFang SC",...]`、`serif: ["Instrument Serif","Songti SC","SimSun","Noto Serif SC",serif]`。
- `@font-face` 引用 `/fonts/instrument-sans-400.woff2`、`-500`、`-600`、`/fonts/instrument-serif-400.woff2`（`font-display:swap`；字体已在 `frontend/public/fonts/`）。
- 保留现有 `.markdown` 样式但颜色改 token；`.num` 改为 `font-variant-numeric: tabular-nums`。

## 2. 应用外壳（`components/Sidebar.tsx`、`components/Layout.tsx`）

- 侧栏：`w-60` 白底、`border-r border-line`；顶部品牌区：**自绘 SVG 标记**（不要黑方块+字母；建议用两笔构成的书页/书签形，用 `--accent` 描边），旁边 `AI-learner` 与版本号（12px muted）。
- 导航：分组（学习：资料库/学科/知识点/英语学习；训练：对话/自测/识图/错题本/考试救急/卡片；底部：设置）。组标题 12px muted、sentence case；导航行高 32、间距 2、图标 16px、文字 14px。
- 激活项：**中性灰 pill**（`bg-[#efefed] text-text font-medium rounded-row`），不要彩色左边条、不要彩色背景。
- 底部状态行：后端状态点 + 版本，12px muted。
- 无顶栏：`Layout` 主区 `lg:pl-60`，内容 `max-w-[1200px] px-8 py-8`；页面切换保留现有 fade-up（180ms）。
- 新增 `components/PageHeader.tsx`：props `{title, description?, actions?}`；h1 24/400；description 12px muted；actions 右侧；无 eyebrow。
- 新增 `components/StatTile.tsx`：label 12px muted + value 32/400 tabular + caption 12px muted；`bg-surface rounded-row` 内边距 16，**无图标、无 delta、无 sparkline**。

## 3. 基础组件（统一到新 token）

- `Button`：primary = `bg-accent text-white rounded-control h-9 px-4 text-sm`，hover 加深 6%；secondary = 白底 `border border-control`；danger = 白底 + 负色文字；三态（hover/active/focus-visible/disabled）齐全；`active:scale-[0.98]` 150ms。
- `Card`：`bg-white border border-line rounded-panel`，**无 shadow**；`interactive` 时 hover 只换 `border-color` 到 `#d9d9d6`（不做位移）。
- `Modal`：`rounded-panel bg-white shadow-float`；标题区 24px 内边距；关闭按钮 ghost。
- `Toast`：`bg-white shadow-float border border-line rounded-row`；图标用 lucide（CheckCircle2 / AlertCircle）。
- `Badge`：`rounded-control bg-surface text-muted`（状态色仅：positive/negative/warning 三档浅底）。
- `EmptyState`：`bg-surface rounded-panel`，图标 24 muted，标题 14/500，说明 12 muted。
- 全部组件内禁止 indigo/violet class。

## 4. 资料库页（LibraryPage）页头试改

- 顶部换成：`PageHeader`（标题「资料库」，说明「收集资料，构建你的学习知识库」，右侧保留「联网搜索」「知识包」按钮）+ **4 个 StatTile**（资料数/知识点数/今日待复习/生词数，数据来自 `/api/stats` 与 `/api/wordbook/stats`，失败时显示 —）。
- 学科胶囊条保留，但改为中性：选中项 `bg-[#efefed] text-text`，未选中 white border-control；删除靛蓝。
- 资料卡片改 `Card`（border、无阴影、圆角 panel）；类型徽章用 Badge。

## 5. 动画（必须随代码交付）

- 页面进入：页头 180ms fade-up，随后首屏统计块与卡片 60ms 阶梯（最多 6 个）。
- 按钮/卡片/导航 hover：只改颜色/边框 150ms；active 缩放 0.98。
- 弹窗 panel-in 220ms、Toast 200ms（沿用现有 keyframes，改缓动为 `cubic-bezier(.23,1,.32,1)`）。
- `prefers-reduced-motion: reduce` 下：保留淡入、去掉位移与缩放。

## 6. 验收

```bat
cd D:\Projects\study-agent\frontend
npx tsc --noEmit
npm run build
```
全绿、`dist/index.html` 更新；grep 确认 `indigo|violet` 在改动文件中为 0。
汇报：token 清单、外壳与组件改动、页面试改效果、构建结果、遗留项。
