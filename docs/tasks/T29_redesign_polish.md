# T29 —— 前端改版收尾：移动端 + 字号 + 按钮层级（Codex 执行）

前置：只改 `frontend/src/`，**禁止 git commit**。设计检查器结果：0 FAIL，2 WARN（tiny-text 64%、panel-void 1 处）。

## 1. 移动端（≤768px）折叠为顶栏

按 app-screens 规则：窄屏不再保留图标栏，改为：
- 顶部 48px 条：左「菜单」按钮（lucide `Menu`）+ 当前页面名（14/500）+ 右侧最多一个操作（无则空）。
- 点击菜单：全屏抽屉（白底）显示导航分组、状态行；点击任一项后关闭并跳转；Esc/遮罩关闭；焦点管理（打开时聚焦关闭按钮，关闭后归还焦点）。
- 桌面（≥1024px）保持现有 240px 侧栏；768–1023px 保留图标栏（现状）。
- 主内容 `px-4`（手机）/`px-8`（桌面）；统计块手机 2×2；学科胶囊条横向可滚动（`overflow-x-auto` + 隐藏滚动条视觉但可滑）。
- 所有页面在 390px 下不得横向溢出（检查 `document.scrollWidth <= innerWidth`）。

## 2. 字号（tiny-text WARN）

检查器：64% 文字 <13px。目标 `<13px 占比 ≤40%`：
- 正文/列表主文字：14 → 15px（重要页面：对话消息、写作报告、错题、资料卡片标题保持 14-15）。
- 标签/次信息：12 → 13px（导航组标题、卡片元信息、徽章除外；徽章可 12）。
- 页头 description：12 → 13。
- 保持 `.num` 表格数字对齐。

## 3. 按钮层级（写作页）

- 「AI 出题 / 自己出题」是**模式切换**：改为中性分段控件（`bg-surface rounded-control p-1`，选中项白底 + 边框 + ink 文字），不要用 accent 填充。
- 「生成题目」是唯一主操作：accent 填充 pill。
- 全站检查：每屏最多一个 accent 填充按钮可见；次级操作一律 ghost/outline。

## 4. panel-void（卡片空白带）

资料库卡片在格子中被拉伸产生 48px 空白：卡片网格改 `items-start`，卡片不再等高拉伸；或内容少的卡片保持自身高度。

## 5. 动画层补足

- 首屏统计块与资料卡片：60ms 阶梯 fade-up（最多 6 个，仅首次挂载）。
- 卡片/行 hover：只改 `border-color` 或 `bg-surface`，150ms。
- 抽屉：`animate-panel-in`（220ms 强 ease-out）；遮罩 `fade-in`。
- `prefers-reduced-motion` 下保留淡入、去掉位移。

## 6. 验收

```bat
cd D:\Projects\study-agent\frontend
npx tsc --noEmit
npm run build
```
并用检查器复跑（由 Lead 执行）：
```bat
node "C:/Users/aa159/.agents/skills/design-taste-frontend/scripts/inspect.mjs" "http://127.0.0.1:8000/library" --app --out .taste-skill/inspect-r3
```
目标：0 FAIL，`tiny-text` 消失或占比明显下降，`panel-void` 消失；390px 无横向溢出。
汇报：移动端实现、字号调整、按钮层级、构建结果。
