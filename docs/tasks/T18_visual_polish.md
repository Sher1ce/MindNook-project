# T18 —— 前端视觉精修与动效（Beta 1.6，Codex 执行）

前置：**只改 `frontend/src/`**，不改后端、不改 API、不改业务逻辑与文案事实，**禁止 git commit**。
设计 token 已就位：`frontend/tailwind.config.js`（`shadow-card/float/toast`、`rounded-card`、`ease-out`、`animate-fade-up/fade-in/panel-in/toast-in`）与 `frontend/src/index.css`（基底排版、选区/滚动条、`.num`、`.hover-lift`、`prefers-reduced-motion`）。**必须复用这些 token，不要另建一套。**

## 一、硬规则（违反即返工）

1. **抬升只声明一次**：卡片用 `shadow-card` 就**不再加 border**；浮层用 `shadow-float`；禁止 `border + shadow` 同时出现（"幽灵卡片"）。
2. **禁止 `transition` / `transition-all`**：必须写属性列表，如 `transition-colors duration-150 ease-out`、
   `transition-[transform,background-color] duration-150 ease-out`。
3. **禁止**：渐变文字、玻璃/模糊装饰、卡片左侧彩色边条（`border-l-2/4` 强调色）、kicker/eyebrow 小标题、嵌套卡片、同尺寸卡片网格作为页面结构、emoji 充当图标（emoji 作为**数据**如学科图标可保留）。
4. **动效只用现成类**：页面进入 `animate-fade-up`、弹窗 `animate-panel-in`、Toast `animate-toast-in`、遮罩动画已在 CSS。
   按压反馈统一 `active:scale-[0.98]`，并发加 `motion-reduce:transition-none motion-reduce:active:scale-100`。
   悬停位移只允许用 `.hover-lift`（已带 `hover:hover` 门控）。
5. **可读性**：正文/次要文字用 `text-slate-800` / `text-slate-500`；**不要用 `text-slate-400` 承载正文信息**（仅图标/分隔线可用）。
   占位符已全局改为 slate-500。所有数字（统计、分数、条数、计时）加 `num` 类。
6. **不新增装饰性内容**：不加 emoji 标签、不加"01/02"编号、不加无意义图标。

## 二、组件层改造

- `components/Card.tsx`：改为 `rounded-card bg-white p-5 shadow-card`（去 border）；新增可选 `interactive?: boolean`，为真时追加 `hover-lift`。
- `components/Button.tsx`：显式过渡 + `active:scale-[0.98]`；primary `bg-indigo-600 hover:bg-indigo-500`；secondary `border border-slate-200 bg-white hover:bg-slate-50`；danger 保持红系；busy/disabled 态不变。
- `components/Modal.tsx`：`rounded-card shadow-float animate-panel-in`；标题区 `px-5 py-4`；关闭按钮 `rounded-lg p-1.5 transition-colors duration-150 ease-out hover:bg-slate-100`；内容区保持。
- `components/Toast.tsx`：去掉 border，改 `shadow-toast animate-toast-in`；按类型加 lucide 图标（成功 `CheckCircle2` emerald、错误 `AlertCircle` red），文案颜色用 `text-slate-800`、图标着色；保留现有关闭按钮与 6s 自动消失。
- `components/Sidebar.tsx`：logo 的 📚 换成 lucide 图标（`BookOpenCheck`）包在 `h-9 w-9 rounded-xl bg-indigo-600 text-white` 方块里；导航项 `py-2.5 gap-2.5 rounded-lg transition-colors duration-150 ease-out`；激活态 `bg-indigo-50 text-indigo-700 font-medium`（**去掉 border-l-2**），hover `bg-slate-50`；底部状态点保留；版本号文案不变。
- `components/Layout.tsx`：主内容包裹 `<div key={pathname} className="animate-fade-up">`（用 `useLocation`），保留 `max-w-6xl px-8 py-6`；背景保持 `bg-slate-50`。
- `components/EmptyState.tsx`：去掉 `border-dashed`（与卡片规则统一），改 `rounded-card bg-slate-100/60 py-12`，图标 `text-slate-400`，文案层级 `font-medium` + `text-slate-500`，保留 action。
- `components/Badge.tsx`：`rounded-md`、`text-xs`、数字加 `num`；颜色保持。
- `components/Spinner.tsx`：加 `motion-reduce:animate-none`。

## 三、页面层统一

对 `pages/` 与页面级组件做机械替换（不改逻辑/文案/布局结构）：

1. 所有 `rounded-xl border border-slate-200 bg-white ... shadow-sm` → `rounded-card bg-white ... shadow-card`；
   仅当该块是表单容器或需要分隔的可直接用 `border` 时，保留 border 但**去掉 shadow**。
2. 所有裸 `transition` → 对应属性过渡；所有 `text-slate-400` 的**正文信息**改 `text-slate-500`。
3. 统计数字/分数/计数加 `num` 类（如考试救急的优先级、写作分数、词数、资料数、错题数）。
4. 列表加载态：把大块裸 Spinner 换成骨架（3~4 行 `animate-pulse rounded-lg bg-slate-200/60`，高度贴合真实行）；按钮内 Spinner 保留。
5. 所有页面标题下方副标题使用 `page-subtitle` 类（现有 `<p className="text-sm text-slate-500">` 等价替换）。
6. 卡片 hover：只有**可点击**的卡片（学科卡、知识点卡、归档卡、词条结果）加 `hover-lift`；纯展示卡片不加。
7. 表格/列表分隔线统一 `border-slate-200/70`，不要每行都套卡片。
8. 弹窗内表单对齐保持，不改字段。

## 四、验收

```bat
cd D:\Projects\study-agent\frontend
npx tsc --noEmit
npm run build
```
全绿、`dist/index.html` 更新。汇报：改了哪些文件、替换了多少处"幽灵卡片"、构建结果、遗留问题。
